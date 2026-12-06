"""Rillet as the billing and receivables system (BillingAdapter), for clients that bill in Rillet.

Endpoints used (API version 4):
  GET/POST /customers                       customer lookup and creation
  GET  /contracts, POST /draft-contracts    subscriptions; new deals become DRAFT contracts for approval
  GET/PATCH /contract-items/{id}/usage      raw usage quantities (Rillet prices them)
  GET  /invoices, PATCH /invoices/{id}/metadata   invoice review; holds are a metadata flag
  POST /invoices/{id}/payments              direct payment recording
  POST /bank-transactions/reconcile/transactions   cash matching (preferred for receipts)
  GET  /reports/arr-waterfall               MRR and revenue drivers by customer
  POST /contracts/{id}/amendments/preview, POST /contracts/{id}/amendments

Setup needed in Rillet: metadata definitions on invoices for the hold flag and promises to pay
(keys in config rillet.metadata), an external reference type for DaveroAI (rillet.external_reference_type),
and the SKU -> product id map (rillet.products).
"""
from __future__ import annotations

from datetime import date, timedelta

from ..base import BillingAdapter
from .client import amount_of, deterministic_idempotency_key, money
from .common import RilletLookups, period_bounds, prev_period

STATUS_MAP = {"open": ["UNPAID", "PARTIALLY_PAID"], "paid": ["PAID"], "draft": ["UNBILLED"],
              "credited": ["CREDITED", "PARTIALLY_CREDITED"]}
INTERVAL = {"monthly": 1, "quarterly": 3, "annual": 12, "yearly": 12}


def _add_months(d: str, months: int) -> str:
    y, m, day = map(int, d.split("-"))
    m0 = m - 1 + months
    y, m = y + m0 // 12, m0 % 12 + 1
    return (date(y, m, 1) - timedelta(days=1)).isoformat() if day == 1 else f"{y}-{m:02d}-{day:02d}"


