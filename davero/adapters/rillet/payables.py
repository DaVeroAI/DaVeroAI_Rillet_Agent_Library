"""Rillet bills and vendors, combined with a purchasing system for POs and receipts (P2PAdapter).

Rillet holds bills and vendors but not purchase orders, goods receipts, MRP or vendor bank
details. Those methods are delegated to `purchasing` (Jobscope or Ramp adapter).

Endpoints used: GET /bills, GET /bills/{id}, PUT /bills/{id}, PATCH /bills/{id}/metadata,
GET/POST /vendors.
A bill's PO is read from external_references of type rillet.po_reference_type.
Match status and notes are written to bill metadata (rillet.metadata.bill_match_status / bill_match_note).
"""
from __future__ import annotations

from ..base import P2PAdapter
from .client import amount_of, deterministic_idempotency_key
from .common import RilletLookups


class RilletPayables(P2PAdapter):
    def __init__(self, client, cfg: dict, purchasing: P2PAdapter, lookups: RilletLookups | None = None):
        self.client = client
        self.cfg = cfg
        self.purchasing = purchasing
        self.lk = lookups or RilletLookups(client, cfg)
        self.meta = cfg.get("metadata", {})

    # ---- delegated to the purchasing system (Jobscope or Ramp) -----------------------
    def items(self):
        return self.purchasing.items()

    def planned_orders(self):
        return self.purchasing.planned_orders()

    def last_price(self, item_id):
        return self.purchasing.last_price(item_id)

    def create_po_draft(self, vendor_id, lines, reason):
        return self.purchasing.create_po_draft(vendor_id, lines, reason)

    def vendor_requests(self):
        return self.purchasing.vendor_requests()

    def tin_lookup(self, tin):
        return self.purchasing.tin_lookup(tin)   # TIN matching is not a Rillet service

    def vendor_spend_history(self):
        return self.purchasing.vendor_spend_history()

    # ---- bills -----------------------------------------------------------------------
    def bills(self):
        po_type = self.cfg.get("po_reference_type", "purchase_order")
        status_key = self.meta.get("bill_match_status", "")
        out = []
        for b in self.client.paginate("/bills", "bills", status="UNPAID"):
            md = b.get("metadata") or {}
            po = next((r["id"] for r in b.get("external_references", []) if r.get("type") == po_type), None)
            out.append({"id": b["id"], "vendor_id": b.get("vendor_id"), "vendor_invoice": b.get("expense_number"),
                        "po_id": po, "date": b.get("bill_date"), "entity": self.lk.entity_of(b.get("subsidiary_id")),
                        "status": md.get(status_key) or "received",
                        # Rillet bill lines carry amounts, not quantities: agent 8 matches on value
                        "lines": [{"line": n, "qty": None, "unit_price": amount_of(it["amount"]),
                                   "account": it["account_code"]} for n, it in enumerate(b.get("items", []), 1)]})
        return out

    def update_bill(self, bill_id, status, coding=None, note=""):
        if coding:
            b = self.client.get(f"/bills/{bill_id}")
            items = []
            for it, c in zip(b["items"], coding):
                new = {k: it[k] for k in ("account_code", "amount", "description", "tax_rate", "service_period", "fields") if it.get(k) is not None}
                new["account_code"] = c["account"]
                items.append(new)
            body = {k: b[k] for k in ("vendor_id", "expense_number", "bill_date", "due_date", "impact_date",
                                      "external_references", "exchange_rate") if b.get(k) is not None}
            body["items"] = items   # PUT is a full replace: resend every existing field
            self.client.put(f"/bills/{bill_id}", body)
        md = {}
        if self.meta.get("bill_match_status"):
            md[self.meta["bill_match_status"]] = status
        if self.meta.get("bill_match_note"):
            md[self.meta["bill_match_note"]] = (note or None) and note[:256]
        if md:
            self.client.patch(f"/bills/{bill_id}/metadata", {"metadata": md})

    def purchase_orders(self):
        return self.purchasing.purchase_orders()

    def receipts(self):
        return self.purchasing.receipts()

    # ---- vendors -----------------------------------------------------------------------
    def vendors(self):
        return [{"id": v["id"], "name": v["name"], "approved": True, "tin": v.get("tax_id"), "bank": {},
                 "email_domain": (v.get("email") or "@").split("@")[-1] or None} for v in self.lk.vendors]

    def vendor_items(self, item_id):
        return self.purchasing.vendor_items(item_id)

    def create_vendor_draft(self, request_id, vendor):
        body = {"name": vendor["name"], "external_references": [{"type": self.cfg.get("external_reference_type", "davero"), "id": request_id}]}
        if vendor.get("tin"):
            body["tax_id"] = vendor["tin"]
        return self.client.post("/vendors", body, idempotency_key=deterministic_idempotency_key("vendor", request_id))

    def update_vendor_bank(self, vendor_id, bank, callback_verified_by):
        # Rillet does not store vendor bank details; they live in the payment platform.
        return self.purchasing.update_vendor_bank(vendor_id, bank, callback_verified_by)
