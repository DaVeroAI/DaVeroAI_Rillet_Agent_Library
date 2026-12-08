"""Builds the sandbox sample data: a fictional SaaS company, "Acme Analytics", that runs Rillet
as its ledger, a billing platform (Maxio, Tabs or Zenskar), and Jobscope/Ramp for purchasing.

All names and figures are invented. Each dataset deliberately contains the edge cases the
agents are meant to catch, so every agent produces both clean proposals and exceptions.

Run:  python tools/build_sample_data.py
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "sample_data"
(OUT / "contracts").mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- CRM (agent 1)
crm = {
    "price_book": [
        {"sku": "PLAT-PRO", "name": "Platform Pro", "list_price": 2000.0, "unit": "month"},
        {"sku": "PLAT-ENT", "name": "Platform Enterprise", "list_price": 5000.0, "unit": "month"},
        {"sku": "API-CALLS", "name": "API calls (per 1,000)", "list_price": 2.0, "unit": "usage"},
        {"sku": "IMPL", "name": "Implementation", "list_price": 15000.0, "unit": "one-time"},
    ],
    "deals": [
        {"deal_id": "D-1001", "stage": "closed_won", "customer_name": "Northwind Traders", "entity": "US01",
         "contract_ref": "C-1001.txt", "start_date": "2026-12-01", "term_months": 12, "billing_frequency": "monthly",
         "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 1800.0}], "owner": "jordan@acme.example"},
        {"deal_id": "D-1002", "stage": "closed_won", "customer_name": "Globex Corporation", "entity": "US01",
         "contract_ref": "C-1002.txt", "start_date": "2026-12-01", "term_months": 24, "billing_frequency": "annual",
         "lines": [{"sku": "PLAT-ENT", "qty": 1, "unit_price": 4000.0}, {"sku": "IMPL", "qty": 1, "unit_price": 15000.0}],
         "owner": "maria@acme.example"},
        {"deal_id": "D-1003", "stage": "closed_won", "customer_name": "Pied Piper", "entity": "US01",
         "contract_ref": "C-1003.txt", "start_date": "2026-12-15", "term_months": 12, "billing_frequency": "monthly",
         "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 2000.0}, {"sku": "API-CALLS", "qty": 1, "unit_price": 2.0}],
         "owner": "jordan@acme.example"},
        {"deal_id": "D-1004", "stage": "negotiation", "customer_name": "Hooli", "entity": "US01",
         "contract_ref": "", "start_date": "2027-01-01", "term_months": 12, "billing_frequency": "monthly",
         "lines": [{"sku": "PLAT-ENT", "qty": 1, "unit_price": 5000.0}], "owner": "maria@acme.example"},
    ],
}
contracts = {
    "C-1001.txt": """ORDER FORM C-1001
Customer: Northwind Traders
Start date: 2026-12-01
Term (months): 12
Billing frequency: monthly
Payment terms: Net 30
Line: PLAT-PRO | Qty: 1 | Unit price: 1800.00
Special terms: none
""",
    "C-1002.txt": """ORDER FORM C-1002
Customer: Globex Corporation
Start date: 2026-12-01
Term (months): 24
Billing frequency: annual
Payment terms: Net 45
Line: PLAT-ENT | Qty: 1 | Unit price: 3750.00
Line: IMPL | Qty: 1 | Unit price: 15000.00
Special terms: none
""",
    "C-1003.txt": """ORDER FORM C-1003
