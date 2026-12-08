"""Rillet adapter tests against the in-memory FakeRillet (no network, no API key needed)."""
import base64
import copy
from datetime import datetime, timezone

import pytest

from davero.adapters.rillet import (RilletAPIError, RilletBank, RilletBilling, RilletClient, RilletLedger,
                                    RilletLookups, RilletPayables)
from davero.adapters.rillet import webhooks
from davero.agents import AGENTS
from davero.core.context import ROOT, Context, SandboxState, load_config
from davero.core.llm import LLM
from tests.fake_rillet import ACC, UK, US, FakeRillet

CFG = {
    "enabled": True, "environment": "sandbox", "api_version": "4",
    "subsidiaries": {"US01": US, "UK01": UK},
    "products": {"PLAT-ENT": "p-ent", "PLAT-PRO": "p-pro", "API-CALLS": "p-api", "IMPL": "p-impl"},
    "sku_units": {"PLAT-ENT": "month", "PLAT-PRO": "month", "API-CALLS": "usage", "IMPL": "one-time"},
    "cash_account_code": "1000", "bank_fees_account_id": ACC["6400"],
    "metadata": {"invoice_hold": "metadata.davero_hold", "invoice_promise": "metadata.davero_promise",
                 "customer_tags": "metadata.davero_tags", "customer_po_required": "metadata.po_required",
                 "bill_match_status": "metadata.davero_match_status", "bill_match_note": "metadata.davero_match_note"},
    "external_reference_type": "davero", "po_reference_type": "purchase_order",
    "_period": "2026-11", "_as_of": "2026-12-05",
}


@pytest.fixture
def fake():
    return FakeRillet()


@pytest.fixture
def client(fake):
    return RilletClient(api_key="test-key", environment="sandbox", transport=fake, sleep=lambda s: None)


@pytest.fixture
def lk(client):
    return RilletLookups(client, dict(CFG))


# ---- client conventions ---------------------------------------------------------------

def test_headers_base_url_and_version(client, fake):
    client.get("/subsidiaries")
    r = fake.requests[0]
    assert r["headers"]["Authorization"] == "Bearer test-key"
    assert r["headers"]["X-Rillet-API-Version"] == "4"
    assert client.base_url == "https://sandbox.api.rillet.com"


def test_pagination_follows_next_cursor(fake):
    fake.page_size = 1
    c = RilletClient(api_key="k", transport=fake, sleep=lambda s: None)
    names = [v["name"] for v in c.paginate("/customers", "customers")]
    assert names == ["Contoso Ltd", "Stark Industries"] and len(fake.calls("GET", "/customers")) == 2


def test_429_retry_reuses_idempotency_key():
    fake = FakeRillet(fail_first=2)
    c = RilletClient(api_key="k", transport=fake, sleep=lambda s: None)
    c.post("/journal-entries", {"date": "2026-11-30", "name": "x", "currency": "USD", "items": []}, idempotency_key="abc")
    posts = fake.calls("POST", "/journal-entries")
    assert len(posts) == 3 and {p["headers"]["Idempotency-Key"] for p in posts} == {"abc"}


def test_problem_details_raised(client):
    with pytest.raises(RilletAPIError) as e:
        client.get("/nope")
    assert e.value.status == 404 and "No fake route" in str(e.value)


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("RILLET_API_KEY", raising=False)
    with pytest.raises(ValueError):
        RilletClient()


# ---- ledger ------------------------------------------------------------------------------

def test_post_journal_entry_shape(client, fake, lk):
    led = RilletLedger(client, dict(CFG), lk)
    lines = [{"account": "6100", "department": "ENG", "debit": 4000.0, "credit": 0},
             {"account": "2100", "debit": 0, "credit": 4000.0}]
    led.post_journal_entry("US01", "2026-11-30", lines, "Spend accruals 2026-11", source="agent-10", reversal_date="2026-12-01")
    body = fake.calls("POST", "/journal-entries")[0]["body"]
    assert body["subsidiary_id"] == US and body["currency"] == "USD" and body["reversal_date"] == "2026-12-01"
    assert body["items"][0] == {"account_code": "6100", "amount": {"amount": "4000.00", "currency": "USD"}, "side": "DEBIT",
                                "description": "Spend accruals 2026-11 [ENG]"}
    assert body["items"][1]["side"] == "CREDIT"
    # same business write -> same idempotency key (no double post on re-approval)
    led.post_journal_entry("US01", "2026-11-30", lines, "Spend accruals 2026-11", source="agent-10", reversal_date="2026-12-01")
    keys = {r["headers"]["Idempotency-Key"] for r in fake.calls("POST", "/journal-entries")}
    assert len(keys) == 1


