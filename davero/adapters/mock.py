"""In-memory adapters over the sandbox store. Every write is recorded in store['writes']."""
from __future__ import annotations

import datetime as _dt

from .base import (BankAdapter, BillingAdapter, CommsAdapter, CRMAdapter, LedgerAdapter,
                   P2PAdapter, ReportingAdapter, UsageFeedAdapter, PayrollAdapter, ExternalLedgerAdapter)


def _log(store, system, action, **data):
    store["writes"].append({"ts": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
                            "system": system, "action": action, **data})


class MockCRM(CRMAdapter):
    def __init__(self, store):
        self.s = store

    def closed_won_deals(self):
        return [d for d in self.s["crm"]["deals"] if d["stage"] == "closed_won"]

    def contract_text(self, ref):
        return self.s["contract_texts"].get(ref, "")

    def price_book(self):
        return {p["sku"]: p for p in self.s["crm"]["price_book"]}

    def open_pipeline(self):
        return [d for d in self.s["crm"]["deals"] if d["stage"] not in ("closed_won", "closed_lost")]


class MockBilling(BillingAdapter):
    def __init__(self, store, platform):
        self.s = store
        self.b = store["billing"]
        self.platform = platform

    def customers(self):
        return self.b["customers"]

    def customer(self, cid):
        return next((c for c in self.b["customers"] if c["id"] == cid), None)

    def find_customer_by_name(self, name):
        n = name.strip().lower()
        return next((c for c in self.b["customers"] if c["name"].lower() == n), None)

    def subscriptions(self, customer_id=None):
        return [s for s in self.b["subscriptions"] if customer_id in (None, s["customer_id"])]

    def create_subscription(self, customer, subscription):
        if not self.customer(customer["id"]):
            self.b["customers"].append(customer)
        self.b["subscriptions"].append(subscription)
        _log(self.s, self.platform, "create_subscription", ref=subscription["id"])

    def usage_terms(self):
        return self.b["usage_terms"]

    def credit_balance(self, customer_id):
        return float(self.b["credit_balances"].get(customer_id, 0.0))

    def usage_history(self, customer_id):
        return self.b["usage_history"].get(customer_id, [])

    def load_usage(self, period, records, credit_drawdowns):
        self.b.setdefault("usage_loads", []).append({"period": period, "records": records})
        for d in credit_drawdowns:
            self.b["credit_balances"][d["customer_id"]] = round(self.credit_balance(d["customer_id"]) - d["amount"], 2)
        _log(self.s, self.platform, "load_usage", period=period, records=len(records))

    def invoices(self, status=None):
        return [i for i in self.b["invoices"] if status in (None, i["status"])]

    def _inv(self, invoice_id):
        return next(i for i in self.b["invoices"] if i["id"] == invoice_id)

    def hold_invoice(self, invoice_id, reason):
        inv = self._inv(invoice_id)
        inv["status"], inv["hold_reason"] = "held", reason
        _log(self.s, self.platform, "hold_invoice", ref=invoice_id, reason=reason)

    def release_invoice(self, invoice_id):
        self._inv(invoice_id)["status"] = "open"
        _log(self.s, self.platform, "release_invoice", ref=invoice_id)

    def apply_payment(self, invoice_id, amount, receipt_id, fee_writeoff=0.0):
        inv = self._inv(invoice_id)
        inv["amount_paid"] = round(inv.get("amount_paid", 0) + amount + fee_writeoff, 2)
        if inv["amount_paid"] >= inv["total"] - 0.005:
            inv["status"] = "paid"
        self.b["payments"].append({"invoice_id": invoice_id, "amount": amount, "receipt_id": receipt_id,
                                   "fee_writeoff": fee_writeoff})
        _log(self.s, self.platform, "apply_payment", ref=invoice_id, amount=amount, receipt=receipt_id)

    def apply_receipt(self, receipt_id, allocations, fee_writeoff=0.0):
        for n, a in enumerate(allocations):
            self.apply_payment(a["invoice_id"], a["amount"], receipt_id, fee_writeoff if n == 0 else 0.0)

    def payments(self):
        return self.b["payments"]

    def promises(self):
        return self.b["promises"]

    def record_promise(self, invoice_id, amount, promise_date, note=""):
        self.b["promises"].append({"invoice_id": invoice_id, "amount": amount, "promise_date": promise_date,
                                   "kept": None, "note": note})
        _log(self.s, self.platform, "record_promise", ref=invoice_id)

    def contract_modifications(self):
        return self.b["contract_modifications"]

    def revenue_schedule(self, contract_id):
        return self.b["revenue_schedules"][contract_id]

    def update_revenue_schedule(self, contract_id, effective, note, monthly_amount=None, total_consideration=None):
        sch = self.b["revenue_schedules"][contract_id]
        sch.setdefault("changes", []).append({"effective": effective, "monthly_amount": monthly_amount,
                                              "total_consideration": total_consideration, "note": note})
        if monthly_amount is not None:
            sch["monthly_amount"] = monthly_amount
        if total_consideration is not None:
            sch["total_consideration"] = total_consideration
        _log(self.s, self.platform, "update_revenue_schedule", ref=contract_id)

    def retry_sync(self, ref, note=""):
        for e in self.b["sync_log"]:
            if e["ref"] == ref:
                e["status"] = "retry_requested"
        _log(self.s, self.platform, "retry_sync", ref=ref, note=note)

    def subledger(self, entity):
        return self.b["subledger"][entity]

    def sync_log(self):
        return self.b["sync_log"]

    def revenue_drivers(self, period):
        return self.b["revenue_drivers"].get(period, [])

    def mrr(self, period):
        return float(self.b["mrr"][period])


