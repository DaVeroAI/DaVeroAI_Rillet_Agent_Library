"""Agent 2 · Usage and credit reconciler (order-to-cash)."""
from ..core.agent import Agent, AgentCard


class UsageReconcilerAgent(Agent):
    card = AgentCard(
        id=2, name="Usage and credit reconciler", family="Order-to-cash",
        purpose="Bill usage completely and correctly, and keep prepaid credit balances right",
        trigger="Usage feed lands, before each invoice run",
        reads="Product usage events, contract usage terms, credit balances, usage history",
        writes="Usage records and credit drawdowns in the billing platform",
        steps=["Validate the feed (duplicates, unknown customers)", "Map events to billable metrics",
               "Apply included units, rates and prepaid credit burn-down", "Compare with history and flag spikes",
               "Prepare the load for approval"],
        approver="Billing lead", default_tier=1,
        exceptions=["Duplicate events", "Unknown customer", "Usage spike or drop", "Prepaid credits exhausted"],
        evidence="Load file, events-to-billed reconciliation, variance report",
        kpis=["Unbilled usage found", "Credits issued for usage errors", "Time to close the usage cut-off"],
        builds_on="Usage billing in Zenskar, Tabs and Maxio",
        discovery_questions=["Which pricing models are in use (usage, credits, tiers, hybrid)?",
                             "Where does usage data come from, and how clean is it?"],
    )

    def execute(self):
        terms = {t["customer_id"]: t for t in self.billing.usage_terms()}
        spike = float(self.setting("usage_spike_ratio", 2.0))
        seen, totals, dupes = set(), {}, 0
        events = self.ctx.adapters["usage"].events(self.period)
        for e in events:
            if e["event_id"] in seen:
                dupes += 1
                self.flag("duplicate_event", f"Event {e['event_id']} appears more than once; counted once", e["event_id"], "info")
                continue
            seen.add(e["event_id"])
            if e["customer_id"] not in terms:
                self.flag("unknown_customer", f"{e['quantity']:,} {e['metric']} for {e['customer_id']}, which has no usage terms", e["event_id"])
                continue
            totals[e["customer_id"]] = totals.get(e["customer_id"], 0) + e["quantity"]

        records, drawdowns, review = [], [], False
        for cid, units in sorted(totals.items()):
            t = terms[cid]
            hist = self.billing.usage_history(cid)
            avg = sum(hist) / len(hist) if hist else 0
            if avg and (units / avg > spike or units / avg < 1 / spike):
                review = True
                self.flag("usage_spike", f"{cid}: {units:,} units vs 3-month average {avg:,.0f} ({units / avg:.1f}x)", cid)
            billable_units = max(0, units - t["included_units"])
            amount = round(billable_units / 1000 * t["rate_per_1000"], 2)
            draw = 0.0
            if t.get("prepaid"):
                bal = self.billing.credit_balance(cid)
                draw = round(min(bal, amount), 2)
                if amount > bal:
                    review = True
                    self.flag("credits_exhausted", f"{cid}: usage worth {amount:,.2f} exceeds prepaid credits {bal:,.2f}; {amount - bal:,.2f} billed as overage", cid)
                if draw:
                    drawdowns.append({"customer_id": cid, "amount": draw})
            records.append({"customer_id": cid, "sku": t["sku"], "period": self.period, "units": units,
                            "billable_units": billable_units, "credit_drawdown": draw,
                            "billable_amount": round(amount - draw, 2)})
        total = sum(r["billable_amount"] + r["credit_drawdown"] for r in records)
        if records:
            self.propose("billing", "load_usage",
                         {"period": self.period, "records": records, "credit_drawdowns": drawdowns},
                         f"Load {len(records)} customer usage records for {self.period}",
                         confidence=0.7 if review else 0.97, amount=total, ref=self.period)
        self.report = {"events": len(events), "duplicates_removed": dupes, "customers_billed": len(records),
                       "usage_value": round(total, 2)}