def test_unbalanced_entry_never_sent(client, fake, lk):
    led = RilletLedger(client, dict(CFG), lk)
    with pytest.raises(ValueError):
        led.post_journal_entry("US01", "2026-11-30", [{"account": "6100", "debit": 10, "credit": 0}], "bad")
    assert not fake.calls("POST", "/journal-entries")


def test_trial_balance_natural_signs(client, lk):
    tb = RilletLedger(client, dict(CFG), lk).trial_balance("US01", "2026-11")
    assert tb["4000"] == 228000.0      # income: credits - debits for the period
    assert tb["6100"] == 26500.0       # expense: debits - credits
    assert tb["1000"] == 3000000.0     # asset: ending balance
    assert tb["2400"] == 120000.0      # liability: ending balance shown positive


def test_budget_maps_account_ids_to_codes(client, lk):
    assert RilletLedger(client, dict(CFG), lk).budget("US01", "2026-11") == {"4000": 225000.0, "6100": 20000.0}


def test_close_checklist_and_missing_month(client, lk):
    led = RilletLedger(client, dict(CFG), lk)
    tasks = led.close_checklist()
    assert [(t["task"], t["status"], t["due_day"]) for t in tasks] == [("Bank reconciliations", "done", 2), ("AR tie-out", "open", 3)]
    assert led.system_status() == {"books_period_closed": False}
    assert RilletLedger(client, dict(CFG, _period="2025-01"), lk).close_checklist() == []


def test_recurring_schedules_are_review_only(client, lk):
    s = RilletLedger(client, dict(CFG), lk).recurring_schedules()
    assert s[0]["amount"] == 2500.0 and s[0]["prior_amount"] == 2500.0 and s[0]["auto_posted"] is True


def test_expense_drivers_from_bills(client, lk):
    d = RilletLedger(client, dict(CFG), lk).expense_drivers("2026-11")
    assert d == [{"account": "6100", "vendor": "Midwest Steel", "change": 6600.0, "note": "Bill spend change"}]


# ---- billing / AR ---------------------------------------------------------------------------

def test_invoice_mapping_and_hold_flag(client, lk):
    b = RilletBilling(client, dict(CFG), lk)
    open_ = {i["id"]: i for i in b.invoices("open")}
    assert open_["inv-1"]["status"] == "open" and open_["inv-1"]["number"] == "INV-1001"
    assert open_["inv-2"]["status"] == "held" and open_["inv-2"]["amount_paid"] == 1500.0
    assert [i["id"] for i in b.invoices("held")] == ["inv-2"]


def test_hold_and_release_write_metadata(client, fake, lk):
    b = RilletBilling(client, dict(CFG), lk)
    b.hold_invoice("inv-1", "price differs\nfrom contract")
    b.release_invoice("inv-2")
    patches = [r["body"] for r in fake.calls("PATCH")]
    assert patches == [{"metadata": {"metadata.davero_hold": "price differs from contract"}},
                       {"metadata": {"metadata.davero_hold": None}}]


def test_apply_receipt_variants(client, fake, lk):
    b = RilletBilling(client, dict(CFG), lk)
    b.apply_receipt("bt-1", [{"invoice_id": "inv-1", "amount": 4500.0}])
    b.apply_receipt("bt-9", [{"invoice_id": "inv-1", "amount": 4475.0}], fee_writeoff=25.0)
    b.apply_receipt("bt-8", [{"invoice_id": "inv-1", "amount": 2000.0}, {"invoice_id": "inv-2", "amount": 500.0}])
    exact, fee, split = [r["body"] for r in fake.calls("POST", "/bank-transactions/reconcile/transactions")]
    assert exact == {"transaction_ids": ["bt-1"], "invoice_ids": ["inv-1"]}
    assert fee["reconciliation_adjustment"] == {"account_id": ACC["6400"]} and "transaction_allocations" not in fee
    assert split["transaction_allocations"][1] == {"record_id": "inv-2", "allocation": {"amount": "500.00", "currency": "USD"}}


