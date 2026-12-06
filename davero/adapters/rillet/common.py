"""Shared lookups for the Rillet adapters: subsidiaries, accounts, products, period dates."""
from __future__ import annotations

import calendar

from .client import RilletAPIError, RilletClient


def period_bounds(period: str) -> tuple[str, str]:
    y, m = map(int, period.split("-"))
    return f"{period}-01", f"{period}-{calendar.monthrange(y, m)[1]:02d}"


def prev_period(period: str) -> str:
    y, m = map(int, period.split("-"))
    y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return f"{y}-{m:02d}"


class RilletLookups:
    """Caches reference data and maps DaveroAI entity codes (US01...) to Rillet subsidiary ids.

    config["rillet"]["subsidiaries"] maps entity codes to subsidiary UUIDs. Without it, entity
    codes are the subsidiaries' trade names.
    """

    def __init__(self, client: RilletClient, cfg: dict):
        self.client = client
        self.cfg = cfg
        self._subs = None
        self._accounts = None
        self._vendors = None

    # ---- subsidiaries ------------------------------------------------------
    @property
    def subsidiaries(self) -> list[dict]:
        if self._subs is None:
            self._subs = (self.client.get("/subsidiaries") or {}).get("subsidiaries", [])
        return self._subs

    def entity_map(self) -> dict:
        mapping = self.cfg.get("subsidiaries")
        if mapping:
            return dict(mapping)
        return {s["trade_name"]: s["id"] for s in self.subsidiaries if s.get("type") == "LEGAL_ENTITY"}

    def subsidiary_id(self, entity: str) -> str:
        m = self.entity_map()
        if entity in m:
            return m[entity]
        if entity == "CONSOL":
            elim = self.cfg.get("elimination_subsidiary_id") or next(
                (s["id"] for s in self.subsidiaries if s.get("type") == "ELIMINATION"), None)
            if elim:
                return elim
        raise KeyError(f"No Rillet subsidiary mapped for entity '{entity}'. Add it to config rillet.subsidiaries")

    def entity_of(self, subsidiary_id: str | None) -> str | None:
        for code, sid in self.entity_map().items():
            if sid == subsidiary_id:
                return code
        return None

    def currency(self, entity: str) -> str:
        sid = self.subsidiary_id(entity)
        return next((s["currency"] for s in self.subsidiaries if s["id"] == sid), self.cfg.get("currency", "USD"))

    # ---- chart of accounts -----------------------------------------------------
    @property
    def accounts(self) -> dict:
        if self._accounts is None:
            self._accounts = {a["code"]: a for a in (self.client.get("/accounts") or {}).get("accounts", [])}
        return self._accounts

    def account_by_id(self, account_id: str) -> dict | None:
        return next((a for a in self.accounts.values() if a["id"] == account_id), None)

    # ---- products (SKU <-> Rillet product id) -------------------------------------
    def product_id(self, sku: str) -> str:
        pid = self.cfg.get("products", {}).get(sku)
        if not pid:
            raise KeyError(f"No Rillet product mapped for SKU '{sku}'. Add it to config rillet.products")
        return pid

    def sku_of(self, product_id: str) -> str:
        for sku, pid in self.cfg.get("products", {}).items():
            if pid == product_id:
                return sku
        return product_id

    # ---- vendors ------------------------------------------------------------------
    @property
    def vendors(self) -> list[dict]:
        if self._vendors is None:
            self._vendors = list(self.client.paginate("/vendors", "vendors"))
        return self._vendors


def not_found_is_empty(fn):
    """Treat a 404 (e.g. no close checklist for the month) as an empty result."""
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except RilletAPIError as e:
            if e.status == 404:
                return []
            raise
    return wrapper