Customer: Pied Piper
Start date: 2026-12-15
Term (months): 12
Billing frequency: monthly
Payment terms: Net 30
Line: PLAT-PRO | Qty: 1 | Unit price: 2000.00
Line: API-CALLS | Qty: 1 | Unit price: 2.00
Special terms: Customer may terminate for convenience on 60 days written notice.
""",
}

# ---------------------------------------------------------------- Billing platform
customers = [
    {"id": "C-101", "name": "Contoso Ltd", "entity": "US01", "po_required": True, "email": "ap@contoso.example", "owner": "maria@acme.example", "tags": []},
    {"id": "C-102", "name": "Fabrikam Inc", "entity": "US01", "po_required": False, "email": "ap@fabrikam.example", "owner": "jordan@acme.example", "tags": []},
    {"id": "C-103", "name": "Initech", "entity": "US01", "po_required": False, "email": "billing@initech.example", "owner": "jordan@acme.example", "tags": []},
    {"id": "C-104", "name": "Umbrella Corp", "entity": "US01", "po_required": False, "email": "ap@umbrella.example", "owner": "maria@acme.example", "tags": []},
    {"id": "C-105", "name": "Stark Industries", "entity": "US01", "po_required": False, "email": "ap@stark.example", "owner": "maria@acme.example", "tags": ["strategic"]},
    {"id": "C-106", "name": "Wayne Enterprises", "entity": "US01", "po_required": True, "email": "ap@wayne.example", "owner": "jordan@acme.example", "tags": ["disputed"]},
    {"id": "C-107", "name": "Hooli UK", "entity": "UK01", "po_required": False, "email": "ap@hooli-uk.example", "owner": "maria@acme.example", "tags": ["reliable_late_payer"]},
]
subscriptions = [
    {"id": "S-101", "customer_id": "C-101", "lines": [{"sku": "PLAT-ENT", "qty": 1, "unit_price": 4500.0}], "start_date": "2026-01-01", "term_months": 12},
    {"id": "S-102", "customer_id": "C-102", "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 2000.0}], "start_date": "2026-03-01", "term_months": 12},
    {"id": "S-103", "customer_id": "C-103", "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 1800.0}], "start_date": "2026-02-01", "term_months": 24},
    {"id": "S-104", "customer_id": "C-104", "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 2000.0}], "start_date": "2026-04-01", "term_months": 12},
    {"id": "S-105", "customer_id": "C-105", "lines": [{"sku": "PLAT-ENT", "qty": 1, "unit_price": 5000.0}], "start_date": "2026-05-01", "term_months": 12},
    {"id": "S-106", "customer_id": "C-106", "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 1900.0}], "start_date": "2026-01-15", "term_months": 12},
    {"id": "S-107", "customer_id": "C-107", "lines": [{"sku": "PLAT-PRO", "qty": 1, "unit_price": 1600.0}], "start_date": "2026-06-01", "term_months": 12},
]


def inv(i, cid, lines, status, issued, due, tax_rate=0.0, po=None, period="2026-12"):
    sub = round(sum(l["qty"] * l["unit_price"] for l in lines), 2)
    return {"id": i, "customer_id": cid, "lines": lines, "subtotal": sub, "tax_rate": tax_rate,
            "total": round(sub * (1 + tax_rate), 2), "status": status, "issue_date": issued, "due_date": due,
            "po_number": po, "period": period, "amount_paid": 0.0}


L = lambda sku, price, qty=1: {"sku": sku, "qty": qty, "unit_price": price}
invoices = [
    # Prior (November) invoices: used for comparisons by agent 3
    inv("INV-1801", "C-101", [L("PLAT-ENT", 4500)], "paid", "2026-11-01", "2026-12-01", po="PO-7781", period="2026-11"),
    inv("INV-1802", "C-102", [L("PLAT-PRO", 2000)], "paid", "2026-11-01", "2026-12-01", period="2026-11"),
    inv("INV-1803", "C-103", [L("PLAT-PRO", 1800), L("API-CALLS", 2.0, 100)], "paid", "2026-11-01", "2026-12-01", period="2026-11"),
    inv("INV-1804", "C-104", [L("PLAT-PRO", 2000)], "paid", "2026-11-01", "2026-12-01", period="2026-11"),
    inv("INV-1805", "C-105", [L("PLAT-ENT", 5000)], "paid", "2026-11-01", "2026-12-01", period="2026-11"),
    inv("INV-1806", "C-106", [L("PLAT-PRO", 1900)], "paid", "2026-11-01", "2026-12-01", po="PO-WE-55", period="2026-11"),
    inv("INV-1807", "C-107", [L("PLAT-PRO", 1600)], "paid", "2026-11-01", "2026-12-01", tax_rate=0.0, period="2026-11"),
    # Open receivables: agents 4 and 5
    inv("INV-1901", "C-101", [L("PLAT-ENT", 4500)], "open", "2026-10-01", "2026-10-31", po="PO-7781", period="2026-10"),
    inv("INV-1902", "C-102", [L("PLAT-PRO", 2000)], "open", "2026-10-31", "2026-11-30", period="2026-11"),
    inv("INV-1903", "C-103", [L("PLAT-PRO", 1800), L("API-CALLS", 2.0, 175)], "open", "2026-10-31", "2026-11-30", period="2026-11"),
    inv("INV-1904", "C-105", [L("PLAT-ENT", 5000)], "open", "2026-08-31", "2026-09-30", period="2026-09"),
    inv("INV-1905", "C-106", [L("PLAT-PRO", 1900)], "open", "2026-09-15", "2026-10-15", po="PO-WE-51", period="2026-09"),
    inv("INV-1906", "C-104", [L("PLAT-PRO", 2000)], "open", "2026-11-30", "2026-12-30", period="2026-12"),
    inv("INV-1907", "C-107", [L("PLAT-PRO", 1600)], "open", "2026-10-16", "2026-11-15", period="2026-10"),
    inv("INV-1908", "C-102", [L("PLAT-PRO", 2000)], "open", "2026-10-01", "2026-10-31", period="2026-10"),
    inv("INV-1909", "C-103", [L("PLAT-PRO", 1800), L("API-CALLS", 2.0, 50)], "open", "2026-09-20", "2026-10-20", period="2026-09"),
    # December draft run: agent 3
    inv("INV-2001", "C-101", [L("PLAT-ENT", 4500)], "draft", "2026-12-01", "2026-12-31", po="PO-7781"),
    inv("INV-2002", "C-102", [L("PLAT-PRO", 2200)], "draft", "2026-12-01", "2026-12-31"),
    inv("INV-2003", "C-103", [L("PLAT-PRO", 1800), L("API-CALLS", 2.0, 120)], "draft", "2026-12-01", "2026-12-31"),
    inv("INV-2004", "C-105", [L("PLAT-ENT", 5000), L("IMPL", 12000)], "draft", "2026-12-01", "2026-12-31"),
    inv("INV-2005", "C-106", [L("PLAT-PRO", 1900)], "draft", "2026-12-01", "2026-12-31", po=None),
    inv("INV-2006", "C-107", [L("PLAT-PRO", 1600)], "draft", "2026-12-01", "2026-12-31", tax_rate=0.20),
    inv("INV-2007", "C-104", [L("PLAT-PRO", 2000)], "draft", "2026-12-01", "2026-12-31"),
]
billing = {
    "customers": customers,
    "subscriptions": subscriptions,
    "usage_terms": [
        {"customer_id": "C-103", "metric": "api_calls", "sku": "API-CALLS", "rate_per_1000": 2.0, "included_units": 100000, "prepaid": False},
        {"customer_id": "C-104", "metric": "api_calls", "sku": "API-CALLS", "rate_per_1000": 2.0, "included_units": 0, "prepaid": True},
    ],
    "credit_balances": {"C-104": 500.0},
    "usage_history": {"C-103": [120000, 130000, 125000], "C-104": [150000, 160000, 155000]},
    "invoices": invoices,
    "payments": [],
    "promises": [
        {"invoice_id": "INV-1909", "amount": 1900.0, "promise_date": "2026-11-25", "kept": None, "note": "Promised by AP manager on call 2026-11-18"},
    ],
    "contract_modifications": [
        {"id": "M-01", "contract_id": "S-101", "customer_id": "C-101", "effective": "2026-07-01",
         "description": "Added 5 Platform Pro seats as a separate add-on at list price", "adds_distinct_goods": True,
         "priced_at_ssp": True, "remaining_goods_distinct": True},
        {"id": "M-02", "contract_id": "S-105", "customer_id": "C-105", "effective": "2026-11-01",
         "description": "Monthly fee reduced from 5,000 to 4,000 for the remaining term as a retention concession",
         "adds_distinct_goods": False, "priced_at_ssp": False, "remaining_goods_distinct": True,
         "new_monthly_amount": 4000.0},
        {"id": "M-03", "contract_id": "IMPL-102", "customer_id": "C-102", "effective": "2026-11-15",
         "description": "Implementation scope extended (two more integrations) for an additional 5,000 fee",
         "adds_distinct_goods": False, "priced_at_ssp": False, "remaining_goods_distinct": False,
         "added_consideration": 5000.0},
    ],
    "revenue_schedules": {
        "S-101": {"contract_id": "S-101", "type": "ratable", "monthly_amount": 4500.0, "end": "2026-12-31"},
        "S-105": {"contract_id": "S-105", "type": "ratable", "monthly_amount": 5000.0, "end": "2027-04-30",
                  "remaining_months": 6},
        "IMPL-102": {"contract_id": "IMPL-102", "type": "percent_complete", "total_consideration": 15000.0,
                     "recognized_to_date": 9000.0, "percent_complete": 0.60, "entity": "US01"},
    },
    "subledger": {
        "US01": {"accounts_receivable": 31900.0, "deferred_revenue": 118500.0},
        "UK01": {"accounts_receivable": 1600.0, "deferred_revenue": 4800.0},
    },
    "sync_log": [
        {"entity": "US01", "object": "invoice", "ref": "INV-1950", "amount": 1900.0, "status": "failed",
         "account": "accounts_receivable", "error": "Customer mapping missing in ledger", "ts": "2026-11-29T10:04:00Z"},
        {"entity": "US01", "object": "revenue_release", "ref": "RR-2026-11-30", "amount": -1500.0, "status": "posted_after_cutoff",
         "account": "deferred_revenue", "error": "", "ts": "2026-12-01T02:00:00Z"},
    ],
    "revenue_drivers": {
        "2026-11": [
            {"account": "4000", "customer": "Contoso Ltd", "type": "expansion", "change": 3000.0},
            {"account": "4000", "customer": "Soylent", "type": "new", "change": 10000.0},
            {"account": "4000", "customer": "Massive Dynamic", "type": "new", "change": 6000.0},
            {"account": "4000", "customer": "Vandelay Industries", "type": "churn", "change": -1000.0},
            {"account": "4100", "customer": "Initech", "type": "usage", "change": 4000.0},
            {"account": "4100", "customer": "Umbrella Corp", "type": "usage", "change": 1500.0},
            {"account": "4200", "customer": "Fabrikam Inc", "type": "services milestone timing", "change": -6000.0},
        ]
    },
    "mrr": {"2026-10": 225000.0, "2026-11": 243000.0},
}

usage_feed = {"period": "2026-11", "events": [
    {"event_id": "E-0001", "customer_id": "C-103", "metric": "api_calls", "quantity": 200000, "date": "2026-11-14"},
    {"event_id": "E-0002", "customer_id": "C-103", "metric": "api_calls", "quantity": 220000, "date": "2026-11-28"},
    {"event_id": "E-0002", "customer_id": "C-103", "metric": "api_calls", "quantity": 220000, "date": "2026-11-28"},
    {"event_id": "E-0003", "customer_id": "C-104", "metric": "api_calls", "quantity": 150000, "date": "2026-11-10"},
    {"event_id": "E-0004", "customer_id": "C-104", "metric": "api_calls", "quantity": 150000, "date": "2026-11-25"},
    {"event_id": "E-0005", "customer_id": "C-999", "metric": "api_calls", "quantity": 5000, "date": "2026-11-20"},
]}

# ---------------------------------------------------------------- Bank (agent 4)
bank = {
    "receipts": [
        {"id": "R-501", "date": "2026-12-04", "amount": 4500.0, "payer": "CONTOSO LTD", "memo": "INV-1901", "entity": "US01"},
        {"id": "R-502", "date": "2026-12-04", "amount": 4000.0, "payer": "FABRIKAM INC", "memo": "SEE REMITTANCE", "entity": "US01"},
        {"id": "R-503", "date": "2026-12-04", "amount": 2125.0, "payer": "INITECH", "memo": "INV-1903", "entity": "US01"},
        {"id": "R-504", "date": "2026-12-04", "amount": 3000.0, "payer": "ACME HOLDINGS LLC", "memo": "", "entity": "US01"},
    ],
    "remittances": {
        "R-502": "From: ap@fabrikam.example\nSubject: Payment advice\n\nHi team, we sent 4,000.00 today covering invoices INV-1902 (2,000.00) and INV-1908 (2,000.00). Thanks, Fabrikam AP",
    },
}

# ---------------------------------------------------------------- Ledger (Rillet)
ledger = {
    "entities": ["US01", "UK01"],
    "balances": {
        "US01": {"2026-11": {"1000": 2850000.0, "1100": 30000.0, "1300": 25000.0, "2400": 120000.0}},
        "UK01": {"2026-11": {"1000": 150000.0, "1100": 1600.0, "2300": 23500.0, "2400": 4800.0}},
    },
    "account_names": {
        "1000": "Cash", "1100": "Accounts receivable", "1200": "Prepaid expenses", "1300": "Due from UK01",
        "1400": "Contract asset", "2000": "Accounts payable", "2100": "Accrued liabilities", "2300": "Due to US01",
        "2400": "Deferred revenue", "4000": "Subscription revenue", "4100": "Usage revenue", "4200": "Services revenue",
        "5000": "Hosting", "5100": "Materials", "6000": "Payroll", "6100": "Software", "6200": "Rent",
        "6300": "Commissions", "6400": "Bank fees", "6500": "Professional fees", "6600": "Insurance",
    },
    "trial_balance": {
        "US01": {
            "2026-10": {"4000": 210000.0, "4100": 9000.0, "4200": 12000.0, "5000": 42000.0, "6000": 140000.0,
                        "6100": 18000.0, "6200": 9000.0, "6300": 6000.0, "6500": 3000.0, "6600": 2500.0},
            "2026-11": {"4000": 228000.0, "4100": 14500.0, "4200": 6000.0, "5000": 42000.0, "6000": 148000.0,
                        "6100": 26500.0, "6200": 9000.0, "6300": 6200.0, "6500": 15000.0, "6600": 2500.0,
                        "1000": 2850000.0},
        },
        "UK01": {
            "2026-10": {"4000": 1600.0, "6000": 12000.0, "6200": 3000.0},
            "2026-11": {"4000": 1600.0, "6000": 12000.0, "6200": 3000.0, "1000": 150000.0},
        },
    },
    "budget": {
        "US01": {"2026-11": {"4000": 225000.0, "4100": 10000.0, "4200": 10000.0, "5000": 43000.0, "6000": 150000.0,
                             "6100": 20000.0, "6200": 9000.0, "6300": 6000.0, "6500": 4000.0, "6600": 2500.0}},
        "UK01": {"2026-11": {"4000": 1600.0, "6000": 12000.0, "6200": 3000.0}},
    },
    "expense_drivers": {
        "2026-11": [
            {"account": "6100", "vendor": "Datadog", "change": 4000.0, "note": "First month of new monitoring contract (accrued)"},
            {"account": "6100", "vendor": "Snowflake", "change": 4500.0, "note": "Higher compute from usage growth"},
            {"account": "6500", "vendor": "Legal LLP", "change": 12000.0, "note": "Contract review for Globex deal"},
        ]
    },
    "intercompany_transactions": [
        {"id": "IC-76", "period": "2026-11", "from_entity": "US01", "to_entity": "UK01", "amount": 23500.0,
         "description": "Shared services recharge Q4", "recorded_by": ["US01", "UK01"]},
        {"id": "IC-77", "period": "2026-11", "from_entity": "US01", "to_entity": "UK01", "amount": 1500.0,
         "description": "Legal fees recharge", "recorded_by": ["US01"], "expense_account": "6500"},
    ],
    "recurring_schedules": [
        {"id": "SCH-1", "name": "Prepaid insurance amortization", "entity": "US01", "amount": 2500.0, "prior_amount": 2500.0,
         "debit": "6600", "credit": "1200", "support_ref": "insurance_policy_2026.pdf", "new": False},
        {"id": "SCH-2", "name": "Payroll accrual (5 days)", "entity": "US01", "amount": 48000.0, "prior_amount": 41000.0,
         "debit": "6000", "credit": "2100", "support_ref": "payroll_register_2026-11.xlsx", "new": False},
        {"id": "SCH-3", "name": "Commission amortization (ASC 340-40)", "entity": "US01", "amount": 6200.0, "prior_amount": 6000.0,
         "debit": "6300", "credit": "1200", "support_ref": None, "new": False},
        {"id": "SCH-4", "name": "Prepaid software amortization", "entity": "US01", "amount": 1800.0, "prior_amount": None,
         "debit": "6100", "credit": "1200", "support_ref": "snowflake_order_form.pdf", "new": True},
    ],
    "close_checklist": [
        {"id": "T1", "task": "Bank reconciliations", "owner": "Priya", "due_day": 2, "status": "done", "depends_on": []},
        {"id": "T2", "task": "AR subledger tie-out", "owner": "Sam", "due_day": 3, "status": "open", "depends_on": ["T1"]},
        {"id": "T3", "task": "Billing period closed", "owner": "Sam", "due_day": 1, "status": "open", "depends_on": [], "system_check": "billing_period_closed"},
        {"id": "T4", "task": "Accruals posted", "owner": "Sam", "due_day": 3, "status": "done", "depends_on": []},
        {"id": "T5", "task": "Revenue schedules reviewed", "owner": "Lee", "due_day": 4, "status": "open", "depends_on": ["T3"]},
        {"id": "T6", "task": "Intercompany reconciliation", "owner": "Lee", "due_day": 4, "status": "done", "depends_on": []},
        {"id": "T7", "task": "Flux review", "owner": "Controller", "due_day": 6, "status": "open", "depends_on": ["T2", "T5"]},
        {"id": "T8", "task": "Board pack", "owner": "CFO", "due_day": 8, "status": "open", "depends_on": ["T7"]},
    ],
    "system_status": {"billing_period_closed": False, "bank_feeds_current": True, "payroll_posted": True},
    "accruals": [
        {"id": "ACC-OCT-1", "period": "2026-10", "entity": "US01", "vendor": "WeWork", "account": "6200", "amount": 9000.0},
    ],
    "journal_entries": [],
}

# ---------------------------------------------------------------- Procure-to-pay (Jobscope / Ramp)
p2p = {
    "items": [
        {"id": "ITM-100", "name": "Steel plate 10mm", "on_hold": False},
        {"id": "ITM-200", "name": "Hydraulic valve", "on_hold": False},
        {"id": "ITM-300", "name": "Control board", "on_hold": False},
        {"id": "ITM-400", "name": "Gasket kit", "on_hold": True},
    ],
    "vendors": [
        {"id": "V-01", "name": "Midwest Steel", "approved": True, "tin": "11-1111111", "bank": {"account_last4": "4410"}},
        {"id": "V-02", "name": "Great Lakes Metals", "approved": True, "tin": "22-2222222", "bank": {"account_last4": "8812"}},
        {"id": "V-03", "name": "FlowTech Valves", "approved": True, "tin": "33-3333333", "bank": {"account_last4": "0921"}, "email_domain": "flowtech.example"},
        {"id": "V-04", "name": "CircuitWorks", "approved": True, "tin": "44-4444444", "bank": {"account_last4": "5530"}},
        {"id": "V-05", "name": "Unvetted Boards Co", "approved": False, "tin": "55-5555555", "bank": {}},
        {"id": "V-06", "name": "Datadog", "approved": True, "tin": "66-6666666", "bank": {"account_last4": "1200"}},
        {"id": "V-07", "name": "Legal LLP", "approved": True, "tin": "77-7777777", "bank": {"account_last4": "3300"}},
    ],
    "vendor_items": [
        {"item_id": "ITM-100", "vendor_id": "V-01", "price": 52.0, "lead_time_days": 10, "on_time_rate": 0.95},
        {"item_id": "ITM-100", "vendor_id": "V-02", "price": 49.5, "lead_time_days": 21, "on_time_rate": 0.82},
        {"item_id": "ITM-200", "vendor_id": "V-03", "price": 310.0, "lead_time_days": 14, "on_time_rate": 0.90},
        {"item_id": "ITM-300", "vendor_id": "V-05", "price": 120.0, "lead_time_days": 7, "on_time_rate": 0.70},
        {"item_id": "ITM-400", "vendor_id": "V-02", "price": 8.0, "lead_time_days": 5, "on_time_rate": 0.90},
    ],
    "last_prices": {"ITM-100": 51.0, "ITM-200": 280.0, "ITM-300": 118.0},
    "planned_orders": [
        {"id": "PL-1", "item_id": "ITM-100", "qty": 200, "need_date": "2026-12-20", "job": "J-4410"},
        {"id": "PL-2", "item_id": "ITM-100", "qty": 150, "need_date": "2026-12-22", "job": "J-4412"},
        {"id": "PL-3", "item_id": "ITM-200", "qty": 10, "need_date": "2026-12-15", "job": "J-4410"},
        {"id": "PL-4", "item_id": "ITM-300", "qty": 50, "need_date": "2027-01-10", "job": "J-4415"},
        {"id": "PL-5", "item_id": "ITM-400", "qty": 100, "need_date": "2026-12-30", "job": "J-4415"},
    ],
    "po_drafts": [],
    "purchase_orders": [
        {"id": "PO-9001", "vendor_id": "V-01", "entity": "US01", "lines": [{"line": 1, "item": "ITM-100", "qty": 300, "unit_price": 52.0, "account": "5100", "department": "OPS"}]},
        {"id": "PO-9002", "vendor_id": "V-03", "entity": "US01", "lines": [{"line": 1, "item": "ITM-200", "qty": 10, "unit_price": 300.0, "account": "5100", "department": "OPS"}]},
        {"id": "PO-9003", "vendor_id": "V-06", "entity": "US01", "lines": [{"line": 1, "item": "Monitoring subscription", "qty": 1, "unit_price": 4000.0, "account": "6100", "department": "ENG"}]},
    ],
    "receipts": [
        {"po_id": "PO-9001", "line": 1, "qty": 300, "date": "2026-11-25"},
        {"po_id": "PO-9002", "line": 1, "qty": 8, "date": "2026-11-28"},
        {"po_id": "PO-9003", "line": 1, "qty": 1, "date": "2026-11-30"},
    ],
    "bills": [
        {"id": "B-01", "vendor_id": "V-01", "vendor_invoice": "MS-5521", "po_id": "PO-9001", "date": "2026-12-02", "status": "received",
         "lines": [{"line": 1, "qty": 300, "unit_price": 52.0}]},
        {"id": "B-02", "vendor_id": "V-03", "vendor_invoice": "FT-889", "po_id": "PO-9002", "date": "2026-12-02", "status": "received",
         "lines": [{"line": 1, "qty": 10, "unit_price": 300.0}]},
        {"id": "B-03", "vendor_id": "V-06", "vendor_invoice": "DD-1201", "po_id": "PO-9003", "date": "2026-12-03", "status": "received",
         "lines": [{"line": 1, "qty": 1, "unit_price": 4150.0}]},
        {"id": "B-04", "vendor_id": "V-01", "vendor_invoice": "MS-5521", "po_id": "PO-9001", "date": "2026-12-04", "status": "received",
         "lines": [{"line": 1, "qty": 300, "unit_price": 52.0}]},
        {"id": "B-05", "vendor_id": "V-07", "vendor_invoice": "LL-2026-118", "po_id": None, "date": "2026-12-04", "status": "received",
         "lines": [{"line": 1, "qty": 1, "unit_price": 8000.0}]},
    ],
    "vendor_requests": [
        {"id": "VR-1", "type": "new", "name": "Precision Tooling Inc", "tin": "12-3456789", "documents": ["W-9", "bank_letter"],
         "bank": {"account_last4": "7781"}, "requested_by": "ops@acme.example"},
        {"id": "VR-2", "type": "new", "name": "Summit Logistics LLC", "tin": "98-7654321", "documents": ["W-9", "bank_letter"],
         "bank": {"account_last4": "2290"}, "requested_by": "ops@acme.example"},
        {"id": "VR-3", "type": "new", "name": "Midwest Steel Co.", "tin": "11-1111112", "documents": ["W-9", "bank_letter"],
         "bank": {"account_last4": "4419"}, "requested_by": "buyer@acme.example"},
        {"id": "VR-4", "type": "bank_change", "vendor_id": "V-03", "name": "FlowTech Valves", "documents": ["bank_letter"],
         "bank": {"account_last4": "6602"}, "requested_by": "accounts@flowtech-valves.example", "channel": "email"},
        {"id": "VR-5", "type": "new", "name": "Rapid Fasteners", "tin": "31-4159265", "documents": ["bank_letter"],
         "bank": {"account_last4": "1010"}, "requested_by": "buyer@acme.example"},
    ],
    "tin_registry": {"12-3456789": "Precision Tooling Inc", "98-7654321": "Summit Freight LLC",
                     "11-1111112": "Midwest Steel Co.", "31-4159265": "Rapid Fasteners"},
    "vendor_spend_history": [
        {"vendor": "AWS", "account": "5000", "department": "ENG", "entity": "US01", "monthly": {"2026-08": 41000.0, "2026-09": 43000.0, "2026-10": 42000.0}, "billed_current_period": False, "pattern": "recurring"},
        {"vendor": "WeWork", "account": "6200", "department": "G&A", "entity": "US01", "monthly": {"2026-08": 9000.0, "2026-09": 9000.0, "2026-10": 9000.0}, "billed_current_period": True, "pattern": "recurring"},
        {"vendor": "Legal LLP", "account": "6500", "department": "G&A", "entity": "US01", "monthly": {"2026-08": 0.0, "2026-09": 12000.0, "2026-10": 3000.0}, "billed_current_period": False, "pattern": "irregular"},
    ],
}

# ---------------------------------------------------------------- Agents 16-18 (board deck, multi-ERP, payroll)
ledger["account_names"].update({
    "1310": "Due from DE01", "2150": "Payroll liabilities (clearing)", "2160": "Accrued PTO", "2170": "Accrued bonus",
    "2310": "Due to US01", "6010": "Payroll taxes", "6050": "Bonus expense",
})
# Planted: 8,700 left in payroll clearing (off-cycle bonus run posted, cash payment not recorded);
# PTO liability below the register; due from DE01 of 10,000 against 12,000 in DE01's NetSuite books.
ledger["balances"]["US01"]["2026-11"].update({"2150": 8700.0, "2160": 30000.0, "2170": 40000.0, "1310": 10000.0})

payroll = {
    "provider": "rippling",
    "departments": ["ENG", "G&A", "SALES", "RevOps"],          # RevOps is new and not mapped in Rillet yet
    "employees": [
        {"id": "E-01", "name": "Avery Chen", "entity": "US01", "department": "ENG", "annual_salary": 180000.0, "status": "active", "start_date": "2024-03-01", "pto_hours": 96.0, "bonus_plan": "STD"},
        {"id": "E-02", "name": "Blake Rivera", "entity": "US01", "department": "ENG", "annual_salary": 165000.0, "status": "active", "start_date": "2025-01-15", "pto_hours": 120.0, "bonus_plan": "STD"},
        {"id": "E-03", "name": "Casey Morgan", "entity": "US01", "department": "SALES", "annual_salary": 140000.0, "status": "active", "start_date": "2025-06-01", "pto_hours": 64.0, "bonus_plan": None},
        {"id": "E-04", "name": "Devon Patel", "entity": "US01", "department": "G&A", "annual_salary": 150000.0, "status": "active", "start_date": "2023-09-01", "pto_hours": 110.0, "bonus_plan": "EXEC"},
        {"id": "E-05", "name": "Emery Brooks", "entity": "US01", "department": "RevOps", "annual_salary": 120000.0, "status": "active", "start_date": "2026-11-02", "pto_hours": 8.0, "bonus_plan": None},
        {"id": "E-06", "name": "Finley Ward", "entity": "US01", "department": "SALES", "annual_salary": 130000.0, "status": "terminated", "start_date": "2024-02-01", "termination_date": "2026-11-06", "pto_hours": 0.0, "bonus_plan": None},
        {"id": "E-07", "name": "Harper Lewis", "entity": "UK01", "department": "G&A", "annual_salary": 144000.0, "status": "active", "start_date": "2025-04-01", "pto_hours": 40.0, "bonus_plan": None},
    ],
    "bonus_plans": {"STD": {"target_pct": 10, "attainment_pct": 100}, "EXEC": {"target_pct": 25, "attainment_pct": 80}},
    "pay_runs": [
        {"id": "PR-US-21", "entity": "US01", "type": "regular", "status": "finalized", "period_start": "2026-10-26", "period_end": "2026-11-08",
         "pay_date": "2026-11-13", "gross": 34000.0, "employer_taxes": 2600.0, "net": 24500.0,
         "lines": [{"employee_id": "E-01", "gross": 6923.08}, {"employee_id": "E-02", "gross": 6346.15}, {"employee_id": "E-03", "gross": 5384.62},
                   {"employee_id": "E-04", "gross": 5769.23}, {"employee_id": "E-05", "gross": 2769.23}, {"employee_id": "E-06", "gross": 6807.69}]},
        {"id": "PR-US-22", "entity": "US01", "type": "regular", "status": "finalized", "period_start": "2026-11-09", "period_end": "2026-11-22",
         "pay_date": "2026-11-27", "gross": 32100.0, "employer_taxes": 2450.0, "net": 23100.0,
         "lines": [{"employee_id": "E-01", "gross": 6923.08}, {"employee_id": "E-02", "gross": 6346.15}, {"employee_id": "E-03", "gross": 5384.62},
                   {"employee_id": "E-04", "gross": 5769.23}, {"employee_id": "E-05", "gross": 4615.38}, {"employee_id": "E-06", "gross": 3061.54}]},
        {"id": "PR-US-23", "entity": "US01", "type": "off_cycle", "status": "finalized", "period_start": "2026-11-01", "period_end": "2026-11-30",
         "pay_date": "2026-11-25", "gross": 12000.0, "employer_taxes": 900.0, "net": 8700.0,
         "lines": [{"employee_id": "E-03", "gross": 12000.0}]},
        {"id": "PR-UK-11", "entity": "UK01", "type": "regular", "status": "finalized", "period_start": "2026-11-01", "period_end": "2026-11-30",
         "pay_date": "2026-11-27", "gross": 12000.0, "employer_taxes": 1650.0, "net": 8400.0,
         "lines": [{"employee_id": "E-07", "gross": 12000.0}]},
    ],
}

external_ledgers = {
    # Entities still on another ERP (acquisitions not yet migrated to Rillet). Trial balances are
    # period activity in local currency, debits positive and credits negative, as exported.
    "sources": [
        {"entity": "DE01", "system": "netsuite", "currency": "EUR", "name": "Acme GmbH (acquired 2026)"},
        {"entity": "CA01", "system": "quickbooks", "currency": "CAD", "name": "Acme Canada Inc."},
    ],
    "trial_balances": {
        "DE01": {"2026-11": {"40000": -50000.0, "50000": 8000.0, "60100": 25000.0, "60200": 4000.0, "10000": 25000.0, "21000": -12000.0}},
        "CA01": {"2026-11": {"Sales": -20000.0, "Payroll": 9000.0, "Rent": 2000.0, "Merchant fees": 1000.0, "Bank": 8000.0}},
    },
    "account_names": {
        "DE01": {"40000": "Umsatzerloese", "50000": "Hosting", "60100": "Gehaelter", "60200": "Miete", "10000": "Bank", "21000": "Verbindlichkeiten US01"},
        "CA01": {},
    },
}

files = {"crm": crm, "billing": billing, "usage_feed": usage_feed, "bank": bank, "ledger": ledger, "p2p": p2p,
         "payroll": payroll, "external_ledgers": external_ledgers}
for name, data in files.items():
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
for name, text in contracts.items():
    (OUT / "contracts" / name).write_text(text)
print(f"Wrote {len(files)} data files and {len(contracts)} contracts to {OUT}")