def test_create_subscription_makes_customer_and_draft_contract(client, fake, lk):
    b = RilletBilling(client, dict(CFG), lk)
    sub = {"id": "S-1002", "source_deal": "D-1002", "source_contract": "C-1002.txt", "start_date": "2026-12-01",
           "term_months": 24, "billing_frequency": "annual",
           "lines": [{"sku": "PLAT-ENT", "qty": 1, "unit_price": 3750.0}, {"sku": "IMPL", "qty": 1, "unit_price": 15000.0},
                     {"sku": "API-CALLS", "qty": 1, "unit_price": 2.0}]}
    b.create_subscription({"name": "Globex Corporation", "entity": "US01", "email": "ap@globex.example"}, sub)
    cust = fake.calls("POST", "/customers")[0]["body"]
    assert cust["external_references"] == [{"type": "davero", "id": "D-1002"}]
    dk = fake.calls("POST", "/draft-contracts")[0]["body"]
    assert dk["scope"] == "FULL" and dk["end_date"] == "2028-11-30" and dk["subsidiary_id"] == US
    assert dk["items"][0]["price"] == {"type": "FIXED_RECURRING", "interval_months": 12, "amount": {"amount": "45000.00", "currency": "USD"}}
    assert dk["items"][1]["price"]["type"] == "ONE_TIME"
    assert dk["items"][2]["price"]["billing_scheme"] == "PER_UNIT" and dk["items"][2]["price"]["units"] == 1000
    assert dk["amount"]["amount"] == "105000.00"          # 3,750 x 24 + 15,000


def test_usage_terms_history_and_load(client, fake, lk):
    b = RilletBilling(client, dict(CFG), lk)
    t = b.usage_terms()
    assert t == [{"customer_id": "c-1", "metric": "usage", "sku": "API-CALLS", "rate_per_1000": 2.0,
                  "included_units": 0, "prepaid": False, "contract_item_id": "ki-2"}]
    assert b.usage_history("c-1") == [100000.0, 120000.0, 110000.0]
    b.load_usage("2026-11", [{"customer_id": "c-1", "units": 420000}], [])
    assert fake.calls("PATCH", "/contract-items/ki-2/usage")[0]["body"] == {"usage": [{"date": "2026-11-30", "quantity": 420000}]}


def test_mrr_and_revenue_drivers_from_waterfall(client, lk):
    b = RilletBilling(client, dict(CFG), lk)
    assert b.mrr("2026-11") == 17500.0
    d = {x["customer"]: (x["type"], x["change"]) for x in b.revenue_drivers("2026-11")}
    assert d == {"Contoso Ltd": ("expansion", 3000.0), "Soylent": ("new", 10000.0), "Vandelay": ("churn", -1000.0)}


def test_bank_receipts_only_unmatched_inflows(client, lk):
    r = RilletBank(client, dict(CFG), lk).receipts()
    assert [x["id"] for x in r] == ["bt-1"] and r[0]["payer"] == "CONTOSO LTD" and r[0]["entity"] == "US01"


# ---- payables -------------------------------------------------------------------------------

class _Purchasing:
    def purchase_orders(self):
        return [{"id": "PO-9001", "vendor_id": "v-1", "entity": "US01",
                 "lines": [{"line": 1, "item": "ITM-100", "qty": 300, "unit_price": 52.0, "account": "5100", "department": "OPS"}]}]

    def receipts(self):
        return [{"po_id": "PO-9001", "line": 1, "qty": 300, "date": "2026-11-25"}]


def test_payables_bills_and_update(client, fake, lk):
    p = RilletPayables(client, dict(CFG), purchasing=_Purchasing(), lookups=lk)
    bills = p.bills()
    assert bills[0]["po_id"] == "PO-9001" and bills[0]["lines"][0]["qty"] is None
    p.update_bill("b-1", "approved_for_payment", coding=[{"account": "5100"}], note="matched")
    put = fake.calls("PUT", "/bills/b-1")[0]["body"]
    assert put["items"][0]["account_code"] == "5100" and put["expense_number"] == "MS-5521"   # full replace keeps fields
    assert fake.calls("PATCH", "/bills/b-1/metadata")[0]["body"] == {
        "metadata": {"metadata.davero_match_status": "approved_for_payment", "metadata.davero_match_note": "matched"}}


# ---- webhooks --------------------------------------------------------------------------------

