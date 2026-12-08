"""Agent 16 · Board-ready presentation (record-to-report).

Agent 15 builds the monthly reporting pack from the closed books. This agent builds the board
deck itself: every KPI comes with its definition, source system and calculation, numbers are
compared with what the board saw last time, budget variances carry their explanation, and the
deck is a PowerPoint file ready for the CFO to review.

Rillet already produces real-time GAAP statements, the ARR waterfall, SaaS metrics and Aura
board summaries. This agent adds what sits outside the ledger (CRM pipeline, headcount from
payroll, custom KPIs), the client's own deck format, restatement checks against the last deck,
and an approval step before anything reaches the board.
"""
import csv

from ..core.agent import Agent, AgentCard
from ..core.util import pct, period_end, prev_period

NAVY, ORANGE, GREY = (0x08, 0x16, 0x30), (0xFF, 0x65, 0x00), (0x5B, 0x64, 0x75)


def usd(x: float) -> str:
    return f"${x:,.0f}" if x >= 0 else f"-${-x:,.0f}"


def _sum(tb: dict, prefixes) -> float:
    return sum(v for k, v in tb.items() if k.startswith(prefixes))


class BoardDeckAgent(Agent):
    card = AgentCard(
        id=16, name="Board-ready presentation", family="Record-to-report",
        purpose="Turn closed books and operating data into a board deck where every number is traced, explained and approved",
        trigger="Close complete, before each board meeting",
        reads="Rillet financials and budget (all entities), billing ARR, CRM pipeline, payroll headcount, the last board deck's figures",
        writes="Board deck (PowerPoint), KPI traceability sheet; distribution after CFO approval",
        steps=["Pull final numbers, budget and prior period for every entity", "Calculate KPIs from the client's KPI dictionary",
               "Trace every KPI to its source system and calculation", "Compare with the figures in the last board deck",
               "Explain budget variances from expense and revenue drivers", "Build the deck and route it to the CFO"],
        approver="CFO", default_tier=1,
        exceptions=["KPI with no source", "Figure differs from the last board deck (restatement)", "Budget variance with no explanation",
                    "Close not complete (preliminary numbers)"],
        evidence="Deck, KPI traceability sheet (definition, source, calculation), version history",
        kpis=["Days from close to board deck", "Questions from the board on numbers", "Corrections after distribution"],
        builds_on="Rillet reporting, ARR waterfall, SaaS metrics and Aura board summaries",
        discovery_questions=["Can we see the last two board decks?", "Which KPIs does the board track, and how is each defined?",
                             "Which slides are still built by hand?", "Who reviews the deck before it goes out?"],
    )

    def bcfg(self, key, default=None):
        return self.ctx.config.get("board", {}).get(key, default)

    def execute(self):
        per, prior = self.period, prev_period(self.period)
        ents = self.ledger.entities()
        tb = {e: self.ledger.trial_balance(e, per) for e in ents}
        tbp = {e: self.ledger.trial_balance(e, prior) for e in ents}
        bud = {e: self.ledger.budget(e, per) for e in ents}

        def pnl(t):
            rev = sum(_sum(t[e], ("4",)) for e in ents)
            cogs = sum(_sum(t[e], ("5",)) for e in ents)
            opex = sum(_sum(t[e], ("6",)) for e in ents)
            return {"Revenue": rev, "Gross profit": rev - cogs, "Gross margin %": round(100 * (rev - cogs) / rev, 1) if rev else 0.0,
                    "Operating expenses": opex, "EBITDA": rev - cogs - opex}

        cur, pri, budget = pnl(tb), pnl(tbp), pnl(bud)
        cash = sum(tb[e].get("1000", 0.0) for e in ents)
        mrr, mrr_p = self.billing.mrr(per), self.billing.mrr(prior)
        burn = -cur["EBITDA"] if cur["EBITDA"] < 0 else 0.0
        runway = round(cash / burn, 1) if burn else None
        month_end = period_end(per)
        heads = [e for e in self.payroll.employees() if e["start_date"] <= month_end and (e["status"] == "active" or e.get("termination_date", "9999") > month_end)]
        pipeline = sum(sum(l["qty"] * l["unit_price"] for l in d["lines"]) * 12 for d in self.crm.open_pipeline())

        # KPI dictionary: value, definition, source, calculation (the traceability sheet).
        k = []
        add = lambda name, value, definition, source, calc: k.append({"kpi": name, "value": value, "definition": definition, "source": source, "calculation": calc})
        add("Revenue", cur["Revenue"], "GAAP revenue, all entities", "Rillet trial balance", "Sum of 4xxx accounts")
        add("Gross margin %", cur["Gross margin %"], "(Revenue - cost of revenue) / revenue", "Rillet trial balance", "4xxx less 5xxx, over 4xxx")
        add("EBITDA", cur["EBITDA"], "Revenue less cost of revenue and operating expenses", "Rillet trial balance", "4xxx - 5xxx - 6xxx")
        add("ARR", mrr * 12, "Contracted recurring revenue, annualized", f"{self.billing.platform.capitalize()} MRR", "Period-end MRR x 12")
        add("Net new ARR", (mrr - mrr_p) * 12, "Change in ARR in the month", f"{self.billing.platform.capitalize()} MRR", f"(MRR {per} - MRR {prior}) x 12")
        add("Cash", cash, "Cash and equivalents, all entities", "Rillet trial balance", "Account 1000")
        add("Runway (months)", runway if runway is not None else "Cash generative", "Cash / monthly net burn", "Rillet trial balance", "Cash / -EBITDA when EBITDA < 0")
        add("Headcount", len(heads), "Employees active at period end", "Payroll register", "Active employees with start date on or before period end")
        add("Open pipeline (ACV)", pipeline, "Annual value of open opportunities", "CRM", "Sum of open deal lines x 12")
        for c in self.bcfg("custom_kpis", []):
            if not c.get("source"):
                self.flag("untraced_kpi", f"'{c['name']}' has no source system or owner; left out of the deck until it is sourced", c["name"])
                continue
            add(c["name"], c["value"], c.get("definition", ""), c["source"], c.get("calculation", "Provided by owner"))

        # Restatements: last deck's figures vs recomputed numbers for that period.
        last = self.bcfg("last_reported", {})
        if last.get("period") == prior:
            recomputed = {"Revenue": pri["Revenue"], "EBITDA": pri["EBITDA"], "ARR": mrr_p * 12}
            for name, shown in last.get("values", {}).items():
                now = recomputed.get(name)
                if now is not None and abs(now - shown) > max(1.0, abs(shown) * 0.001):
                    self.flag("restated_kpi", f"{name} for {prior} was {shown:,.0f} in the last deck and is {now:,.0f} now; "
                              f"explain the restatement on the slide", name)

        # Budget variances by account, with explanations from the drivers.
        v_abs, v_pct = float(self.bcfg("variance_abs", 5000)), float(self.bcfg("variance_pct", 10))
        drivers = {}
        rev_drivers = [{"account": r.get("account", "4000"), "vendor": r.get("customer", ""),
                        "note": f"{r.get('type', '')} {r.get('change', 0):+,.0f}".strip()} for r in self.billing.revenue_drivers(per)]
        for x in self.ledger.expense_drivers(per) + rev_drivers:
            drivers.setdefault(x["account"], []).append(f"{x['vendor']}: {x['note']}".strip(": "))
        variances = []
        accounts = sorted({a for e in ents for a in list(tb[e]) + list(bud[e]) if a[:1] in "456"})
        for a in accounts:
            act = sum(tb[e].get(a, 0.0) for e in ents)
            b = sum(bud[e].get(a, 0.0) for e in ents)
            if b and abs(act - b) >= v_abs and abs(pct(act, b)) >= v_pct:
                why = "; ".join(drivers.get(a, []))
                if not why:
                    self.flag("variance_unexplained", f"{self.ledger.account_name(a)} is {usd(act)} vs budget {usd(b)}; ask the budget owner", a)
                variances.append({"account": a, "name": self.ledger.account_name(a), "actual": act, "budget": b,
                                  "variance": act - b, "pct": round(pct(act, b), 1), "explanation": why or "Explanation pending"})
        open_tasks = [t["task"] for t in self.ledger.close_checklist() if t["status"] != "done" and t["id"] != "T8"]
        if open_tasks:
            self.flag("close_not_complete", f"Deck built on preliminary numbers; open close tasks: {', '.join(open_tasks)}", per)

        facts = {"period": per, "current": cur, "prior": pri, "budget": budget, "kpis": {x["kpi"]: x["value"] for x in k},
                 "variances": variances, "watch": [f.message for f in self.findings]}
        headline = self.llm.write(
            "Write 3 short board-deck headline bullets (one line each) on growth, profitability and cash. Use only these figures.", facts,
            lambda: "\n".join([
                f"Revenue {usd(cur['Revenue'])}, {pct(cur['Revenue'], pri['Revenue']):+.1f}% on {prior} and {pct(cur['Revenue'], budget['Revenue']):+.1f}% vs budget",
                f"ARR {usd(mrr * 12)} with {usd((mrr - mrr_p) * 12)} net new ARR in the month",
                f"EBITDA {usd(cur['EBITDA'])}; cash {usd(cash)}" + (f", {runway:,.0f} months of runway" if runway else ", cash generative")]))

        out = self.ctx.output_dir
        out.mkdir(parents=True, exist_ok=True)
        trace = out / f"board_deck_{per}_kpi_trace.csv"
        with trace.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["kpi", "value", "definition", "source", "calculation"])
            w.writeheader()
            w.writerows(k)
        md = out / f"board_deck_{per}.md"
        md.write_text(self._markdown(per, prior, headline, cur, pri, budget, k, variances))
        deck = self._pptx(out / f"board_deck_{per}.pptx", per, prior, headline, cur, pri, budget, k, variances)
        self.propose("reporting", "publish_pack", {"period": per, "path": str(deck or md), "recipients": self.bcfg("recipients", [])},
                     "Send the board deck after CFO approval", confidence=0.9, ref=f"BOARD-{per}")
        self.report = {"deck": str(deck or md), "kpi_trace": str(trace), "kpis": len(k), "variances_explained": len(variances)}

    # ---- outputs -------------------------------------------------------------------
    def _rows(self, cur, pri, budget):
        fmt = lambda key, v: f"{v:.1f}%" if key.endswith("%") else usd(v)
        return [(key, fmt(key, pri[key]), fmt(key, cur[key]), fmt(key, budget[key])) for key in cur]

    @staticmethod
    def _val(v):
        return f"{v:,.1f}" if isinstance(v, float) and abs(v) < 1000 else (f"{v:,.0f}" if isinstance(v, (int, float)) else str(v))

    def _markdown(self, per, prior, headline, cur, pri, budget, k, variances):
        client = self.ctx.config.get("client", "Company")
        body = [f"# {client} · Board update {self.bcfg('label', per)}", "", "**Status: DRAFT for CFO review**", "", "## Headlines", ""]
        body += [f"- {h}" for h in headline.splitlines() if h.strip()]
        body += ["", "## Financials (consolidated)", "", f"| | {prior} | {per} | Budget |", "| --- | ---: | ---: | ---: |"]
        body += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in self._rows(cur, pri, budget)]
        body += ["", "## KPIs", "", "| KPI | Value | Source |", "| --- | ---: | --- |"] + [f"| {x['kpi']} | {self._val(x['value'])} | {x['source']} |" for x in k]
        if variances:
            body += ["", "## Budget variances", "", "| Line | Actual | Budget | Variance | Why |", "| --- | ---: | ---: | ---: | --- |"]
            body += [f"| {v['name']} | {usd(v['actual'])} | {usd(v['budget'])} | {usd(v['variance'])} ({v['pct']:+.1f}%) | {v['explanation']} |" for v in variances]
        if self.findings:
            body += ["", "## Watch items", ""] + [f"- {f.message}" for f in self.findings]
        return "\n".join(body) + "\n"

    def _pptx(self, path, per, prior, headline, cur, pri, budget, k, variances):
        try:
            from pptx import Presentation
            from pptx.dml.color import RGBColor
            from pptx.util import Inches, Pt
        except ImportError:      # python-pptx is optional; the Markdown deck is always written
            return None
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        blank = prs.slide_layouts[6]
        client = self.ctx.config.get("client", "Company")

        def text(slide, x, y, w, h, s, size=18, bold=False, color=NAVY):
            tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
            tf.word_wrap = True
            for i, line in enumerate(s.splitlines() or [""]):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text, p.font.size, p.font.bold, p.font.color.rgb = line, Pt(size), bold, RGBColor(*color)
            return tf

        def page(title, kicker):
            s = prs.slides.add_slide(blank)
            bar = s.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.12))
            bar.fill.solid(); bar.fill.fore_color.rgb = RGBColor(*ORANGE); bar.line.fill.background()
            text(s, 0.6, 0.35, 12, 0.4, kicker.upper(), 12, True, ORANGE)
            text(s, 0.6, 0.7, 12, 0.8, title, 30, True)
            text(s, 0.6, 7.0, 12, 0.3, f"{client} · {per} · DRAFT for CFO review", 10, False, GREY)
            return s

        def table(slide, rows, x, y, w, col_w=None):
            t = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(0.4 * len(rows))).table
            for r, row in enumerate(rows):
                for c, val in enumerate(row):
                    cell = t.cell(r, c)
                    cell.text = str(val)
                    para = cell.text_frame.paragraphs[0]
                    para.font.size, para.font.bold = Pt(13), r == 0
                    if r == 0:
                        cell.fill.solid(); cell.fill.fore_color.rgb = RGBColor(*NAVY); para.font.color.rgb = RGBColor(255, 255, 255)
            if col_w:
                for c, cw in enumerate(col_w):
                    t.columns[c].width = Inches(cw)

        cover = prs.slides.add_slide(blank)
        bg = cover.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height)
        bg.fill.solid(); bg.fill.fore_color.rgb = RGBColor(*NAVY); bg.line.fill.background()
        text(cover, 0.8, 2.4, 11, 1, client, 40, True, (255, 255, 255))
        text(cover, 0.8, 3.4, 11, 0.8, f"Board update · {self.bcfg('label', per)}", 26, False, ORANGE)
        text(cover, 0.8, 6.4, 11, 0.5, "DRAFT for CFO review", 14, False, (0xC9, 0xD1, 0xDE))

        s = page("Highlights", "Summary")
        text(s, 0.6, 1.8, 12, 2, "\n".join(f"•  {h}" for h in headline.splitlines() if h.strip()), 20)
        tiles = [x for x in k if x["kpi"] in ("ARR", "Net new ARR", "Cash", "Runway (months)", "Headcount")]
        for i, x in enumerate(tiles):
            box = s.shapes.add_shape(1, Inches(0.6 + i * 2.45), Inches(4.4), Inches(2.25), Inches(1.6))
            box.fill.solid(); box.fill.fore_color.rgb = RGBColor(0xF3, 0xF5, 0xF8); box.line.fill.background()
            v = x["value"]
            shown = usd(v) if isinstance(v, (int, float)) and x["kpi"] not in ("Headcount", "Runway (months)") else self._val(v)
            text(s, 0.75 + i * 2.45, 4.55, 2, 0.5, x["kpi"], 12, True, GREY)
            text(s, 0.75 + i * 2.45, 5.0, 2, 0.8, shown, 24, True)

        s = page("Financials vs prior month and budget", "Consolidated P&L")
        table(s, [("", prior, per, "Budget")] + self._rows(cur, pri, budget), 0.6, 1.8, 12, [4.5, 2.5, 2.5, 2.5])

        if variances:
            s = page("Budget variances and why", "Explained variances")
            table(s, [("Line", "Actual", "Budget", "Variance", "Why")] +
                  [(v["name"], usd(v["actual"]), usd(v["budget"]), f"{usd(v['variance'])} ({v['pct']:+.1f}%)", v["explanation"]) for v in variances],
                  0.6, 1.8, 12.1, [2.2, 1.5, 1.5, 2.0, 4.9])

        s = page("Watch items", "Risks and open points")
        text(s, 0.6, 1.8, 12, 4.5, "\n".join(f"•  {f.message}" for f in self.findings) or "No watch items.", 16)

        s = page("KPI definitions and sources", "Appendix")
        table(s, [("KPI", "Value", "Definition", "Source")] + [(x["kpi"], self._val(x["value"]), x["definition"], x["source"]) for x in k],
              0.6, 1.6, 12.1, [2.4, 1.8, 5.0, 2.9])
        prs.save(path)
        return path
