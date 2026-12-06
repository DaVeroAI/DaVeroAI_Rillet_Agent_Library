"""Rillet bank feeds as the source of customer receipts (BankAdapter).

GET /bank-transactions returns net_amount (after bank fees) and fee. Unmatched means
reconciled_transactions is empty. Remittance emails are not stored in Rillet: they come from the
client's AR inbox (wire a mail adapter and pass it as `remittance_source`).
"""
from __future__ import annotations

from datetime import date, timedelta

from ..base import BankAdapter
from .client import amount_of
from .common import RilletLookups


class RilletBank(BankAdapter):
    def __init__(self, client, cfg: dict, lookups: RilletLookups | None = None, remittance_source=None):
        self.client = client
        self.cfg = cfg
        self.lk = lookups or RilletLookups(client, cfg)
        self.remittance_source = remittance_source

    def receipts(self):
        as_of = date.fromisoformat(self.cfg.get("_as_of", date.today().isoformat()))
        since = (as_of - timedelta(days=int(self.cfg.get("receipt_lookback_days", 30)))).isoformat()
        out = []
        for t in self.client.paginate("/bank-transactions", "bank_transactions", **{"date.gte": since, "date.lte": as_of.isoformat()}):
            amt = amount_of(t.get("net_amount"))
            if amt <= 0 or t.get("pending") or t.get("excluded") or t.get("reconciled_transactions"):
                continue
            out.append({"id": t["id"], "date": t["date"], "amount": amt, "fee": amount_of(t.get("fee")),
                        "payer": (t.get("merchant") or t.get("name") or "").upper(), "memo": t.get("name") or "",
                        "entity": self.lk.entity_of(t.get("subsidiary_id"))})
        return out

    def remittance(self, receipt_id):
        return self.remittance_source(receipt_id) if self.remittance_source else None
