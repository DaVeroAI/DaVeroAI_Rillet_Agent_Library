"""Rillet as the general ledger (LedgerAdapter).

Endpoints used (API version 4):
  GET  /subsidiaries, GET /accounts
  POST /journal-entries                     manual entries (balanced, entry-level subsidiary, optional reversal_date)
  GET  /reports/trial-balance               from_date, to_date, subsidiary_id
  GET  /budgets, GET /budgets/{id}/entries
  GET  /prepaid-expenses, GET /capitalized-commissions   (Rillet posts these schedules itself)
  GET  /close-checklists/{YYYY-MM}/tasks, GET /books/periods
  GET  /bills, GET /vendors                 (expense drivers for flux)
"""
from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlparse

from ..base import LedgerAdapter
from .client import amount_of, deterministic_idempotency_key, money
from .common import RilletLookups, not_found_is_empty, period_bounds, prev_period

CREDIT_NORMAL = {"LIABILITY", "EQUITY", "INCOME"}


class RilletLedger(LedgerAdapter):
    def __init__(self, client, cfg: dict, lookups: RilletLookups | None = None):
        self.client = client
        self.cfg = cfg
        self.lk = lookups or RilletLookups(client, cfg)
        self.posted: list[dict] = []

    # ---- reference -------------------------------------------------------------
    def entities(self):
        return list(self.lk.entity_map())

    def account_name(self, account):
        a = self.lk.accounts.get(account)
        return a["name"] if a else account

    # ---- writes ------------------------------------------------------------------
    def post_journal_entry(self, entity, date, lines, memo, support=None, source="", reversal_date=None):
        dr = round(sum(x.get("debit", 0) for x in lines), 2)
        cr = round(sum(x.get("credit", 0) for x in lines), 2)
        if dr != cr:
            raise ValueError(f"Unbalanced entry: debits {dr} credits {cr}")
        currency = self.lk.currency(entity)
        dept = self.cfg.get("department_field")   # {"field_id": uuid, "values": {"OPS": uuid}}
        items = []
        for x in lines:
            side, amt = ("DEBIT", x["debit"]) if x.get("debit") else ("CREDIT", x["credit"])
            item = {"account_code": x["account"], "amount": money(amt, currency), "side": side,
                    "description": (memo + (f" [{x['department']}]" if x.get("department") else ""))[:255]}
            if dept and x.get("department") in dept.get("values", {}):
                item["fields"] = [{"field_id": dept["field_id"], "field_value_id": dept["values"][x["department"]]}]
            items.append(item)
        body = {"date": date, "name": memo[:255], "currency": currency,
                "subsidiary_id": self.lk.subsidiary_id(entity), "items": items}
        if reversal_date:
            body["reversal_date"] = reversal_date
        key = deterministic_idempotency_key("journal-entry", body, source)
        created = self.client.post("/journal-entries", body, idempotency_key=key)
        self.posted.append({"id": (created or {}).get("id"), "source": source, "support": support})
        return created

    # ---- reads -------------------------------------------------------------------
    def _tb(self, entity, period):
        start, end = period_bounds(period)
        return self.client.get("/reports/trial-balance", from_date=start, to_date=end,
                               subsidiary_id=self.lk.subsidiary_id(entity)) or {}

    def _natural(self, acct_type: str, value: float) -> float:
        # Rillet's sign convention for ending balances is confirmed in the sandbox: set
        # rillet.credit_balances_negative=false if credit-normal balances come back positive.
        if acct_type in CREDIT_NORMAL and self.cfg.get("credit_balances_negative", True):
            return -value
        return value

    def trial_balance(self, entity, period):
        """Income statement accounts: activity for the period. Balance sheet accounts: ending balance.
        All in natural sign (revenue and expenses positive)."""
        out = {}
        for a in self._tb(entity, period).get("accounts", []):
            acct_type = self.lk.accounts.get(a["code"], {}).get("type", "ASSET")
            if acct_type in ("INCOME", "EXPENSE"):
                activity = amount_of(a.get("debit_total")) - amount_of(a.get("credit_total"))
                out[a["code"]] = round(-activity if acct_type == "INCOME" else activity, 2)
            else:
                out[a["code"]] = round(self._natural(acct_type, amount_of(a.get("ending_balance"))), 2)
        return out

    def balances(self, entity, period):
        return {k: v for k, v in self.trial_balance(entity, period).items()
                if self.lk.accounts.get(k, {}).get("type") not in ("INCOME", "EXPENSE")}

    def budget(self, entity, period):
        sid = self.lk.subsidiary_id(entity)
        budget_id = self.cfg.get("budget_ids", {}).get(entity)
        if not budget_id:
            live = [b for b in self.client.paginate("/budgets", "budgets", subsidiary_id=sid) if not b.get("archived_at")]
            if not live:
                return {}
            budget_id = live[0]["id"]
        out: dict = defaultdict(float)
        for e in self.client.paginate(f"/budgets/{budget_id}/entries", "entries", month_from=period, month_to=period):
            acct = self.lk.account_by_id(e["account_id"])
            if acct:
                out[acct["code"]] += amount_of(e["amount"])
        return dict(out)

    def intercompany_transactions(self, period):
        # Rillet has no intercompany transaction list endpoint; agent 11 reports any pair
        # difference as unexplained and the accountant investigates.
        return []

    def _schedule_entries(self, sched):
        se = sched.get("schedule_entries") or {}
        data = list(se.get("data", []))
        if se.get("has_more") and se.get("url"):
            path = urlparse(se["url"]).path
            data = list(self.client.paginate(path, "data"))
        return data

    def recurring_schedules(self):
        """Rillet's own amortization schedules (prepaids, capitalized commissions) for review.
        Rillet posts these on activation, so they are marked auto_posted: agent 12 checks them
        and never posts them again. Entries Rillet does not automate (e.g. payroll accrual)
        come from config rillet.manual_schedules."""
        period = self.cfg["_period"]
        prior = prev_period(period)
        out = []
        for path, key, kind in (("/prepaid-expenses", "prepaid_expenses", "Prepaid"),
                                ("/capitalized-commissions", "capitalized_commissions", "Commission")):
            for s in self.client.paginate(path, key, statuses=["active"]):
                entries = {e["period_start"][:7]: amount_of(e["amount"]) for e in self._schedule_entries(s)}
                if period not in entries:
                    continue
                out.append({"id": s["id"], "name": f"{kind}: {s['name']}",
                            "entity": self.lk.entity_of(s.get("subsidiary_id")) or self.entities()[0],
                            "amount": entries[period], "prior_amount": entries.get(prior),
                            "debit": s.get("amortization_account_code"), "credit": s.get("capitalization_account_code"),
                            "support_ref": ",".join(f"{x.get('source_type')}:{x.get('source_id')}" for x in s.get("sources", [])) or None,
                            "new": prior not in entries, "auto_posted": True})
        out += [dict(m, auto_posted=False) for m in self.cfg.get("manual_schedules", [])]
        return out

    @not_found_is_empty
    def close_checklist(self):
        period = self.cfg["_period"]
        _, end = period_bounds(period)
        res = self.client.get(f"/close-checklists/{period}/tasks") or {}
        from datetime import date
        tasks = []
        for t in res.get("tasks", []):
            due_day = (date.fromisoformat(t["due_date"]) - date.fromisoformat(end)).days if t.get("due_date") else 99
            tasks.append({"id": t["id"], "task": t["name"], "owner": t.get("preparer_id") or "unassigned",
                          "due_day": due_day, "status": "done" if t["status"] == "COMPLETE" else "open",
                          "rillet_status": t["status"], "depends_on": []})
        return tasks

    def system_status(self):
        period = self.cfg["_period"]
        start, _ = period_bounds(period)
        periods = (self.client.get("/books/periods") or {}).get("periods", [])
        p = next((x for x in periods if x["start"] <= start <= x["end"]), None)
        return {"books_period_closed": bool(p and p["status"] == "CLOSED")}

    def prior_accruals(self, period):
        # Accruals are posted with reversal_date, so Rillet reverses them itself.
        return []

    def expense_drivers(self, period):
        """Change in bill spend by vendor and account between the prior period and this one."""
        prior = prev_period(period)
        names = {v["id"]: v["name"] for v in self.lk.vendors}
        spend: dict = defaultdict(lambda: {prior: 0.0, period: 0.0})
        for b in self.client.paginate("/bills", "bills"):
            month = (b.get("bill_date") or "")[:7]
            if month not in (prior, period):
                continue
            for it in b.get("items", []):
                spend[(it["account_code"], b.get("vendor_id"))][month] += amount_of(it["amount"])
        return [{"account": acct, "vendor": names.get(vid, vid or "unknown"),
                 "change": round(v[period] - v[prior], 2), "note": "Bill spend change"}
                for (acct, vid), v in spend.items() if round(v[period] - v[prior], 2)]
