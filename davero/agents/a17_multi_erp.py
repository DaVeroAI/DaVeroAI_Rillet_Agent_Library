"""Agent 17 · Multi-ERP consolidation bridge (record-to-report).

Rillet consolidates the subsidiaries it holds: intercompany eliminations post with each entry, and
P&L and balance sheet translate to the reporting currency with CTA. Entities still running on
another ERP (an acquisition on NetSuite, a country on QuickBooks or Xero) sit outside that until
they migrate. This agent brings them in every month:

  1. pull each outside entity's trial balance (period activity, local currency)
  2. check it balances and every account maps to the Rillet chart of accounts
  3. check intercompany against the Rillet counterpart before anything posts
  4. propose one summary entry per entity into its Rillet subsidiary, in local currency, so Rillet
     translates and consolidates it with everything else
"""
from ..core.agent import Agent, AgentCard
from ..core.util import period_end, prev_period


class MultiERPAgent(Agent):
    card = AgentCard(
        id=17, name="Multi-ERP consolidation bridge", family="Record-to-report",
        purpose="Bring entities still on other ERPs into Rillet's consolidation every month, mapped, checked and reconciled",
        trigger="Close calendar, after each outside entity closes its books",
        reads="Trial balances from NetSuite, QuickBooks, Xero or Sage Intacct; account mappings; Rillet intercompany balances",
        writes="Draft summary journal entries into each entity's Rillet subsidiary (local currency)",
        steps=["Pull the period trial balance from each outside ERP", "Check it balances and every account is mapped",
               "Check the subsidiary currency matches the source", "Reconcile intercompany with the Rillet counterpart",
               "Draft one summary entry per entity for Rillet to translate and consolidate", "Route to the consolidation accountant"],
        approver="Consolidation accountant, then controller", default_tier=1,
        exceptions=["Trial balance does not balance", "Account not mapped to the Rillet chart", "Currency mismatch",
                    "Intercompany does not agree with the Rillet counterpart", "Trial balance missing"],
        evidence="Mapped trial balance per entity with source account detail; intercompany tie-out",
        kpis=["Days from outside close to consolidated numbers", "Unmapped accounts per month", "Intercompany differences at close"],
        builds_on="Rillet multi-entity consolidation, intercompany eliminations and CTA; journal entry API",
        discovery_questions=["Which entities are not on Rillet yet, and on which ERP?", "When does each one close?",
                             "Who owns the chart-of-accounts mapping?", "Is migration to Rillet planned, and when?"],
    )

    def mcfg(self, key, default=None):
        return self.ctx.config.get("multi_erp", {}).get(key, default)

    def _rillet_balance(self, entity, period, account):
        try:
            return float(self.ledger.balances(entity, period).get(account, 0.0))
        except KeyError:
            return 0.0   # no prior import for this entity yet

    def execute(self):
        per, end = self.period, period_end(self.period)
        mappings, currencies = self.mcfg("mappings", {}), self.mcfg("rillet_currency", {})
        ic_rules, ic_tol = self.mcfg("intercompany", []), float(self.mcfg("ic_tolerance", 1.0))
        imported, blocked, summary = [], [], {}

        for src in self.external_ledgers.sources():
            ent, system = src["entity"], src["system"]
            tb = self.external_ledgers.trial_balance(ent, per)
            if not tb:
                self.flag("tb_missing", f"{ent} ({system}): no trial balance for {per} yet", ent, "block")
                blocked.append(ent)
                continue
            net = round(sum(tb.values()), 2)
            if abs(net) > 0.01:
                self.flag("tb_unbalanced", f"{ent} ({system}) trial balance is out by {net:,.2f}; ask the entity to re-export", ent, "block")
                blocked.append(ent)
                continue
            mapping = mappings.get(ent, {})
            unmapped = {a: v for a, v in tb.items() if a not in mapping}
            if unmapped:
                detail = ", ".join(f"{self.external_ledgers.account_name(ent, a)} ({a}) {v:,.2f}" for a, v in unmapped.items())
                self.flag("unmapped_account", f"{ent} ({system}): map to the Rillet chart before import: {detail}", ent, "block")
                blocked.append(ent)
                continue
            if currencies.get(ent) and currencies[ent] != src["currency"]:
                self.flag("currency_mismatch", f"{ent}: source books in {src['currency']} but the Rillet subsidiary is {currencies[ent]}", ent, "block")
                blocked.append(ent)
                continue

            mapped: dict = {}
            detail = []
            for a, v in tb.items():
                mapped[mapping[a]] = round(mapped.get(mapping[a], 0.0) + v, 2)
                detail.append({"source_account": a, "source_name": self.external_ledgers.account_name(ent, a), "rillet_account": mapping[a], "amount": v})

            # Intercompany: the outside entity's balance after this import vs the Rillet counterpart.
            for rule in ic_rules:
                if rule["source_entity"] != ent:
                    continue
                acct = mapping.get(rule["source_account"], rule["source_account"])
                after = self._rillet_balance(ent, prev_period(per), acct) - mapped.get(acct, 0.0)   # liability, natural sign
                counter = self._rillet_balance(rule["rillet_entity"], per, rule["rillet_account"])
                if abs(after - counter) > ic_tol:
                    self.flag("intercompany_mismatch", f"{ent} owes {rule['rillet_entity']} {after:,.2f} in {system} but {rule['rillet_entity']} "
                              f"{rule['rillet_account']} shows {counter:,.2f} (difference {after - counter:,.2f}); agree it before eliminations", ent)

            lines = [{"account": a, "debit": v if v > 0 else 0, "credit": -v if v < 0 else 0} for a, v in sorted(mapped.items()) if v]
            total = round(sum(x["debit"] for x in lines), 2)
            self.propose("ledger", "post_journal_entry", {
                "entity": ent, "date": end, "memo": f"{ent} {system} trial balance import {per} ({src['currency']})",
                "lines": lines, "source": "agent-17", "support": {"system": system, "currency": src["currency"], "mapping": detail}},
                f"Import {ent} from {system} into Rillet for consolidation", confidence=0.95, amount=total, ref=f"MERP-{ent}-{per}")
            imported.append(ent)
            summary[ent] = {"system": system, "currency": src["currency"],
                            "revenue": round(-sum(v for a, v in mapped.items() if a.startswith("4")), 2),
                            "expenses": round(sum(v for a, v in mapped.items() if a[:1] in "56"), 2)}
        self.report = {"imported": ", ".join(imported) or "none", "blocked": ", ".join(blocked) or "none", "entities": summary}