class MockLedger(LedgerAdapter):
    """Stands in for Rillet."""

    def __init__(self, store):
        self.s = store
        self.l = store["ledger"]

    def entities(self):
        return self.l["entities"]

    def post_journal_entry(self, entity, date, lines, memo, support=None, source="", reversal_date=None):
        dr = round(sum(x.get("debit", 0) for x in lines), 2)
        cr = round(sum(x.get("credit", 0) for x in lines), 2)
        if dr != cr:
            raise ValueError(f"Unbalanced entry: debits {dr} credits {cr}")
        je_id = f"JE-{len(self.l['journal_entries']) + 1:05d}"
        self.l["journal_entries"].append({"id": je_id, "entity": entity, "date": date, "lines": lines,
                                          "memo": memo, "support": support or {}, "source": source,
                                          "reversal_date": reversal_date})
        _log(self.s, "rillet", "post_journal_entry", ref=je_id, entity=entity, amount=dr)

    def balances(self, entity, period):
        return self.l["balances"][entity][period]

    def trial_balance(self, entity, period):
        return self.l["trial_balance"][entity][period]

    def budget(self, entity, period):
        return self.l["budget"][entity][period]

    def intercompany_transactions(self, period):
        return [t for t in self.l["intercompany_transactions"] if t["period"] == period]

    def recurring_schedules(self):
        return self.l["recurring_schedules"]

    def close_checklist(self):
        return self.l["close_checklist"]

    def system_status(self):
        return self.l["system_status"]

    def prior_accruals(self, period):
        return [a for a in self.l["accruals"] if a["period"] == period]

    def journal_entries(self):
        return self.l["journal_entries"]

    def expense_drivers(self, period):
        return self.l["expense_drivers"].get(period, [])

    def account_name(self, account):
        return self.l["account_names"].get(account, account)


class MockUsageFeed(UsageFeedAdapter):
    def __init__(self, store):
        self.s = store

    def events(self, period):
        feed = self.s["usage_feed"]
        return feed["events"] if feed["period"] == period else []


class MockBank(BankAdapter):
    def __init__(self, store):
        self.s = store

    def receipts(self):
        return self.s["bank"]["receipts"]

    def remittance(self, receipt_id):
        return self.s["bank"]["remittances"].get(receipt_id)


