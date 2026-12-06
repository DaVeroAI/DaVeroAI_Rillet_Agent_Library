"""An in-memory stand-in for the Rillet API (v4), shaped after the public OpenAPI reference.

It records every request so tests can assert on the exact paths, headers and bodies the
adapters send. Data is a tiny fictional company with two subsidiaries.
"""
import json
from urllib.parse import parse_qs, urlparse

US, UK, ELIM = "11111111-0000-0000-0000-000000000001", "11111111-0000-0000-0000-000000000002", "11111111-0000-0000-0000-000000000009"
ACC = {code: f"aaaaaaaa-0000-0000-0000-00000000{code}" for code in ("1000", "1100", "1300", "2300", "2400", "4000", "6100", "6400")}
M = lambda a, c="USD": {"amount": f"{a:.2f}", "currency": c}


def default_data():
    return {
        "subsidiaries": [
            {"id": US, "currency": "USD", "timezone": "America/New_York", "trade_name": "Acme US", "type": "LEGAL_ENTITY"},
            {"id": UK, "currency": "GBP", "timezone": "Europe/London", "trade_name": "Acme UK", "type": "LEGAL_ENTITY"},
            {"id": ELIM, "currency": "USD", "timezone": "America/New_York", "trade_name": "Eliminations", "type": "ELIMINATION"},
        ],
        "accounts": [
            {"id": ACC["1000"], "code": "1000", "name": "Cash", "type": "ASSET"},
            {"id": ACC["1100"], "code": "1100", "name": "Accounts receivable", "type": "ASSET"},
            {"id": ACC["1300"], "code": "1300", "name": "Due from UK", "type": "ASSET"},
            {"id": ACC["2300"], "code": "2300", "name": "Due to US", "type": "LIABILITY"},
            {"id": ACC["2400"], "code": "2400", "name": "Deferred revenue", "type": "LIABILITY"},
            {"id": ACC["4000"], "code": "4000", "name": "Subscription revenue", "type": "INCOME"},
            {"id": ACC["6100"], "code": "6100", "name": "Software", "type": "EXPENSE"},
            {"id": ACC["6400"], "code": "6400", "name": "Bank fees", "type": "EXPENSE"},
        ],
        "tb": {  # (subsidiary, from_date) -> accounts
            (US, "2026-11-01"): [
                {"code": "1000", "ending_balance": M(3000000), "debit_total": M(500000), "credit_total": M(300000)},
                {"code": "2400", "ending_balance": M(-120000), "debit_total": M(10000), "credit_total": M(20000)},
                {"code": "4000", "ending_balance": M(-1000000), "debit_total": M(0), "credit_total": M(228000)},
                {"code": "6100", "ending_balance": M(200000), "debit_total": M(26500), "credit_total": M(0)},
            ],
            (US, "2026-10-01"): [
                {"code": "1000", "ending_balance": M(2800000), "debit_total": M(1), "credit_total": M(1)},
                {"code": "4000", "ending_balance": M(-772000), "debit_total": M(0), "credit_total": M(210000)},
                {"code": "6100", "ending_balance": M(173500), "debit_total": M(18000), "credit_total": M(0)},
            ],
            (UK, "2026-11-01"): [{"code": "4000", "ending_balance": M(-1600), "debit_total": M(0), "credit_total": M(1600)},
                                 {"code": "1000", "ending_balance": M(150000), "debit_total": M(0), "credit_total": M(0)}],
            (UK, "2026-10-01"): [{"code": "4000", "ending_balance": M(-1600), "debit_total": M(0), "credit_total": M(1600)}],
        },
        "customers": [
            {"id": "c-1", "name": "Contoso Ltd", "emails": [{"id": "e1", "email": "ap@contoso.example", "type": "MAIN_SENDER"}],
             "metadata": {"metadata.davero_tags": "", "metadata.po_required": "true"}},
            {"id": "c-2", "name": "Stark Industries", "emails": [], "metadata": {"metadata.davero_tags": "strategic"}},
        ],
        "invoices": [
            {"id": "inv-1", "invoice_number": "INV-1001", "customer_id": "c-1", "subsidiary_id": US, "status": "UNPAID",
             "invoice_date": "2026-10-01", "due_date": "2026-10-31", "subtotal": M(4500), "total": M(4500), "amount_due": M(4500),
             "taxed_amount": M(0), "purchase_order_number": "PO-7781", "metadata": {},
             "items": [{"id": "it1", "product_id": "p-ent", "quantity": "1", "gross_rate": M(4500)}]},
            {"id": "inv-2", "invoice_number": "INV-1002", "customer_id": "c-1", "subsidiary_id": US, "status": "PARTIALLY_PAID",
             "invoice_date": "2026-11-01", "due_date": "2026-12-01", "subtotal": M(2000), "total": M(2000), "amount_due": M(500),
             "taxed_amount": M(0), "metadata": {"metadata.davero_hold": "price differs"},
             "items": [{"id": "it2", "product_id": "p-pro", "quantity": "1", "gross_rate": M(2000)}]},
        ],
        "contracts": [
            {"id": "k-1", "customer_id": "c-1", "subsidiary_id": US, "status": "ACTIVE", "start_date": "2026-01-01",
             "external_references": [{"type": "davero", "id": "D-0900"}],
             "items": [{"id": "ki-1", "product_id": "p-ent", "quantity": "1", "status": "ACTIVE",
                        "price": {"type": "FIXED_RECURRING", "interval_months": 1, "amount": M(4500)}},
                       {"id": "ki-2", "product_id": "p-api", "quantity": "1", "status": "ACTIVE",
                        "price": {"type": "USAGE", "interval_months": 1, "billing_scheme": "PER_UNIT", "amount": M(2), "units": 1000}}]},
        ],
        "usage": {"ki-2": [{"date": "2026-08-31", "quantity": 100000}, {"date": "2026-09-30", "quantity": 120000},
                           {"date": "2026-10-31", "quantity": 110000}]},
        "bank_transactions": [
            {"id": "bt-1", "date": "2026-12-04", "net_amount": M(4500), "fee": M(0), "merchant": "Contoso Ltd", "name": "INV-1001",
             "subsidiary_id": US, "pending": False, "excluded": False, "reconciled_transactions": []},
            {"id": "bt-2", "date": "2026-12-04", "net_amount": M(-300), "fee": M(0), "merchant": "AWS", "name": "card",
             "subsidiary_id": US, "pending": False, "excluded": False, "reconciled_transactions": []},
            {"id": "bt-3", "date": "2026-12-03", "net_amount": M(999), "fee": M(0), "merchant": "Old", "name": "x",
             "subsidiary_id": US, "pending": False, "excluded": False, "reconciled_transactions": [{"type": "INVOICE"}]},
        ],
        "bills": [
            {"id": "b-1", "vendor_id": "v-1", "expense_number": "MS-5521", "bill_date": "2026-11-20", "due_date": "2026-12-20",
             "subsidiary_id": US, "status": "UNPAID", "metadata": {},
             "external_references": [{"type": "purchase_order", "id": "PO-9001"}],
             "items": [{"id": "bi-1", "account_code": "6100", "amount": M(15600), "description": "Steel"}]},
            {"id": "b-0", "vendor_id": "v-1", "expense_number": "MS-5400", "bill_date": "2026-10-20", "due_date": "2026-11-20",
             "subsidiary_id": US, "status": "PAID", "metadata": {}, "external_references": [],
             "items": [{"id": "bi-0", "account_code": "6100", "amount": M(9000)}]},
        ],
        "vendors": [{"id": "v-1", "name": "Midwest Steel", "tax_id": "11-1111111", "email": "ar@midwest.example"}],
        "budgets": [{"id": "bud-1", "name": "FY26", "subsidiary_id": US, "default_years": [2026], "archived_at": None}],
        "budget_entries": [{"account_id": ACC["4000"], "month": "2026-11", "amount": M(225000), "fields": []},
                           {"account_id": ACC["6100"], "month": "2026-11", "amount": M(20000), "fields": []}],
        "checklist": {"2026-11": [
            {"id": "t-1", "name": "Bank reconciliations", "status": "COMPLETE", "reviewers": [], "link_urls": [], "attachment_ids": [],
             "due_date": "2026-12-02", "preparer_id": "u-priya"},
            {"id": "t-2", "name": "AR tie-out", "status": "NOT_STARTED", "reviewers": [], "link_urls": [], "attachment_ids": [],
             "due_date": "2026-12-03", "preparer_id": "u-sam"}]},
        "periods": [{"id": "bp-11", "start": "2026-11-01", "end": "2026-11-30", "status": "OPEN"}],
        "prepaids": [{"id": "pp-1", "name": "Insurance", "subsidiary_id": US, "status": "active",
                      "amortization_account_code": "6600", "capitalization_account_code": "1200",
                      "sources": [{"source_type": "bill", "source_id": "b-9"}],
                      "schedule_entries": {"data": [
                          {"id": "s1", "period_start": "2026-10-01", "period_end": "2026-10-31", "amount": M(2500), "fields": []},
                          {"id": "s2", "period_start": "2026-11-01", "period_end": "2026-11-30", "amount": M(2500), "fields": []}],
                          "has_more": False}}],
        "commissions": [],
        "waterfall": {"2026-11": [{"id": "c-1", "name": "Contoso Ltd", "total": {"year_month": "2026-11", "amount": M(7500)}},
                                  {"id": "c-9", "name": "Soylent", "total": {"year_month": "2026-11", "amount": M(10000)}}],
                      "2026-10": [{"id": "c-1", "name": "Contoso Ltd", "total": {"year_month": "2026-10", "amount": M(4500)}},
                                  {"id": "c-8", "name": "Vandelay", "total": {"year_month": "2026-10", "amount": M(1000)}}]},
    }


