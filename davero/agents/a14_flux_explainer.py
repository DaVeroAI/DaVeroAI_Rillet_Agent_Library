"""Agent 14 · Flux and variance explainer (record-to-report). Tier 0: produces analysis only."""
from ..core.agent import Agent, AgentCard
from ..core.util import pct, prev_period

PL_PREFIXES = ("4", "5", "6")


class FluxExplainerAgent(Agent):
    card = AgentCard(
        id=14, name="Flux and variance explainer", family="Record-to-report",
        purpose="Explain what moved revenue, ARR and expenses, with the source behind each answer",
        trigger="Close complete, or on request",
        reads="Rillet trial balance and budget; billing revenue drivers; vendor spend drivers",
        writes="Variance table and draft commentary (file); nothing posted",
        steps=["Compare the period with the prior period and budget", "Flag movements over both thresholds",
               "Trace each movement to customers or vendors", "Draft commentary (Claude drafts)", "Route to FP&A or the controller"],
        approver="Controller or FP&A edits and approves", default_tier=0,
        exceptions=["Movement with no traceable cause", "Drivers do not add up to the movement"],
        evidence="Variance table with drivers, draft commentary",
        kpis=["Hours to produce flux analysis", "Questions from leadership and auditors"],
        builds_on="Maxio Financial Analyst agent, Rillet reporting and Aura AI",
        discovery_questions=["Which thresholds trigger an explanation today?", "Who reads the commentary?"],
    )

    def execute(self):
        abs_thr = float(self.setting("flux_abs_threshold", 5000))
        pct_thr = float(self.setting("flux_pct_threshold", 10))
        prior_p = prev_period(self.period)
        drivers = self.billing.revenue_drivers(self.period) + self.ledger.expense_drivers(self.period)
        rows = []
        for entity in self.ledger.entities():
            cur = self.ledger.trial_balance(entity, self.period)
            prior = self.ledger.trial_balance(entity, prior_p)
            bud = self.ledger.budget(entity, self.period)
            for acct in sorted(set(cur) | set(prior)):
                if not acct.startswith(PL_PREFIXES):
                    continue
                c, p = cur.get(acct, 0.0), prior.get(acct, 0.0)
                ch, chp = c - p, pct(c, p)
                if abs(ch) < abs_thr or abs(chp) < pct_thr:
                    continue
                ds = [x for x in drivers if x["account"] == acct and x.get("entity", "US01") == entity]
                explained = sum(x["change"] for x in ds)
                gap = round(ch - explained, 2)
                if not ds:
                    self.flag("no_driver", f"{entity} {acct} {self.ledger.account_name(acct)} moved {ch:+,.0f} with no traced driver", f"{entity}/{acct}")
                elif abs(gap) > 0.2 * abs_thr:
                    self.flag("drivers_incomplete", f"{entity} {acct}: drivers explain {explained:+,.0f} of {ch:+,.0f}", f"{entity}/{acct}")
                rows.append({"entity": entity, "account": acct, "name": self.ledger.account_name(acct), "prior": p, "current": c,
                             "change": ch, "change_pct": round(chp, 1), "budget": bud.get(acct), "vs_budget": round(c - bud.get(acct, 0), 2),
                             "drivers": ds, "unexplained": gap})

        def template():
            out = []
            for r in rows:
                parts = ", ".join(f"{d.get('customer') or d.get('vendor')} {d['change']:+,.0f}" for d in r["drivers"]) or "driver not yet identified"
                out.append(f"- {r['name']} ({r['entity']}): {r['change']:+,.0f} ({r['change_pct']:+.0f}%) vs {prior_p}, "
                           f"{r['vs_budget']:+,.0f} vs budget. Drivers: {parts}.")
            return "\n".join(out) or "No movements above thresholds."
        commentary = self.llm.write(
            "Write concise month-end flux commentary, one bullet per account, leading with the driver. Use only these figures.",
            rows, template)
        self.ctx.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.ctx.output_dir / f"flux_{self.period}.md"
        table = ["| Entity | Account | Prior | Current | Change | % | vs budget |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
        table += [f"| {r['entity']} | {r['account']} {r['name']} | {r['prior']:,.0f} | {r['current']:,.0f} | {r['change']:+,.0f} | "
                  f"{r['change_pct']:+.0f}% | {r['vs_budget']:+,.0f} |" for r in rows]
        path.write_text(f"# Flux analysis {self.period} vs {prior_p}\n\n" + "\n".join(table) + "\n\n## Draft commentary\n\n" + commentary + "\n")
        self.report = {"accounts_over_threshold": len(rows), "file": str(path), "commentary": commentary}