class RilletBilling(BillingAdapter):
    platform = "rillet"
    books_bank_fees = True          # cash matching books the fee through rillet.bank_fees_account_id
    same_system_as_ledger = True    # no billing-to-GL reconciliation needed (agent 11 skips it)

    def __init__(self, client, cfg: dict, lookups: RilletLookups | None = None):
        self.client = client
        self.cfg = cfg
        self.lk = lookups or RilletLookups(client, cfg)
        self.meta = cfg.get("metadata", {})
        self.ext_type = cfg.get("external_reference_type", "davero")

    # ---- customers ----------------------------------------------------------------
    def _customer(self, c: dict) -> dict:
        md = c.get("metadata") or {}
        tags = [t.strip() for t in md.get(self.meta.get("customer_tags", ""), "").split(",") if t.strip()]
        email = next((e["email"] for e in c.get("emails", []) if e.get("type") == "MAIN_SENDER"), "")
        return {"id": c["id"], "name": c["name"], "entity": None, "email": email, "tags": tags,
                "owner": md.get(self.meta.get("customer_owner", ""), ""),
                "po_required": md.get(self.meta.get("customer_po_required", ""), "").lower() == "true"}

    def customers(self):
        return [self._customer(c) for c in self.client.paginate("/customers", "customers")]

    def find_customer_by_name(self, name):
        hits = (self.client.get("/customers", search=name, limit=25) or {}).get("customers", [])
        exact = [c for c in hits if c["name"].strip().lower() == name.strip().lower()]
        return self._customer(exact[0]) if exact else None

    # ---- contracts -------------------------------------------------------------------
    def _contracts(self, customer_id=None):
        return list(self.client.paginate("/contracts", "contracts", customer_id=customer_id, status="ACTIVE"))

    def subscriptions(self, customer_id=None):
        out = []
        for k in self._contracts(customer_id):
            refs = {r["type"]: r["id"] for r in k.get("external_references", [])}
            out.append({"id": k["id"], "customer_id": k["customer_id"], "start_date": k["start_date"],
                        "source_deal": refs.get(self.ext_type),
                        "lines": [{"sku": self.lk.sku_of(i["product_id"]), "qty": float(i["quantity"]),
                                   "unit_price": amount_of(i["price"].get("amount")), "price_type": i["price"]["type"],
                                   "contract_item_id": i["id"]}
                                  for i in k.get("items", []) if i.get("status", "ACTIVE") == "ACTIVE"]})
        return out

    def create_subscription(self, customer, subscription):
        """Creates the customer if needed, then a DRAFT contract. Rillet's own contract approval
        workflow still applies before anything is invoiced."""
        cust = self.find_customer_by_name(customer["name"])
        if not cust:
            body = {"name": customer["name"],
                    "external_references": [{"type": self.ext_type, "id": subscription["source_deal"]}]}
            if customer.get("email"):
                body["emails"] = [{"email": customer["email"], "type": "MAIN_SENDER"}]
            cust = self.client.post("/customers", body,
                                    idempotency_key=deterministic_idempotency_key("customer", subscription["source_deal"]))
        entity = customer.get("entity") or next(iter(self.lk.entity_map()))
        currency = self.lk.currency(entity)
        months = int(subscription.get("term_months") or 12)
        interval = INTERVAL.get(subscription.get("billing_frequency", "monthly"), 1)
        items, total = [], 0.0
        for line in subscription["lines"]:
            unit = self.cfg.get("sku_units", {}).get(line["sku"], "month")
            if unit == "usage":
                per = int(self.cfg.get("usage_units_per_price", 1000))
                price = {"type": "USAGE", "interval_months": interval, "billing_scheme": "PER_UNIT",
                         "amount": money(line["unit_price"], currency, 4), "units": per}
                qty = 1
            elif unit == "one-time":
                price = {"type": "ONE_TIME", "amount": money(line["unit_price"], currency)}
                qty = line["qty"]
                total += line["unit_price"] * qty
            else:
                # Our prices are monthly; Rillet's amount is per billing interval (confirm in sandbox).
                price = {"type": "FIXED_RECURRING", "interval_months": interval,
                         "amount": money(line["unit_price"] * interval, currency)}
                qty = line["qty"]
                total += line["unit_price"] * qty * months
            items.append({"product_id": self.lk.product_id(line["sku"]), "price": price, "quantity": qty})
        body = {"subsidiary_id": self.lk.subsidiary_id(entity), "customer_id": cust["id"],
                "name": f"{customer['name']} {subscription.get('source_contract', subscription['id'])}",
                "amount": money(total, currency), "close_date": subscription.get("close_date", subscription["start_date"]),
                "scope": "FULL", "items": items, "start_date": subscription["start_date"],
                "end_date": _add_months(subscription["start_date"], months),
                "external_references": [{"type": self.ext_type, "id": subscription["source_deal"]}]}
        return self.client.post("/draft-contracts", body,
                                idempotency_key=deterministic_idempotency_key("draft-contract", subscription["source_deal"]))

    def preview_amendment(self, contract_id, body):
        return self.client.post(f"/contracts/{contract_id}/amendments/preview", body)

    def amend_contract(self, contract_id, body):
        return self.client.post(f"/contracts/{contract_id}/amendments", body,
                                idempotency_key=deterministic_idempotency_key("amend", contract_id, body))

    def contract_modifications(self):
        raise NotImplementedError("Rillet runs amendments itself: trigger agent 6 from the CONTRACT/UPDATED "
                                  "webhook and check Rillet's result with preview_amendment()")

    def revenue_schedule(self, contract_id):
        raise NotImplementedError("Revenue schedules are owned by Rillet's revenue engine")

    def update_revenue_schedule(self, contract_id, effective, note, monthly_amount=None, total_consideration=None):
        raise NotImplementedError("Change revenue in Rillet through amend_contract(), not by editing schedules")

    # ---- usage -------------------------------------------------------------------------
    def usage_terms(self):
        terms = []
        for k in self._contracts():
            for i in k.get("items", []):
                p = i.get("price", {})
                if p.get("type") != "USAGE" or i.get("status", "ACTIVE") != "ACTIVE":
                    continue
                per = p.get("units") or 1
                rate = amount_of(p.get("amount")) / per * 1000 if p.get("amount") else 0.0
                included = 0
                if p.get("billing_scheme") == "TIERED" and p.get("tiers"):
                    t0 = p["tiers"][0]
                    if not amount_of(t0.get("per_unit_price")) and not amount_of(t0.get("flat_price")):
                        included = t0.get("up_to", 0)
                terms.append({"customer_id": k["customer_id"], "metric": "usage", "sku": self.lk.sku_of(i["product_id"]),
                              "rate_per_1000": rate, "included_units": included, "prepaid": False,
                              "contract_item_id": i["id"]})
        return terms

    def credit_balance(self, customer_id):
        return 0.0   # prepaid credit balances are not exposed by the Rillet API (v4)

    def usage_history(self, customer_id):
        item = next((t["contract_item_id"] for t in self.usage_terms() if t["customer_id"] == customer_id), None)
        if not item:
            return []
        by_month: dict = {}
        for u in (self.client.get(f"/contract-items/{item}/usage") or {}).get("usage", []):
            by_month[u["date"][:7]] = by_month.get(u["date"][:7], 0) + float(u["quantity"])
        return [by_month[m] for m in sorted(by_month)][-3:]

    def load_usage(self, period, records, credit_drawdowns):
        """Sends raw quantities; Rillet applies the contract's pricing. Re-sending overwrites the same date."""
        items = {t["customer_id"]: t["contract_item_id"] for t in self.usage_terms()}
        _, end = period_bounds(period)
        for r in records:
            item = items.get(r["customer_id"])
            if not item:
                raise KeyError(f"No active usage contract item for customer {r['customer_id']}")
            if r["units"] > 0:
                self.client.patch(f"/contract-items/{item}/usage", {"usage": [{"date": end, "quantity": r["units"]}]})

    # ---- invoices ------------------------------------------------------------------------
    def _invoice(self, inv: dict) -> dict:
        md = inv.get("metadata") or {}
        hold = md.get(self.meta.get("invoice_hold", ""))
        subtotal, total, due = amount_of(inv["subtotal"]), amount_of(inv["total"]), amount_of(inv["amount_due"])
        status = "held" if hold else next((k for k, v in STATUS_MAP.items() if inv["status"] in v), inv["status"].lower())
        return {"id": inv["id"], "number": inv["invoice_number"], "customer_id": inv["customer_id"],
                "lines": [{"sku": self.lk.sku_of(i["product_id"]), "qty": float(i["quantity"]),
                           "unit_price": amount_of(i["gross_rate"])} for i in inv.get("items", [])],
                "subtotal": subtotal, "total": total, "amount_paid": round(total - due, 2),
                "tax_rate": round(amount_of(inv["taxed_amount"]) / subtotal, 4) if subtotal else 0.0,
                "status": status, "hold_reason": hold, "issue_date": inv["invoice_date"], "due_date": inv["due_date"],
                "po_number": inv.get("purchase_order_number"), "period": inv["invoice_date"][:7],
                "entity": self.lk.entity_of(inv.get("subsidiary_id"))}

    def invoices(self, status=None):
        if status == "held":
            return [i for i in self.invoices() if i["status"] == "held"]
        statuses = STATUS_MAP.get(status, [None]) if status else [None]
        out = []
        for s in statuses:
            out += [self._invoice(i) for i in self.client.paginate("/invoices", "invoices", status=s)]
        return out

    def _set_invoice_meta(self, invoice_id, key, value):
        if not key:
            raise KeyError("Configure the metadata key in rillet.metadata (and create it in Rillet first)")
        return self.client.patch(f"/invoices/{invoice_id}/metadata", {"metadata": {key: value}})

    def hold_invoice(self, invoice_id, reason):
        self._set_invoice_meta(invoice_id, self.meta.get("invoice_hold"), reason[:256].replace("\n", " "))

    def release_invoice(self, invoice_id):
        self._set_invoice_meta(invoice_id, self.meta.get("invoice_hold"), None)

    def apply_payment(self, invoice_id, amount, receipt_id, fee_writeoff=0.0):
        """Direct payment record (when there is no bank transaction to match)."""
        inv = self.client.get(f"/invoices/{invoice_id}")
        currency = inv["total"]["currency"]
        body = {"amount": money(amount, currency), "date": self.cfg.get("_as_of", date.today().isoformat()),
                "account_code": self.cfg["cash_account_code"]}
        return self.client.post(f"/invoices/{invoice_id}/payments", body,
                                idempotency_key=deterministic_idempotency_key("payment", invoice_id, receipt_id, amount))

    def apply_receipt(self, receipt_id, allocations, fee_writeoff=0.0):
        """Match one bank transaction to one or more invoices (Rillet cash matching)."""
        ids = [a["invoice_id"] for a in allocations]
        body = {"transaction_ids": [receipt_id], "invoice_ids": ids}
        if fee_writeoff:
            if not self.cfg.get("bank_fees_account_id"):
                raise KeyError("Set rillet.bank_fees_account_id to book short-pay bank fees")
            body["reconciliation_adjustment"] = {"account_id": self.cfg["bank_fees_account_id"]}
        elif len(ids) > 1:
            currency = self.client.get(f"/invoices/{ids[0]}")["total"]["currency"]
            body["transaction_allocations"] = [{"record_id": a["invoice_id"], "allocation": money(a["amount"], currency)}
                                               for a in allocations]
        return self.client.post("/bank-transactions/reconcile/transactions", body,
                                idempotency_key=deterministic_idempotency_key("match", receipt_id, allocations))

    def payments(self):
        return []   # matched receipts no longer appear as unmatched bank transactions

    def promises(self):
        key = self.meta.get("invoice_promise")
        out = []
        if not key:
            return out
        for i in self.client.paginate("/invoices", "invoices", status="UNPAID"):
            v = (i.get("metadata") or {}).get(key)
            if v:
                d, _, amt = v.partition(" ")
                out.append({"invoice_id": i["id"], "promise_date": d, "amount": float(amt or 0), "kept": None})
        return out

    def record_promise(self, invoice_id, amount, promise_date, note=""):
        self._set_invoice_meta(invoice_id, self.meta.get("invoice_promise"), f"{promise_date} {amount:.2f}")

    # ---- reconciliation: not applicable when Rillet is both billing and ledger -------------
    def subledger(self, entity):
        raise NotImplementedError("Rillet is both billing and ledger: there is no separate subledger to tie out")

    def sync_log(self):
        return []

    def retry_sync(self, ref, note=""):
        raise NotImplementedError("No billing-to-ledger sync when Rillet is both")

    # ---- MRR / ARR -------------------------------------------------------------------------
    def _mrr_by_customer(self, period):
        out = {}
        for c in self.client.paginate("/reports/arr-waterfall", "customers", month=period, status="ACTIVE", breakdown="MRR"):
            t = c.get("total") or c.get("totals") or {}
            if isinstance(t, list):
                t = next((x for x in t if x.get("year_month") == period), t[-1] if t else {})
            out[c["name"]] = amount_of(t.get("amount"))
        return out

    def mrr(self, period):
        return round(sum(self._mrr_by_customer(period).values()), 2)

    def revenue_drivers(self, period):
        cur, prior = self._mrr_by_customer(period), self._mrr_by_customer(prev_period(period))
        out = []
        for name in sorted(set(cur) | set(prior)):
            ch = round(cur.get(name, 0) - prior.get(name, 0), 2)
            if not ch:
                continue
            kind = "new" if name not in prior or not prior[name] else "churn" if not cur.get(name) else \
                   "expansion" if ch > 0 else "contraction"
            out.append({"account": self.cfg.get("subscription_revenue_account", "4000"), "customer": name,
                        "type": kind, "change": ch})
        return out
