"""Agent 12 · Accruals and recurring entries (record-to-report)."""
from ..core.agent import Agent, AgentCard
from ..core.util import pct, period_end


class RecurringEntriesAgent(Agent):
    card = AgentCard(
        id=12, name="Accruals and recurring entries", family="Record-to-report",
        purpose="Book recurring and estimate-based entries on time, with support attached",
        trigger="Close calendar",
        reads="Recurring schedules (prepaids, payroll, commissions), prior entries, support files",
        writes="Journal entries in Rillet",
        steps=["Build entries from schedules", "Compare with the prior month", "Check support is attached",
               "Post unchanged entries within limits; route the rest", "Log every entry with its support"],
        approver="Accountant", default_tier=1,
        exceptions=["Amount outside expected range", "New schedule", "Missing support"],
        evidence="Entries with support and approver, schedule roll-forwards",
        kpis=["Entries posted on time", "Entries reversed or corrected"],
        builds_on="Rillet prepaid and capitalized-commission schedules (reviewed, not reposted), Aura AI",
        discovery_questions=["Which entries are booked by hand every month?", "Who owns each schedule?"],
        auto_actions={"post_journal_entry"},
    )

    def execute(self):
        limit = float(self.setting("recurring_change_pct", 10))
        end = period_end(self.period)
        for s in self.ledger.recurring_schedules():
            conf, notes = 1.0, []
            if s.get("new"):
                conf = min(conf, 0.8)
                self.flag("new_schedule", f"{s['name']}: first entry {s['amount']:,.2f}; confirm the schedule", s["id"])
                notes.append("new schedule")
            elif s.get("prior_amount") is not None:
                ch = pct(s["amount"], s["prior_amount"])
                if abs(ch) > limit:
                    conf = min(conf, 0.7)
                    self.flag("amount_change", f"{s['name']}: {s['amount']:,.2f} vs {s['prior_amount']:,.2f} last month ({ch:+.1f}%)", s["id"])
                    notes.append(f"{ch:+.1f}% vs prior")
            if not s.get("support_ref"):
                conf = min(conf, 0.6)
                self.flag("missing_support", f"{s['name']}: no support attached", s["id"])
                notes.append("no support")
            if s.get("auto_posted"):
                continue   # Rillet already posts its own amortization schedules: review only, never post twice
            self.propose("ledger", "post_journal_entry", {
                "entity": s["entity"], "date": end, "memo": f"{s['name']} {self.period}",
                "lines": [{"account": s["debit"], "debit": s["amount"], "credit": 0}, {"account": s["credit"], "debit": 0, "credit": s["amount"]}],
                "support": {"schedule": s["id"], "file": s.get("support_ref")}, "source": "agent-12"},
                s["name"] + (f" ({', '.join(notes)})" if notes else " (unchanged, support attached)"),
                confidence=conf, amount=s["amount"], ref=s["id"])
        self.report = {"schedules": len(self.ledger.recurring_schedules())}
