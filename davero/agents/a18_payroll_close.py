"""Agent 18 · Payroll close and accruals (record-to-report).

On Rillet, the native payroll integrations (Rippling, Gusto, ADP, Paylocity, Justworks) post one
journal entry per finalized pay run. This agent does not post runs again. It checks the posting
and builds what the integration leaves to the team at month end:

  - payroll clearing account not back to zero (a run posted but its cash payment not recorded)
  - provider departments with no Rillet mapping (they post to the default department)
  - people paid for pay periods that start after their termination date
  - stub-period accrual for days worked after the last pay period end, with employer taxes
  - bonus accrual by plan (target % x expected attainment)
  - PTO liability true-up from the payroll register
"""
import datetime as dt

from ..core.agent import Agent, AgentCard
from ..core.util import add_days, d, period_end, period_start

WORKDAYS_PER_YEAR = 260


def workdays(start: str, end: str, holidays=()) -> int:
    """Weekdays from start to end inclusive, excluding listed holidays."""
    n, day, stop = 0, d(start), d(end)
    while day <= stop:
        if day.weekday() < 5 and day.isoformat() not in holidays:
            n += 1
        day += dt.timedelta(days=1)
    return n


class PayrollCloseAgent(Agent):
    card = AgentCard(
        id=18, name="Payroll close and accruals", family="Record-to-report",
        purpose="Close payroll completely: check every run reached the books and accrue what the payroll integration does not",
        trigger="Close calendar, day 1, and after each off-cycle run",
        reads="Payroll register (Rippling, Gusto, ADP, Deel), employees and bonus plans; Rillet balances for payroll clearing, PTO and bonus accounts",
        writes="Draft stub-period, bonus and PTO accrual entries in Rillet",
        steps=["Read the period's finalized pay runs and the employee roster",
               "Check the payroll clearing account is back to zero and explain any balance by pay run",
               "Find unmapped departments and people paid after termination",
               "Accrue days worked after the last pay period end, with employer taxes, by department",
               "Accrue bonuses by plan and true up PTO to the register",
               "Route the entries to the payroll accountant and controller"],
        approver="Payroll accountant, then controller", default_tier=1,
        exceptions=["Clearing account not zero", "Department not mapped in Rillet", "Paid after termination",
                    "PTO liability out of line with the register"],
        evidence="Accrual workings per employee and department; pay-run tie-out of the clearing account",
        kpis=["Payroll true-ups in the following month", "Unmapped departments at close", "Days to close payroll"],
        builds_on="Rillet payroll integrations (Rippling, Gusto, ADP, Paylocity, Justworks); Rillet accruals",
        discovery_questions=["Which payroll providers and countries do you run?", "Do you post on pay date or pay-period end?",
                             "How are bonus, commission and PTO accruals built today?", "Who owns department mapping when a team is created?"],
    )

    def pcfg(self, key, default=None):
        return self.ctx.config.get("payroll", {}).get(key, default)

    def execute(self):
        per, end = self.period, period_end(self.period)
        reversal = add_days(end, 1)
        runs = self.payroll.pay_runs(per)
        staff = {e["id"]: e for e in self.payroll.employees()}
        dept_map = self.pcfg("department_map", {})
        expense, taxes = self.pcfg("expense_account", "6000"), self.pcfg("tax_expense_account", "6010")
        accrued, clearing = self.pcfg("accrued_payroll_account", "2100"), self.pcfg("liability_account", "2150")
        holidays = set(self.pcfg("holidays", []))

        for r in runs:
            if r["status"] != "finalized":
                self.flag("run_not_finalized", f"{r['id']} ({r['entity']}) is {r['status']}; it will not reach Rillet until finalized", r["id"])
        for dept in self.payroll.departments():
            if dept not in dept_map:
                self.flag("unmapped_department", f"Payroll department '{dept}' has no Rillet mapping; its cost posts to the default department", dept)
        for r in runs:
            for line in r["lines"]:
                e = staff.get(line["employee_id"])
                if e and e.get("termination_date") and r["period_start"] > e["termination_date"]:
                    self.flag("paid_after_termination", f"{e['name']} was terminated {e['termination_date']} but paid {line['gross']:,.2f} "
                              f"in {r['id']} for {r['period_start']} to {r['period_end']}", r["id"], "block")

        # Payroll clearing account: Rillet credits it with net pay; the cash payment clears it.
        tol = float(self.pcfg("clearing_tolerance", 1.0))
        for entity in self.ledger.entities():
            bal = float(self.ledger.balances(entity, per).get(clearing, 0.0))
            if abs(bal) > tol:
                match = [r for r in runs if r["entity"] == entity and abs(r["net"] - abs(bal)) <= tol]
                why = (f"matches net pay of {match[0]['id']} ({match[0]['type']}, paid {match[0]['pay_date']}): record the cash payment or confirm the run synced"
                       if match else "no single pay run explains it; check payments and runs by date")
                self.flag("payroll_clearing_not_zero", f"{entity} {clearing} balance {bal:,.2f} {why}", entity)

        def active(e):
            return e["start_date"] <= end and (e["status"] == "active" or e.get("termination_date", "9999") > end)

        rate = self.pcfg("employer_tax_rate_pct", {})
        workings = []
        # Stub period: days worked after the last regular pay period that ended in the month.
        for entity in sorted({e["entity"] for e in staff.values()}):
            regular = [r for r in runs if r["entity"] == entity and r["type"] == "regular" and r["period_end"] <= end]
            last_end = max((r["period_end"] for r in regular), default=add_days(period_start(per), -1))
            if last_end >= end:
                continue
            days = workdays(add_days(last_end, 1), end, holidays)
            by_dept: dict = {}
            for e in staff.values():
                if e["entity"] == entity and active(e):
                    amt = e["annual_salary"] / WORKDAYS_PER_YEAR * days
                    dept = dept_map.get(e["department"], e["department"])
                    by_dept[dept] = by_dept.get(dept, 0.0) + amt
                    workings.append({"type": "stub", "entity": entity, "employee": e["id"], "department": dept, "days": days, "amount": round(amt, 2)})
            if not by_dept:
                continue
            gross = round(sum(by_dept.values()), 2)
            tax = round(gross * float(rate.get(entity, 0)) / 100, 2)
            lines = [{"account": expense, "department": k, "debit": round(v, 2), "credit": 0} for k, v in sorted(by_dept.items())]
            lines[-1]["debit"] = round(lines[-1]["debit"] + gross - sum(x["debit"] for x in lines), 2)   # rounding to the cent
            if tax:
                lines.append({"account": taxes, "debit": tax, "credit": 0})
            lines.append({"account": accrued, "debit": 0, "credit": round(gross + tax, 2)})
            self.propose("ledger", "post_journal_entry", {
                "entity": entity, "date": end, "memo": f"Payroll accrual {per}: {days} working days after {last_end}",
                "reversal_date": reversal, "lines": lines, "source": "agent-18",
                "support": {"workings": [w for w in workings if w["type"] == "stub" and w["entity"] == entity], "employer_tax_rate_pct": rate.get(entity, 0)}},
                f"Accrue {days} days of {entity} payroll not yet paid", confidence=0.95, amount=gross + tax, ref=f"PAYACC-{per}-{entity}")

        # Bonus: monthly accrual by plan.
        plans = self.payroll.bonus_plans()
        bonus_acct, bonus_liab = self.pcfg("bonus_expense_account", "6050"), self.pcfg("bonus_account", "2170")
        bonus: dict = {}
        for e in staff.values():
            plan = plans.get(e.get("bonus_plan") or "")
            if plan and active(e):
                amt = e["annual_salary"] * plan["target_pct"] / 100 * plan.get("attainment_pct", 100) / 100 / 12
                key = (e["entity"], dept_map.get(e["department"], e["department"]))
                bonus[key] = bonus.get(key, 0.0) + amt
                workings.append({"type": "bonus", "entity": e["entity"], "employee": e["id"], "plan": e["bonus_plan"], "amount": round(amt, 2)})
        for entity in sorted({k[0] for k in bonus}):
            lines = [{"account": bonus_acct, "department": dept, "debit": round(v, 2), "credit": 0}
                     for (ent, dept), v in sorted(bonus.items()) if ent == entity]
            total = round(sum(x["debit"] for x in lines), 2)
            lines.append({"account": bonus_liab, "debit": 0, "credit": total})
            self.propose("ledger", "post_journal_entry", {
                "entity": entity, "date": end, "memo": f"Bonus accrual {per}", "lines": lines, "source": "agent-18",
                "support": {"workings": [w for w in workings if w["type"] == "bonus" and w["entity"] == entity], "plans": plans}},
                f"Accrue one month of bonus for {entity} at plan target x expected attainment", confidence=0.85, amount=total, ref=f"BONUS-{per}-{entity}")

        # PTO: liability from the register vs Rillet.
        pto_acct, pto_tol = self.pcfg("pto_account", "2160"), float(self.pcfg("pto_tolerance", 1000))
        hours_year = float(self.pcfg("hours_per_year", 2080))
        for entity in sorted({e["entity"] for e in staff.values()}):
            register = round(sum(e["pto_hours"] * e["annual_salary"] / hours_year for e in staff.values() if e["entity"] == entity and active(e)), 2)
            gl = float(self.ledger.balances(entity, per).get(pto_acct, 0.0))
            diff = round(register - gl, 2)
            if abs(diff) > pto_tol:
                up = diff > 0
                self.propose("ledger", "post_journal_entry", {
                    "entity": entity, "date": end, "memo": f"PTO liability true-up {per}", "source": "agent-18",
                    "lines": [{"account": expense, "debit": diff if up else 0, "credit": 0 if up else -diff},
                              {"account": pto_acct, "debit": 0 if up else -diff, "credit": diff if up else 0}],
                    "support": {"register": register, "gl": gl}},
                    f"True up {entity} PTO liability from {gl:,.2f} to the register's {register:,.2f}", confidence=0.9, amount=abs(diff), ref=f"PTO-{per}-{entity}")

        self.report = {"pay_runs": len(runs), "stub_accrual": round(sum(p.amount for p in self.proposals if p.ref.startswith("PAYACC")), 2),
                       "bonus_accrual": round(sum(p.amount for p in self.proposals if p.ref.startswith("BONUS")), 2),
                       "pto_true_ups": sum(1 for p in self.proposals if p.ref.startswith("PTO"))}
