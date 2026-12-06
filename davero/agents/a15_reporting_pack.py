"""Agent 15 · Last-mile reporting pack (record-to-report)."""
import csv

from ..core.agent import Agent, AgentCard
from ..core.util import pct, prev_period


def usd(x: float) -> str:
    return f"${x:,.0f}" if x >= 0 else f"-${-x:,.0f}"


def _sum(tb: dict, prefixes) -> float:
    return sum(v for k, v in tb.items() if k.startswith(prefixes))


class ReportingPackAgent(Agent):
    card = AgentCard(
        id=15, name="Last-mile reporting pack", family="Record-to-report",
        purpose="Produce board, lender and investor packs straight from closed books",
        trigger="Close complete",
        reads="Rillet financials (all entities), billing MRR, close checklist, covenant terms",
        writes="Board pack (Markdown + CSV tie-out); distribution after CFO approval",
        steps=["Pull final numbers for every entity", "Calculate KPIs and covenant tests", "Fill the pack template",
               "Tie every figure back to the trial balance", "Route to the CFO for approval before distribution"],
        approver="CFO", default_tier=1,
        exceptions=["Figures that do not tie", "Covenant near breach", "Close not complete (preliminary numbers)"],
        evidence="Pack, tie-out sheet, version history",
        kpis=["Days from close to pack", "Corrections after distribution"],
        builds_on="Rillet reporting, billing platform analytics",
        discovery_questions=["Which packs go out monthly and quarterly?", "Which figures are rebuilt by hand in spreadsheets?"],
    )

    def execute(self):
        per, prior = self.period, prev_period(self.period)
        ents = self.ledger.entities()
        tb = {e: self.ledger.trial_balance(e, per) for e in ents}
        tb_prior = {e: self.ledger.trial_balance(e, prior) for e in ents}
        m = {}
        for label, t in (("current", tb), ("prior", tb_prior)):
            rev = sum(_sum(t[e], ("4",)) for e in ents)
            cogs = sum(_sum(t[e], ("5",)) for e in ents)
            opex = sum(_sum(t[e], ("6",)) for e in ents)
            m[label] = {"revenue": rev, "gross_profit": rev - cogs, "gross_margin_pct": round(100 * (rev - cogs) / rev, 1) if rev else 0.0,
                        "opex": opex, "ebitda": rev - cogs - opex}
        cash = sum(tb[e].get("1000", 0.0) for e in ents)
        mrr, mrr_prior = self.billing.mrr(per), self.billing.mrr(prior)
        kpis = {"ARR": mrr * 12, "MRR growth %": round(pct(mrr, mrr_prior), 1), "Cash": cash}

        # Tie-out: recompute revenue line by line from each entity's trial balance
        tie = [{"entity": e, "account": a, "amount": v} for e in ents for a, v in sorted(tb[e].items()) if a.startswith("4")]
        tie_total = round(sum(x["amount"] for x in tie), 2)
        if abs(tie_total - m["current"]["revenue"]) > 0.005:
            self.flag("tie_out_failed", f"Pack revenue {m['current']['revenue']:,.2f} vs trial balance {tie_total:,.2f}", per, "block")

        min_liq = float(self.setting("minimum_liquidity", 0))
        if min_liq:
            headroom = pct(cash, min_liq)
            kpis["Liquidity covenant headroom %"] = round(headroom, 1)
            if cash < min_liq:
                self.flag("covenant_breach", f"Cash {cash:,.0f} below minimum liquidity {min_liq:,.0f}", per, "block")
            elif headroom < float(self.setting("covenant_headroom_pct", 10)):
                self.flag("covenant_near_breach", f"Cash {cash:,.0f} is only {headroom:.1f}% above the {min_liq:,.0f} minimum", per)
        open_tasks = [t["task"] for t in self.ledger.close_checklist() if t["status"] != "done" and t["id"] != "T8"]
        if open_tasks:
            self.flag("close_not_complete", f"Pack built on preliminary numbers; open close tasks: {', '.join(open_tasks)}", per)

        c, p = m["current"], m["prior"]
        facts = {"period": per, "current": c, "prior": p, "kpis": kpis, "exceptions": [f.message for f in self.findings]}
        summary = self.llm.write(
            "Write a 4-sentence CFO summary for a board pack. Lead with revenue and ARR, then margin, cash and any risks. Use only these figures.",
            facts,
            lambda: (f"Revenue was {usd(c['revenue'])} in {per}, {pct(c['revenue'], p['revenue']):+.1f}% on {prior}, with ARR at {usd(kpis['ARR'])} "
                     f"(MRR {kpis['MRR growth %']:+.1f}%). Gross margin was {c['gross_margin_pct']:.1f}% and EBITDA {usd(c['ebitda'])}. "
                     f"Cash closed at {usd(cash)}. " + (f"Watch items: {'; '.join(facts['exceptions'])}." if facts["exceptions"] else "No watch items.")))
        out = self.ctx.output_dir
        out.mkdir(parents=True, exist_ok=True)
        md = out / f"board_pack_{per}.md"
        rows = [("Revenue", "revenue"), ("Gross profit", "gross_profit"), ("Gross margin %", "gross_margin_pct"),
                ("Operating expenses", "opex"), ("EBITDA", "ebitda")]
        fmt = lambda k, v: f"{v:.1f}%" if k.endswith("pct") else f"{v:,.0f}"
        body = [f"# {self.ctx.config.get('client', 'Company')} · Board pack {per}", "", "**Status: DRAFT for CFO review**", "",
                "## Summary", "", summary, "", "## Financials (consolidated)", "", f"| | {prior} | {per} |", "| --- | ---: | ---: |"]
        body += [f"| {lbl} | {fmt(k, p[k])} | {fmt(k, c[k])} |" for lbl, k in rows]
        body += ["", "## KPIs", "", "| KPI | Value |", "| --- | ---: |"]
        body += [f"| {k} | {v:,.1f} |" if isinstance(v, float) and abs(v) < 1000 else f"| {k} | {v:,.0f} |" for k, v in kpis.items()]
        if self.findings:
            body += ["", "## Watch items", ""] + [f"- {f.message}" for f in self.findings]
        md.write_text("\n".join(body) + "\n")
        tie_path = out / f"board_pack_{per}_tieout.csv"
        with tie_path.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["entity", "account", "amount"])
            w.writeheader()
            w.writerows(tie)
            w.writerow({"entity": "TOTAL", "account": "revenue", "amount": tie_total})
        self.propose("reporting", "publish_pack", {"period": per, "path": str(md), "recipients": self.setting("recipients", [])},
                     "Distribute board pack after CFO approval", confidence=0.9, ref=per)
        self.report = {"pack": str(md), "tie_out": str(tie_path), "revenue": c["revenue"], "ARR": kpis["ARR"]}
