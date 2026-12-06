"""Live, read-only smoke tests against the Rillet sandbox (https://sandbox.api.rillet.com).

Skipped unless RILLET_API_KEY is set. They only call GET endpoints, so they are safe to run
against a client's sandbox. Use them to confirm the field names and sign conventions the
adapters assume (see docs/RILLET.md, "Confirm in the sandbox").

    RILLET_API_KEY=... python -m pytest tests/test_rillet_sandbox.py -v
"""
import os
from datetime import date

import pytest

from davero.adapters.rillet import RilletClient, RilletLedger, RilletLookups

pytestmark = pytest.mark.skipif(not os.getenv("RILLET_API_KEY"), reason="RILLET_API_KEY not set")


@pytest.fixture(scope="module")
def client():
    return RilletClient(environment=os.getenv("RILLET_ENVIRONMENT", "sandbox"))


def test_reference_data(client):
    subs = client.get("/subsidiaries")["subsidiaries"]
    accts = client.get("/accounts")["accounts"]
    assert subs and {"id", "currency", "trade_name", "type"} <= set(subs[0])
    assert accts and {"id", "code", "name", "type"} <= set(accts[0])


def test_list_endpoints_paginate(client):
    for path, key in (("/invoices", "invoices"), ("/bills", "bills"), ("/customers", "customers"),
                      ("/journal-entries", "journal_entries"), ("/bank-transactions", "bank_transactions")):
        page = client.get(path, limit=1)
        assert key in page, f"{path} did not return '{key}'"


def test_trial_balance_and_sign_convention(client):
    lk = RilletLookups(client, {})
    sub = next(s for s in lk.subsidiaries if s["type"] == "LEGAL_ENTITY")
    today = date.today()
    period = f"{today.year}-{today.month:02d}"
    raw = RilletLedger(client, {"_period": period}, lk)._tb(sub["trade_name"], period)
    assert "accounts" in raw
    liab = [a for a in raw["accounts"] if lk.accounts.get(a["code"], {}).get("type") == "LIABILITY"]
    if liab:
        print("Liability ending balance sample:", liab[0]["code"], liab[0]["ending_balance"],
              "-> set rillet.credit_balances_negative accordingly")
