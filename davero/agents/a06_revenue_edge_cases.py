"""Agent 6 · Revenue edge-case handler (order-to-cash).

Classifies contract modifications under ASC 606-10-25-12/13 and proposes the accounting:
  - distinct goods added at standalone selling price  -> separate contract (no change to existing)
  - remaining goods distinct                          -> prospective (terminate and create new contract)
  - remaining goods not distinct                      -> cumulative catch-up adjustment
Revenue judgment is tier 3: everything is approved by the revenue accountant or controller.
"""
from ..core.agent import Agent, AgentCard
from ..core.util import money


class RevenueEdgeCaseAgent(Agent):
    card = AgentCard(
        id=6, name="Revenue edge-case handler", family="Order-to-cash",
        purpose="Get revenue right for contracts the standard rules miss",
        trigger="Contract modification, ramp, bundle or cancellation recorded in billing",
        reads="Contract modifications, revenue schedules", writes="Revenue schedule changes in billing; adjusting entries in Rillet",
        steps=["Detect modified contracts", "Classify the change under ASC 606", "Recalculate the schedule or catch-up",
               "Draft the entry and a technical memo (Claude drafts the memo)", "Route to the revenue accountant"],
        approver="Revenue accountant or controller", default_tier=3,
        exceptions=["Distinct goods not priced at standalone selling price", "Variable consideration", "Missing schedule"],
        evidence="Recalculated schedule, technical memo, entry with support",
        kpis=["Manual revenue adjustments at close", "Audit findings on revenue"],
        builds_on="Rillet and Zenskar revenue recognition engines, Maxio revenue schedules",
        discovery_questions=["How many contracts are modified each quarter?", "Which ones does the auditor ask about?"],
    )

    def execute(self):
        handled = []
        try:
            mods = self.billing.contract_modifications()
        except NotImplementedError as e:
            self.flag("handled_by_platform", str(e), "", "info")
            self.report = {"modifications_reviewed": 0}
            return
        for m in mods:
            ref = m["id"]
            try:
                sch = self.billing.revenue_schedule(m["contract_id"])
            except KeyError:
                self.flag("missing_schedule", f"No revenue schedule for {m['contract_id']}", ref, "block")
                continue
            if m["adds_distinct_goods"] and m["priced_at_ssp"]:
                treatment, effect = "separate contract", "No change to the existing schedule; the add-on gets its own schedule."
                self.flag("separate_contract", f"{m['contract_id']}: {m['description']}. {effect}", ref, "info")
            elif m["adds_distinct_goods"] and not m["priced_at_ssp"]:
                treatment, effect = "needs SSP review", "Distinct goods not priced at standalone selling price."
                self.flag("ssp_review", f"{m['contract_id']}: {effect} Allocation must be reviewed.", ref)
            elif m["remaining_goods_distinct"]:
                treatment = "prospective"
                old, new, months = sch["monthly_amount"], m["new_monthly_amount"], sch.get("remaining_months", 0)
                effect = f"Monthly revenue {money(old)} -> {money(new)} from {m['effective']} for {months} remaining months."
                self.propose("billing", "update_revenue_schedule",
                             {"contract_id": m["contract_id"], "monthly_amount": new, "effective": m["effective"],
                              "note": f"{ref}: prospective treatment (ASC 606-10-25-13a)"},
                             f"Prospective: {effect}", confidence=0.85, amount=abs(old - new) * months, ref=ref)
            else:
                treatment = "cumulative catch-up"
                total = sch["total_consideration"] + m["added_consideration"]
                catch_up = round(total * sch["percent_complete"] - sch["recognized_to_date"], 2)
                effect = (f"Consideration {money(sch['total_consideration'])} -> {money(total)}; at "
                          f"{sch['percent_complete']:.0%} complete, catch-up of {money(catch_up)} to services revenue.")
                self.propose("billing", "update_revenue_schedule",
                             {"contract_id": m["contract_id"], "total_consideration": total, "effective": m["effective"],
                              "note": f"{ref}: cumulative catch-up (ASC 606-10-25-13b)"},
                             f"Catch-up: {effect}", confidence=0.85, amount=catch_up, ref=ref)
                self.propose("ledger", "post_journal_entry", {
                    "entity": sch.get("entity", "US01"), "date": m["effective"], "memo": f"{ref} cumulative catch-up on {m['contract_id']}",
                    "lines": [{"account": "1400", "debit": catch_up, "credit": 0}, {"account": "4200", "debit": 0, "credit": catch_up}],
                    "support": {"modification": ref, "schedule": m["contract_id"]}, "source": "agent-6"},
                    f"Catch-up entry {money(catch_up)}", confidence=0.85, amount=catch_up, ref=ref)
            facts = {"modification": m, "schedule": sch, "treatment": treatment, "effect": effect}
            memo = self.llm.write(
                "Write a short technical accounting memo (issue, guidance, analysis, conclusion) for this contract "
                "modification under ASC 606. Use only the facts given and note any judgment the reviewer must confirm.",
                facts,
                lambda: (f"Issue: {m['description']} ({m['contract_id']}, effective {m['effective']}).\n"
                         f"Guidance: ASC 606-10-25-10 to 25-13 (contract modifications).\n"
                         f"Analysis: adds distinct goods = {m['adds_distinct_goods']}; priced at SSP = {m['priced_at_ssp']}; "
                         f"remaining goods distinct = {m['remaining_goods_distinct']}.\n"
                         f"Conclusion: {treatment}. {effect}\nReviewer to confirm the distinctness and SSP judgments."))
            handled.append({"id": ref, "treatment": treatment, "memo": memo})
        self.report = {"modifications_reviewed": len(handled), "memos": handled}
