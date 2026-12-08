"""Replay tests: every agent is run on the sample data and must catch the planted edge cases.

When an agent is configured for a client, copy these tests and replace the sample data with
anonymised history from that client (past contracts, invoice runs, receipts, MRP runs...).
A new agent version is released only when its replay tests pass.
"""
import json
from types import SimpleNamespace

import pytest

from davero.agents import AGENTS
from davero.core.context import ROOT, Context, SandboxState, load_config
from davero.core.llm import LLM


@pytest.fixture
def ctx(tmp_path):
    cfg = load_config(ROOT / "config" / "demo_client.json")
    cfg["output_dir"] = str(tmp_path)
    return Context(cfg, SandboxState.fresh(), LLM(offline=True))


def run(ctx, n):
    return AGENTS[n](ctx).run()


def codes(result):
    return sorted(f.code for f in result.findings)


def by_ref(result):
    return {p.ref: p for p in result.proposals}


def test_registry_has_18_agents_with_complete_cards():
    assert sorted(AGENTS) == list(range(1, 19))
    for cls in AGENTS.values():
        c = cls.card
        assert c.purpose and c.trigger and c.steps and c.exceptions and c.kpis and c.discovery_questions
        assert c.default_tier in (0, 1, 2, 3)


def test_01_contract_intake(ctx):
    r = run(ctx, 1)
    assert codes(r) == ["contract_crm_mismatch", "discount_above_policy", "non_standard_terms"]
    p = by_ref(r)
    assert set(p) == {"D-1001", "D-1002", "D-1003"}          # D-1004 is not closed-won
    assert p["D-1001"].confidence > p["D-1002"].confidence
    assert p["D-1002"].payload["subscription"]["lines"][0]["unit_price"] == 3750.0  # contract governs
    assert all(x.status == "queued" for x in r.proposals)


def test_02_usage(ctx):
    r = run(ctx, 2)
    assert codes(r) == ["credits_exhausted", "duplicate_event", "unknown_customer", "usage_spike"]
    recs = {x["customer_id"]: x for x in r.proposals[0].payload["records"]}
    assert recs["C-103"]["billable_amount"] == 640.0               # (420,000 - 100,000) / 1,000 x 2
    assert recs["C-104"]["credit_drawdown"] == 500.0 and recs["C-104"]["billable_amount"] == 100.0


def test_03_invoice_triage_holds_and_releases(ctx):
    r = run(ctx, 3)
    actions = {p.ref: p.action for p in r.proposals}
    assert actions == {"INV-2001": "release_invoice", "INV-2002": "hold_invoice", "INV-2003": "release_invoice",
                       "INV-2004": "hold_invoice", "INV-2005": "hold_invoice", "INV-2006": "hold_invoice",
                       "INV-2007": "release_invoice"}
    assert all(p.status == "auto_applied" for p in r.proposals)    # tier 2, within limits
    held = {i["id"] for i in ctx.adapters["billing"].invoices("held")}
    assert held == {"INV-2002", "INV-2004", "INV-2005", "INV-2006"}


def test_04_cash_application(ctx):
    r = run(ctx, 4)
    p = by_ref(r)
    assert p["R-501"].status == "auto_applied"
    assert [a["invoice_id"] for a in p["R-502"].payload["allocations"]] == ["INV-1902", "INV-1908"]
    assert p["R-503"].payload["fee_writeoff"] == 25.0
    assert "R-503-fee" in p                                        # mock billing does not book fees itself
    assert "unidentified_payer" in codes(r)
    assert r.report["cash_unapplied"] == 3000.0


def test_05_collections_respects_policy(ctx):
    r = run(ctx, 5)
    emails = [p for p in r.proposals if p.action == "send_email"]
    assert {p.ref for p in emails} == {"C-101", "C-102", "C-103"}
    assert {"strategic_account", "disputed_account", "broken_promise", "reliable_late_payer"} <= set(codes(r))
    assert all(p.status == "queued" for p in emails)               # nothing is emailed without a person


def test_06_revenue_edge_cases(ctx):
    r = run(ctx, 6)
    p = {(x.ref, x.action): x for x in r.proposals}
    assert p[("M-02", "update_revenue_schedule")].payload["monthly_amount"] == 4000.0
    assert p[("M-03", "post_journal_entry")].amount == 3000.0      # 20,000 x 60% - 9,000
    assert all(x.status == "queued" for x in r.proposals)          # tier 3


