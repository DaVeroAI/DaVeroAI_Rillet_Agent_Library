"""Agent 13 · Close readiness monitor (record-to-report). Tier 0: reports and nudges only."""
from ..core.agent import Agent, AgentCard
from ..core.util import days_between, period_end


class CloseReadinessAgent(Agent):
    card = AgentCard(
        id=13, name="Close readiness monitor", family="Record-to-report",
        purpose="Know every day what is blocking the close and fix it early",
        trigger="Daily through the period; hourly during close",
        reads="Close checklist, Rillet and billing system status, task dependencies",
        writes="Daily digest to the close channel; nudges to task owners",
        steps=["Check each close task and its dependencies", "Check upstream systems are closed", "Score readiness",
               "List blockers with owner and age", "Post the digest and nudge owners"],
        approver="Controller acts on blockers", default_tier=0,
        exceptions=["Task past due", "Upstream system not closed", "Task blocked by an open dependency"],
        evidence="Daily readiness score, blocker list, close timeline",
        kpis=["Days to close", "Tasks completed late"],
        builds_on="Maxio Close agent, Rillet close management",
        discovery_questions=["Current days to close?", "Where does the close usually stall?"],
    )

    def execute(self):
        day = days_between(period_end(self.period), self.as_of)
        tasks = {t["id"]: t for t in self.ledger.close_checklist()}
        status = self.ledger.system_status()
        done = [t for t in tasks.values() if t["status"] == "done"]
        blockers, nudges = [], {}
        for t in tasks.values():
            if t["status"] == "done":
                continue
            reasons = []
            if t.get("system_check") and not status.get(t["system_check"], True):
                reasons.append(f"system check '{t['system_check']}' is not met")
            open_deps = [d for d in t["depends_on"] if tasks[d]["status"] != "done"]
            if open_deps:
                reasons.append(f"waiting on {', '.join(open_deps)}")
            if t["due_day"] < day:
                reasons.append(f"{day - t['due_day']} day(s) late")
            if reasons:
                blockers.append(f"{t['id']} {t['task']} ({t['owner']}): " + "; ".join(reasons))
                code = "task_late" if t["due_day"] < day else "task_blocked"
                self.flag(code, f"{t['task']}: " + "; ".join(reasons), t["id"])
                if t["due_day"] < day:
                    nudges.setdefault(t["owner"], []).append(t["task"])
        score = round(100 * len(done) / len(tasks))
        digest = (f"Close {self.period} · day {day} · readiness {score}% ({len(done)}/{len(tasks)} tasks done)\n"
                  + ("Blockers:\n" + "\n".join(f"• {b}" for b in blockers) if blockers else "No blockers."))
        self.propose("comms", "notify", {"channel": self.setting("slack_close_channel", "#finance-close"), "text": digest},
                     "Daily close digest", ref=self.period)
        for owner, items in nudges.items():
            self.propose("comms", "notify", {"channel": f"@{owner}", "text": f"Late close task(s): {', '.join(items)}. What's needed to finish?"},
                         f"Nudge {owner}", ref=owner)
        self.report = {"close_day": day, "readiness_pct": score, "blockers": len(blockers), "digest": digest}