class FakeRillet:
    def __init__(self, data=None, page_size=None, fail_first=0):
        self.d = data or default_data()
        self.requests = []
        self.page_size = page_size
        self.fail_first = fail_first   # return 429 for the first N requests

    # ---- transport ------------------------------------------------------------------
    def __call__(self, method, url, headers, body, timeout):
        u = urlparse(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        payload = json.loads(body) if body else None
        self.requests.append({"method": method, "path": u.path, "query": q, "headers": dict(headers), "body": payload})
        if self.fail_first > 0:
            self.fail_first -= 1
            return 429, {"Retry-After": "0"}, b""
        status, out = self.route(method, u.path, q, payload)
        return status, {}, (json.dumps(out).encode() if out is not None else b"")

    def _page(self, key, items, q):
        size = int(q.get("limit", 25))
        if self.page_size:
            size = min(size, self.page_size)
        start = int(q.get("cursor", 0))
        chunk = items[start:start + size]
        nxt = str(start + size) if start + size < len(items) else None
        return 200, {key: chunk, "pagination": {"next_cursor": nxt} if nxt else {}}

    def route(self, method, path, q, body):
        d = self.d
        if (method, path) == ("GET", "/subsidiaries"):
            return 200, {"subsidiaries": d["subsidiaries"]}
        if (method, path) == ("GET", "/accounts"):
            return 200, {"accounts": d["accounts"]}
        if (method, path) == ("POST", "/journal-entries"):
            return 200, {"id": f"je-{len(self.requests)}", **body}
        if (method, path) == ("GET", "/reports/trial-balance"):
            rows = d["tb"].get((q.get("subsidiary_id"), q["from_date"]), [])
            ids = {a["code"]: a for a in d["accounts"]}
            return 200, {"period": {"from_date": q["from_date"], "to_date": q["to_date"]}, "currency": "USD",
                         "accounts": [{"id": ids[r["code"]]["id"], "name": ids[r["code"]]["name"], "beginning_balance": M(0), **r} for r in rows]}
        if (method, path) == ("GET", "/budgets"):
            return self._page("budgets", d["budgets"], q)
        if (method, path) == ("GET", "/budgets/bud-1/entries"):
            return self._page("entries", [e for e in d["budget_entries"] if e["month"] == q.get("month_from")], q)
        if (method, path) == ("GET", "/prepaid-expenses"):
            return self._page("prepaid_expenses", d["prepaids"], q)
        if (method, path) == ("GET", "/capitalized-commissions"):
            return self._page("capitalized_commissions", d["commissions"], q)
        if method == "GET" and path.startswith("/close-checklists/"):
            period = path.split("/")[2]
            if period not in d["checklist"]:
                return 404, {"type": "about:blank", "title": "Not Found", "status": 404}
            return 200, {"period": period, "tasks": d["checklist"][period]}
        if (method, path) == ("GET", "/books/periods"):
            return 200, {"periods": d["periods"]}
        if (method, path) == ("GET", "/customers"):
            items = d["customers"]
            if q.get("search"):
                items = [c for c in items if c["name"].lower().startswith(q["search"].lower())]
            return self._page("customers", items, q)
        if (method, path) == ("POST", "/customers"):
            c = {"id": f"c-new-{len(d['customers'])}", "emails": [], "metadata": {}, **body}
            d["customers"].append(c)
            return 200, c
        if (method, path) == ("GET", "/contracts"):
            items = [k for k in d["contracts"] if not q.get("customer_id") or k["customer_id"] == q["customer_id"]]
            return self._page("contracts", items, q)
        if (method, path) == ("POST", "/draft-contracts"):
            return 200, {"id": "dk-1", "approval": None, **body}
        if path.startswith("/contract-items/") and path.endswith("/usage"):
            item = path.split("/")[2]
            if method == "GET":
                return 200, {"usage": d["usage"].get(item, [])}
            d["usage"].setdefault(item, []).extend(body["usage"])
            return 200, body
        if (method, path) == ("GET", "/invoices"):
            items = [i for i in d["invoices"] if not q.get("status") or i["status"] == q["status"]]
            return self._page("invoices", items, q)
        if method == "GET" and path.startswith("/invoices/") and path.count("/") == 2:
            return 200, next(i for i in d["invoices"] if i["id"] == path.split("/")[2])
        if method == "PATCH" and path.startswith("/invoices/") and path.endswith("/metadata"):
            inv = next(i for i in d["invoices"] if i["id"] == path.split("/")[2])
            for k, v in body["metadata"].items():
                if v in (None, ""):
                    inv["metadata"].pop(k, None)
                else:
                    inv["metadata"][k] = v
            return 200, {"metadata": inv["metadata"]}
        if method == "POST" and path.startswith("/invoices/") and path.endswith("/payments"):
            return 200, {"id": "pay-1", "status": "SUCCESSFUL", "invoice_id": path.split("/")[2], **body}
        if (method, path) == ("POST", "/bank-transactions/reconcile/transactions"):
            for t in d["bank_transactions"]:
                if t["id"] in body["transaction_ids"]:
                    t["reconciled_transactions"] = [{"type": "INVOICE"}]
            return 204, None
        if (method, path) == ("GET", "/bank-transactions"):
            return self._page("bank_transactions", d["bank_transactions"], q)
        if (method, path) == ("GET", "/reports/arr-waterfall"):
            return self._page("customers", d["waterfall"].get(q["month"], []), q)
        if (method, path) == ("GET", "/bills"):
            items = [b for b in d["bills"] if not q.get("status") or b["status"] == q["status"]]
            return self._page("bills", items, q)
        if method == "GET" and path.startswith("/bills/") and path.count("/") == 2:
            return 200, next(b for b in d["bills"] if b["id"] == path.split("/")[2])
        if method == "PUT" and path.startswith("/bills/"):
            b = next(b for b in d["bills"] if b["id"] == path.split("/")[2])
            b.update(body)
            return 200, b
        if method == "PATCH" and path.startswith("/bills/") and path.endswith("/metadata"):
            b = next(b for b in d["bills"] if b["id"] == path.split("/")[2])
            b["metadata"].update({k: v for k, v in body["metadata"].items() if v is not None})
            return 200, {"metadata": b["metadata"]}
        if (method, path) == ("GET", "/vendors"):
            return self._page("vendors", d["vendors"], q)
        if (method, path) == ("POST", "/vendors"):
            v = {"id": f"v-new-{len(d['vendors'])}", **body}
            d["vendors"].append(v)
            return 200, v
        return 404, {"type": "about:blank", "title": f"No fake route for {method} {path}", "status": 404}

    def calls(self, method=None, path=None):
        return [r for r in self.requests if (method is None or r["method"] == method) and (path is None or r["path"] == path)]