def _signed(body=b'{"id":"inv-1"}', entity="INVOICE", event="CREATED", sigs=None):
    token = base64.b64encode(b"super-secret-token").decode()
    ts = datetime.now(timezone.utc).isoformat()
    sig = webhooks.sign(token, ts, "evt-1", entity, event, body)
    h = {"X-Rillet-Timestamp": ts, "X-Rillet-Id": "evt-1", "X-Rillet-Entity": entity, "X-Rillet-Event": event,
         "X-Rillet-Signature": sigs or f"old-sig, {sig}"}
    return h, body, token


def test_webhook_verifies_and_routes():
    h, body, token = _signed()
    queued = []
    assert webhooks.handle(h, body, token, lambda ids, ev: queued.append(ids)) == [3] and queued == [[3]]


def test_webhook_rejects_tampering_and_too_many_signatures():
    h, body, token = _signed()
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(h, body + b" ", token)
    h2, body2, token2 = _signed(sigs=",".join(["x"] * 11))
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(h2, body2, token2)


# ---- agents end to end on Rillet (billing + ledger in Rillet) -----------------------------------

@pytest.fixture
def rctx(tmp_path, fake, client):
    cfg = load_config(ROOT / "config" / "demo_client.json")
    cfg["output_dir"] = str(tmp_path)
    cfg["systems"] = {"ledger": "rillet", "billing": "rillet", "payables": "rillet", "p2p": "jobscope"}
    cfg["rillet"] = copy.deepcopy({k: v for k, v in CFG.items() if not k.startswith("_")})
    return Context(cfg, SandboxState.fresh(), LLM(offline=True), rillet_client=client)


def test_agent4_matches_cash_in_rillet_and_approval_posts(rctx, fake):
    r = AGENTS[4](rctx).run()
    p = {x.ref: x for x in r.proposals}
    assert p["bt-1"].status == "auto_applied"        # exact match, within tier-2 limits
    assert fake.calls("POST", "/bank-transactions/reconcile/transactions")[0]["body"]["invoice_ids"] == ["inv-1"]


def test_agent11_skips_subledger_when_rillet_bills(rctx):
    r = AGENTS[11](rctx).run()
    assert "subledger_not_applicable" in [f.code for f in r.findings]


def test_agent12_never_reposts_rillet_schedules(rctx, fake):
    r = AGENTS[12](rctx).run()
    assert r.proposals == [] and not fake.calls("POST", "/journal-entries")


def test_agent13_reads_rillet_close_checklist(rctx):
    r = AGENTS[13](rctx).run()
    assert r.report["readiness_pct"] == 50 and r.report["close_day"] == 5


def test_agent15_pack_from_rillet_reports(rctx):
    r = AGENTS[15](rctx).run()
    assert r.report["revenue"] == 229600.0 and r.report["ARR"] == 210000.0


def test_agent6_defers_to_rillet_amendments(rctx):
    r = AGENTS[6](rctx).run()
    assert [f.code for f in r.findings] == ["handled_by_platform"] and r.proposals == []


def test_agent10_accrual_posts_with_auto_reversal_after_approval(rctx, fake):
    rctx.config["systems"]["payables"] = "jobscope"   # POs, receipts and bills from the purchasing mock
    from davero.adapters.factory import build_adapters
    rctx.adapters = build_adapters(rctx.state.store, rctx.config, rctx.adapters["_rillet_client"])
    r = AGENTS[10](rctx).run()
    acc = next(x for x in r.proposals if x.ref == "ACC-2026-11-US01")
    rctx.control.approve(acc.id, "controller", rctx)
    body = fake.calls("POST", "/journal-entries")[0]["body"]
    assert body["reversal_date"] == "2026-12-01" and body["subsidiary_id"] == US


def test_agents_16_to_18_run_on_rillet(rctx, fake):
    r16 = AGENTS[16](rctx).run()
    assert r16.report["kpis"] >= 9 and r16.proposals[0].status == "queued"
    r17 = AGENTS[17](rctx).run()                      # outside entities come from their own ERPs
    assert "MERP-DE01-2026-11" in {p.ref for p in r17.proposals}
    r18 = AGENTS[18](rctx).run()                      # payroll register from the provider, balances from Rillet
    assert {p.ref for p in r18.proposals} >= {"PAYACC-2026-11-US01", "BONUS-2026-11-US01"}
    assert not fake.calls("POST", "/journal-entries")  # nothing posts before approval