def test_07_planned_po(ctx):
    r = run(ctx, 7)
    p = by_ref(r)
    assert p["PL-1,PL-2"].payload["vendor_id"] == "V-01"           # cheaper V-02 misses the need date
    assert p["PL-1,PL-2"].requires_second_approver                 # above the manager limit
    assert {"lead_time_miss", "price_above_tolerance", "no_approved_vendor", "item_on_hold"} <= set(codes(r))
    assert "PL-4" not in "".join(p) and "PL-5" not in "".join(p)


def test_08_three_way_match(ctx):
    r = run(ctx, 8)
    bills = {b["id"]: b["status"] for b in ctx.adapters["p2p"].bills()}
    assert bills == {"B-01": "approved_for_payment", "B-02": "variance_hold", "B-03": "variance_hold",
                     "B-04": "duplicate_hold", "B-05": "needs_approval"}
    je = ctx.adapters["ledger"].journal_entries()
    assert len(je) == 1 and je[0]["lines"][-1] == {"account": "2000", "debit": 0, "credit": 15600.0}


def test_09_vendor_onboarding(ctx):
    r = run(ctx, 9)
    assert {"tin_name_mismatch", "possible_duplicate", "bank_change_request", "missing_documents"} == set(codes(r))
    bank = next(p for p in r.proposals if p.action == "update_vendor_bank")
    assert bank.requires_second_approver and bank.status == "queued"


def test_10_spend_accrual(ctx):
    r = run(ctx, 10)
    acc = by_ref(r)["ACC-2026-11-US01"]
    assert acc.amount == 64000.0                                   # 15,600 + 2,400 + 4,000 + 42,000 AWS
    assert "ACC-OCT-1" in by_ref(r)                                # reversal
    assert codes(r) == ["irregular_vendor"]


def test_11_reconciler(ctx):
    r = run(ctx, 11)
    assert {"sync_failure", "timing_difference", "one_sided_intercompany"} == set(codes(r))
    assert r.report["unexplained_items"] == 0
    assert by_ref(r)["IC-77"].payload["entity"] == "UK01"


def test_12_recurring_entries(ctx):
    r = run(ctx, 12)
    st = {p.ref: p.status for p in r.proposals}
    assert st == {"SCH-1": "auto_applied", "SCH-2": "queued", "SCH-3": "queued", "SCH-4": "queued"}


def test_13_close_readiness(ctx):
    r = run(ctx, 13)
    assert r.report["readiness_pct"] == 38 and r.report["close_day"] == 5
    assert all(p.status == "sent" for p in r.proposals)            # internal digests only


def test_14_flux(ctx):
    r = run(ctx, 14)
    assert r.report["accounts_over_threshold"] == 4
    assert r.proposals == []                                       # tier 0: analysis only


def test_15_pack_ties_out(ctx, tmp_path):
    r = run(ctx, 15)
    assert r.report["revenue"] == 250100.0
    assert "tie_out_failed" not in codes(r)
    assert {"covenant_near_breach", "close_not_complete"} <= set(codes(r))
    assert (tmp_path / "board_pack_2026-11.md").exists()


def test_16_board_deck_traces_and_flags(ctx, tmp_path):
    r = run(ctx, 16)
    assert codes(r) == ["close_not_complete", "restated_kpi", "untraced_kpi"]
    restated = next(f for f in r.findings if f.code == "restated_kpi")
    assert restated.ref == "EBITDA"                                 # deck said -1,900; books say -2,900
    assert r.report["kpis"] == 10                                   # NPS left out until it has a source
    assert r.report["variances_explained"] == 2                     # software and professional fees
    assert (tmp_path / "board_deck_2026-11.md").exists() and (tmp_path / "board_deck_2026-11_kpi_trace.csv").exists()
    assert r.proposals[0].action == "publish_pack" and r.proposals[0].status == "queued"


