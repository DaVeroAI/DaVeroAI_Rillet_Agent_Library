"""Agent 10 · Spend accrual builder (procure-to-pay → Rillet)."""
from ..core.agent import Agent, AgentCard
from ..core.util import add_days, period_end, period_start, prev_period


class SpendAccrualAgent(Agent):
    card = AgentCard(
        id=10, name="Spend accrual builder", family="Procure-to-pay",
        purpose="Book complete expenses at close for goods and services received but not yet billed",
        trigger="Close calendar, day 1",
        reads="Open POs, receipts, bills, recurring vendor history, prior accruals", writes="Draft accrual and reversal entries in Rillet",
        steps=["Find goods and services received but not billed by period end", "Estimate recurring vendors with no bill yet",
               "Reverse last period's accruals", "Draft the entry by account, department and entity", "Route to the controller"],
        approver="Controller", default_tier=1,
        exceptions=["Irregular vendors that need a manual estimate", "Large one-off services"],
        evidence="Accrual schedule with support per line, entries in Rillet",
        kpis=["True-ups in the following month", "Days to close"],
        builds_on="Rillet accruals and Aura AI",
        discovery_questions=["How are accruals built today?", "Which vendors cause the biggest true-ups?"],
    )

    def execute(self):
        end = period_end(self.period)
        pos = {p["id"]: p for p in self.p2p.purchase_orders()}
        billed_pos = {b["po_id"] for b in self.p2p.bills() if b.get("po_id") and b["date"] <= end}
        lines_by_entity: dict = {}
        schedule = []

        def add(entity, account, dept, amount, basis):
            lines_by_entity.setdefault(entity, []).append({"account": account, "department": dept, "debit": round(amount, 2), "credit": 0})
            schedule.append({"entity": entity, "account": account, "department": dept, "amount": round(amount, 2), "basis": basis})

        for r in self.p2p.receipts():
            if r["date"] > end or r["po_id"] in billed_pos:
                continue
            po = pos[r["po_id"]]
            pl = next(x for x in po["lines"] if x["line"] == r["line"])
            add(po["entity"], pl["account"], pl["department"], r["qty"] * pl["unit_price"],
                f"Received not billed: {po['id']} line {r['line']}, {r['qty']:g} x {pl['unit_price']:,.2f} received {r['date']}")
        for v in self.p2p.vendor_spend_history():
            if v["billed_current_period"]:
                continue
            if v["pattern"] != "recurring":
                self.flag("irregular_vendor", f"{v['vendor']}: no bill yet and spend is irregular ({', '.join(f'{x:,.0f}' for x in v['monthly'].values())}); ask the budget owner for an estimate", v["vendor"])
                continue
            last3 = list(v["monthly"].values())[-3:]
            add(v["entity"], v["account"], v["department"], sum(last3) / len(last3),
                f"Recurring {v['vendor']}: average of last {len(last3)} months")

        total_all = 0.0
        for entity, lines in lines_by_entity.items():
            total = round(sum(l["debit"] for l in lines), 2)
            total_all += total
            self.propose("ledger", "post_journal_entry", {
                "entity": entity, "date": end, "memo": f"Spend accruals {self.period}",
                "reversal_date": add_days(end, 1),   # auto-reverses on day 1 of next period
                "lines": lines + [{"account": "2100", "debit": 0, "credit": total}],
                "support": {"schedule": [s for s in schedule if s["entity"] == entity]}, "source": "agent-10"},
                f"Accrue {len(lines)} items for {entity}", confidence=0.9, amount=total, ref=f"ACC-{self.period}-{entity}")
        for a in self.ledger.prior_accruals(prev_period(self.period)):
            self.propose("ledger", "post_journal_entry", {
                "entity": a["entity"], "date": period_start(self.period), "memo": f"Reverse {a['id']} ({a['vendor']})",
                "lines": [{"account": "2100", "debit": a["amount"], "credit": 0}, {"account": a["account"], "debit": 0, "credit": a["amount"]}],
                "support": {"original": a["id"]}, "source": "agent-10"},
                f"Reverse prior accrual {a['id']}", confidence=0.99, amount=a["amount"], ref=a["id"])
        self.report = {"accrual_lines": len(schedule), "accrual_total": round(total_all, 2)}