class MockP2P(P2PAdapter):
    def __init__(self, store, platform):
        self.s = store
        self.p = store["p2p"]
        self.platform = platform

    def items(self):
        return {i["id"]: i for i in self.p["items"]}

    def planned_orders(self):
        return self.p["planned_orders"]

    def vendors(self):
        return self.p["vendors"]

    def vendor(self, vid):
        return next((v for v in self.p["vendors"] if v["id"] == vid), None)

    def vendor_items(self, item_id):
        return [v for v in self.p["vendor_items"] if v["item_id"] == item_id]

    def last_price(self, item_id):
        return self.p["last_prices"].get(item_id)

    def create_po_draft(self, vendor_id, lines, reason):
        po_id = f"PO-D{len(self.p['po_drafts']) + 1:04d}"
        self.p["po_drafts"].append({"id": po_id, "vendor_id": vendor_id, "lines": lines, "reason": reason,
                                    "status": "draft_awaiting_release"})
        _log(self.s, self.platform, "create_po_draft", ref=po_id, vendor=vendor_id)

    def purchase_orders(self):
        return self.p["purchase_orders"]

    def receipts(self):
        return self.p["receipts"]

    def bills(self):
        return self.p["bills"]

    def update_bill(self, bill_id, status, coding=None, note=""):
        b = next(x for x in self.p["bills"] if x["id"] == bill_id)
        b["status"], b["note"] = status, note
        if coding:
            b["coding"] = coding
        _log(self.s, self.platform, "update_bill", ref=bill_id, status=status)

    def vendor_requests(self):
        return self.p["vendor_requests"]

    def tin_lookup(self, tin):
        return self.p["tin_registry"].get(tin)

    def create_vendor_draft(self, request_id, vendor):
        self.p["vendors"].append({**vendor, "status": "draft"})
        _log(self.s, self.platform, "create_vendor_draft", ref=request_id)

    def update_vendor_bank(self, vendor_id, bank, callback_verified_by):
        v = self.vendor(vendor_id)
        v["bank"] = bank
        _log(self.s, self.platform, "update_vendor_bank", ref=vendor_id, callback=callback_verified_by)

    def vendor_spend_history(self):
        return self.p["vendor_spend_history"]


class MockPayroll(PayrollAdapter):
    def __init__(self, store):
        self.p = store.get("payroll", {"pay_runs": [], "employees": [], "departments": [], "bonus_plans": {}})

    def pay_runs(self, period):
        return [r for r in self.p["pay_runs"] if r["pay_date"].startswith(period)]

    def employees(self):
        return self.p["employees"]

    def departments(self):
        return self.p["departments"]

    def bonus_plans(self):
        return self.p["bonus_plans"]


class MockExternalLedgers(ExternalLedgerAdapter):
    def __init__(self, store):
        self.x = store.get("external_ledgers", {"sources": [], "trial_balances": {}, "account_names": {}})

    def sources(self):
        return self.x["sources"]

    def trial_balance(self, entity, period):
        return self.x["trial_balances"].get(entity, {}).get(period, {})

    def account_name(self, entity, account):
        return self.x["account_names"].get(entity, {}).get(account, account)


class MockComms(CommsAdapter):
    def __init__(self, store):
        self.s = store

    def notify(self, channel, text):
        self.s["outbox"].append({"type": "slack", "channel": channel, "text": text})

    def send_email(self, to, subject, body, ref=""):
        self.s["outbox"].append({"type": "email", "to": to, "subject": subject, "body": body, "ref": ref})
        _log(self.s, "email", "send_email", ref=ref, to=to)


class MockReporting(ReportingAdapter):
    def __init__(self, store):
        self.s = store

    def publish_pack(self, period, path, recipients):
        self.s["outbox"].append({"type": "pack", "period": period, "path": path, "to": recipients})
        _log(self.s, "reporting", "publish_pack", ref=period)


def build_mock_adapters(store: dict, config: dict) -> dict:
    """Sandbox adapters. For live platforms use davero.adapters.factory.build_adapters."""
    systems = config.get("systems", {})
    return {
        "crm": MockCRM(store),
        "billing": MockBilling(store, systems.get("billing", "maxio")),
        "ledger": MockLedger(store),
        "bank": MockBank(store),
        "usage": MockUsageFeed(store),
        "p2p": MockP2P(store, systems.get("p2p", "jobscope")),
        "comms": MockComms(store),
        "reporting": MockReporting(store),
        "payroll": MockPayroll(store),
        "external_ledgers": MockExternalLedgers(store),
    }