def test_17_multi_erp_imports_clean_entities_only(ctx):
    r = run(ctx, 17)
    assert codes(r) == ["intercompany_mismatch", "unmapped_account"]
    p = by_ref(r)
    assert set(p) == {"MERP-DE01-2026-11"}                          # CA01 blocked: Merchant fees unmapped
    lines = {x["account"]: x for x in p["MERP-DE01-2026-11"].payload["lines"]}
    assert lines["4000"]["credit"] == 50000.0 and lines["2310"]["credit"] == 12000.0
    assert p["MERP-DE01-2026-11"].amount == 62000.0


def test_17_unbalanced_trial_balance_is_blocked(ctx):
    ctx.state.store["external_ledgers"]["trial_balances"]["DE01"]["2026-11"]["40000"] = -49000.0
    r = run(ctx, 17)
    assert "tb_unbalanced" in codes(r)
    assert "MERP-DE01-2026-11" not in by_ref(r)


def test_18_payroll_close(ctx):
    r = run(ctx, 18)
    assert codes(r) == ["paid_after_termination", "payroll_clearing_not_zero", "unmapped_department"]
    assert "PR-US-23" in next(f.message for f in r.findings if f.code == "payroll_clearing_not_zero")
    p = by_ref(r)
    assert set(p) == {"PAYACC-2026-11-US01", "BONUS-2026-11-US01", "PTO-2026-11-UK01"}
    acc = p["PAYACC-2026-11-US01"]
    assert acc.payload["reversal_date"] == "2026-12-01"
    gross = round(755000 / 260 * 6, 2)                                # 6 working days, active staff only
    assert acc.amount == round(gross + round(gross * 0.0765, 2), 2)   # plus employer tax
    assert p["BONUS-2026-11-US01"].amount == 5375.0                   # 1,500 + 1,375 + 2,500
    assert p["PTO-2026-11-UK01"].amount == 2769.23


# ---- control plane -----------------------------------------------------------

def test_approval_rules(ctx):
    r = run(ctx, 9)
    bank = next(p for p in r.proposals if p.action == "update_vendor_bank")
    c = ctx.control
    with pytest.raises(PermissionError):
        c.approve(bank.id, "agent-9", ctx)                         # agents never approve
    with pytest.raises(PermissionError):
        c.approve(bank.id, "someone.else", ctx)                    # not on the approver list
    assert c.approve(bank.id, "ap.lead", ctx).status == "awaiting_second_approval"
    with pytest.raises(PermissionError):
        c.approve(bank.id, "ap.lead", ctx)                         # segregation of duties
    assert c.approve(bank.id, "controller", ctx).status == "approved_applied"


def test_kill_switch(ctx):
    ctx.config["agents"]["3"]["paused"] = True
    r = run(ctx, 3)
    assert r.proposals == [] and r.report["status"] == "paused by kill switch"


def test_tier_override_forces_review(ctx):
    ctx.config["agents"]["3"]["tier"] = 1
    r = run(ctx, 3)
    assert all(p.status == "queued" for p in r.proposals)


def test_audit_log_records_every_run(ctx):
    run(ctx, 4)
    events = [e["event"] for e in ctx.state.audit]
    assert events[0] == "run_start" and events[-1] == "run_end" and "proposal" in events


# ---- Claude path (tool use), with a fake client so the test needs no API key ---------

class FakeClient:
    def __init__(self, tool_input):
        self.tool_input = tool_input
        self.messages = self
        self.requests = []

    def create(self, **kw):
        self.requests.append(kw)
        if "tools" in kw:
            return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=self.tool_input)])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="Drafted by Claude")])


def test_claude_tool_use_path(tmp_path):
    cfg = load_config(ROOT / "config" / "demo_client.json")
    cfg["output_dir"] = str(tmp_path)
    llm = LLM(offline=True)
    llm.offline, llm.client = False, FakeClient({"allocations": [{"invoice_id": "INV-1902", "amount": 2000.0},
                                                                 {"invoice_id": "INV-1908", "amount": 2000.0}]})
    ctx = Context(cfg, SandboxState.fresh(), llm)
    r = AGENTS[4](ctx).run()
    req = llm.client.requests[0]
    assert req["tool_choice"] == {"type": "tool", "name": "record_remittance"}
    assert by_ref(r)["R-502"].payload["allocations"][1]["invoice_id"] == "INV-1908"
    assert any(c["mode"] == "claude" for c in llm.calls)
