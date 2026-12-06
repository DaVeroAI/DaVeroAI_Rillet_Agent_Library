"""Agent 11 · Intercompany and subledger reconciler (record-to-report).

Ties the billing platform (AR, deferred revenue) to Rillet every day, and pairs intercompany
balances across entities. Differences are explained from the sync log and intercompany records;
anything left over is an exception. Sync log amounts are signed as their effect on
(billing balance - GL balance).
"""
from ..core.agent import Agent, AgentCard
from ..core.util import period_end

SUBLEDGER_TO_GL = {"accounts_receivable": "1100", "deferred_revenue": "2400"}
# (entity holding the receivable, its account, counterparty entity, counterparty payable account)
IC_PAIRS = [("US01", "1300", "UK01", "2300")]


class SubledgerReconcilerAgent(Agent):
    card = AgentCard(
        id=11, name="Intercompany and subledger reconciler", family="Record-to-report",
        purpose="Keep billing, AR and intercompany balances tied to Rillet every day, not just at close",
        trigger="Daily, plus close day 1",
        reads="Billing subledger balances and sync log; Rillet balances by entity; intercompany records",
        writes="Reconciliations; sync retries in billing; correcting and elimination entries in Rillet",
        steps=["Tie AR and deferred revenue in billing to Rillet", "Explain differences from the sync log",
               "Pair intercompany balances across entities", "Propose correcting and elimination entries",
               "Route unexplained differences to the accountant"],
        approver="Accountant", default_tier=1,
        exceptions=["Unexplained difference above threshold", "Sync failure", "One-sided intercompany charge"],
        evidence="Reconciliation per account and entity, difference log, entries with support",
        kpis=["Unreconciled differences at close", "Days to reconcile"],
        builds_on="Rillet multi-entity consolidation and native billing integrations",
        discovery_questions=["How many entities?", "Where do billing and the GL disagree most often today?"],
    )

    def execute(self):
        thr = float(self.setting("recon_threshold", 500))
        end = period_end(self.period)
        recs = []
        sync = self.billing.sync_log()
        same = getattr(self.billing, "same_system_as_ledger", False)
        if same:
            self.flag("subledger_not_applicable", "Billing runs in the ledger itself (Rillet): no billing-to-GL tie-out needed", "", "info")
        for entity in ([] if same else self.ledger.entities()):
            gl = self.ledger.balances(entity, self.period)
            sub = self.billing.subledger(entity)
            for key, acct in SUBLEDGER_TO_GL.items():
                diff = round(sub[key] - gl.get(acct, 0.0), 2)
                explained = 0.0
                for e in sync:
                    if e["entity"] != entity or e["account"] != key:
                        continue
                    if e["status"] == "failed":
                        explained += e["amount"]
                        self.flag("sync_failure", f"{entity} {e['object']} {e['ref']} ({e['amount']:,.2f}) did not reach Rillet: {e['error']}", e["ref"])
                        self.propose("billing", "retry_sync", {"ref": e["ref"], "note": "Fix the mapping, then retry"},
                                     f"Retry sync of {e['ref']} after fixing: {e['error']}", confidence=0.9, amount=abs(e["amount"]), ref=e["ref"])
                    elif e["status"] == "posted_after_cutoff":
                        explained += e["amount"]
                        self.flag("timing_difference", f"{entity} {e['ref']} posted after cut-off ({e['amount']:,.2f}); clears next period", e["ref"], "info")
                unexplained = round(diff - explained, 2)
                if abs(unexplained) > thr:
                    self.flag("unexplained_difference", f"{entity} {key}: {unexplained:,.2f} unexplained (billing {sub[key]:,.2f} vs GL {gl.get(acct, 0):,.2f})", f"{entity}/{acct}", "block")
                recs.append({"entity": entity, "account": acct, "item": key, "billing": sub[key], "gl": gl.get(acct, 0.0),
                             "difference": diff, "explained": round(explained, 2), "unexplained": unexplained})

        for e_rec, a_rec, e_pay, a_pay in IC_PAIRS:
            receivable = self.ledger.balances(e_rec, self.period).get(a_rec, 0.0)
            payable = self.ledger.balances(e_pay, self.period).get(a_pay, 0.0)
            diff = round(receivable - payable, 2)
            if abs(diff) > 0.005:
                one_sided = [t for t in self.ledger.intercompany_transactions(self.period)
                             if t["from_entity"] == e_rec and t["to_entity"] == e_pay and e_pay not in t["recorded_by"]]
                fix = round(sum(t["amount"] for t in one_sided), 2)
                for t in one_sided:
                    self.flag("one_sided_intercompany", f"{t['id']} {t['description']} {t['amount']:,.2f} recorded by {e_rec} only", t["id"])
                    self.propose("ledger", "post_journal_entry", {
                        "entity": e_pay, "date": end, "memo": f"Record {t['id']} {t['description']}",
                        "lines": [{"account": t.get("expense_account", "6500"), "debit": t["amount"], "credit": 0},
                                  {"account": a_pay, "debit": 0, "credit": t["amount"]}],
                        "support": {"intercompany": t["id"]}, "source": "agent-11"},
                        f"Book missing side of {t['id']} in {e_pay}", confidence=0.9, amount=t["amount"], ref=t["id"])
                if abs(diff - fix) > thr:
                    self.flag("unexplained_intercompany", f"{e_rec}/{e_pay} intercompany off by {diff - fix:,.2f} after known items", f"{e_rec}-{e_pay}", "block")
            self.propose("ledger", "post_journal_entry", {
                "entity": "CONSOL", "date": end, "memo": f"Eliminate intercompany {e_rec}/{e_pay} {self.period}",
                "lines": [{"account": a_pay, "debit": receivable, "credit": 0}, {"account": a_rec, "debit": 0, "credit": receivable}],
                "support": {"pair": [e_rec, a_rec, e_pay, a_pay]}, "source": "agent-11"},
                f"Consolidation elimination {receivable:,.2f} (after the correcting entry posts)", confidence=0.9, amount=receivable, ref=f"ELIM-{self.period}")
            recs.append({"entity": f"{e_rec}/{e_pay}", "account": f"{a_rec}/{a_pay}", "item": "intercompany",
                         "billing": receivable, "gl": payable, "difference": diff, "explained": diff, "unexplained": 0.0})
        self.report = {"reconciliations": len(recs), "unexplained_items": sum(1 for r in recs if abs(r["unexplained"]) > thr),
                       "detail": recs}
