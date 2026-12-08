"""Adapter interfaces: the common finance data model the agents are written against.

Agents only ever call these methods. A client engagement plugs in a real adapter for its own
platforms (Rillet for the ledger; Maxio, Tabs or Zenskar for billing; Jobscope or Ramp for
purchasing) by implementing the same methods. The mock adapters in mock.py implement them on
sample data so every agent runs end to end in the sandbox.

Records are plain dicts. Field names used by the agents are listed in each docstring.
"""
from __future__ import annotations


class CRMAdapter:
    def closed_won_deals(self) -> list[dict]:
        """deal_id, customer_name, contract_ref, lines[{sku, qty, unit_price}], start_date, term_months, billing_frequency"""
        raise NotImplementedError

    def contract_text(self, ref: str) -> str: raise NotImplementedError
    def open_pipeline(self) -> list[dict]:
        """Deals not yet closed: deal_id, customer_name, stage, lines, start_date, term_months"""
        raise NotImplementedError
    def price_book(self) -> dict: raise NotImplementedError


class BillingAdapter:
    """Maxio, Tabs, Zenskar, or Rillet itself."""
    platform: str = "billing"
    books_bank_fees: bool = False        # True when apply_receipt books short-pay fees itself
    same_system_as_ledger: bool = False  # True when billing and GL are one system (no subledger tie-out)

    def customers(self) -> list[dict]: raise NotImplementedError
    def find_customer_by_name(self, name: str) -> dict | None: raise NotImplementedError
    def subscriptions(self, customer_id: str | None = None) -> list[dict]: raise NotImplementedError
    def create_subscription(self, customer: dict, subscription: dict) -> None: raise NotImplementedError
    def usage_terms(self) -> list[dict]: raise NotImplementedError
    def credit_balance(self, customer_id: str) -> float: raise NotImplementedError
    def usage_history(self, customer_id: str) -> list[float]: raise NotImplementedError
    def load_usage(self, period: str, records: list[dict], credit_drawdowns: list[dict]) -> None: raise NotImplementedError
    def invoices(self, status: str | None = None) -> list[dict]: raise NotImplementedError
    def hold_invoice(self, invoice_id: str, reason: str) -> None: raise NotImplementedError
    def release_invoice(self, invoice_id: str) -> None: raise NotImplementedError
    def apply_payment(self, invoice_id: str, amount: float, receipt_id: str, fee_writeoff: float = 0.0) -> None: raise NotImplementedError
    def apply_receipt(self, receipt_id: str, allocations: list[dict], fee_writeoff: float = 0.0) -> None:
        """Match one receipt to invoices. allocations: [{invoice_id, amount}]"""
        raise NotImplementedError

    def payments(self) -> list[dict]: raise NotImplementedError
    def promises(self) -> list[dict]: raise NotImplementedError
    def record_promise(self, invoice_id: str, amount: float, promise_date: str, note: str = "") -> None: raise NotImplementedError
    def contract_modifications(self) -> list[dict]: raise NotImplementedError
    def revenue_schedule(self, contract_id: str) -> dict: raise NotImplementedError
    def update_revenue_schedule(self, contract_id: str, effective: str, note: str, monthly_amount: float | None = None, total_consideration: float | None = None) -> None: raise NotImplementedError
    def retry_sync(self, ref: str, note: str = "") -> None: raise NotImplementedError
    def subledger(self, entity: str) -> dict: raise NotImplementedError
    def sync_log(self) -> list[dict]: raise NotImplementedError
    def revenue_drivers(self, period: str) -> list[dict]: raise NotImplementedError
    def mrr(self, period: str) -> float: raise NotImplementedError


class LedgerAdapter:
    """Rillet."""

    def post_journal_entry(self, entity: str, date: str, lines: list[dict], memo: str, support: dict | None = None,
                           source: str = "", reversal_date: str | None = None) -> None:
        """lines: [{account, debit, credit, department?}]; reversal_date auto-reverses the entry."""
        raise NotImplementedError

    def balances(self, entity: str, period: str) -> dict: raise NotImplementedError
    def trial_balance(self, entity: str, period: str) -> dict: raise NotImplementedError
    def budget(self, entity: str, period: str) -> dict: raise NotImplementedError
    def intercompany_transactions(self, period: str) -> list[dict]: raise NotImplementedError
    def recurring_schedules(self) -> list[dict]: raise NotImplementedError
    def close_checklist(self) -> list[dict]: raise NotImplementedError
    def system_status(self) -> dict: raise NotImplementedError
    def prior_accruals(self, period: str) -> list[dict]: raise NotImplementedError
    def entities(self) -> list[str]: raise NotImplementedError
    def expense_drivers(self, period: str) -> list[dict]: raise NotImplementedError
    def account_name(self, account: str) -> str: raise NotImplementedError


class UsageFeedAdapter:
    """The client's product usage data (warehouse table, event stream or file drop)."""

    def events(self, period: str) -> list[dict]:
        """event_id, customer_id, metric, quantity, date"""
        raise NotImplementedError


class BankAdapter:
    def receipts(self) -> list[dict]: raise NotImplementedError
    def remittance(self, receipt_id: str) -> str | None: raise NotImplementedError


class P2PAdapter:
    """Jobscope (manufacturing ERP) or Ramp."""

    def items(self) -> dict: raise NotImplementedError
    def planned_orders(self) -> list[dict]: raise NotImplementedError
    def vendors(self) -> list[dict]: raise NotImplementedError
    def vendor_items(self, item_id: str) -> list[dict]: raise NotImplementedError
    def last_price(self, item_id: str) -> float | None: raise NotImplementedError
    def create_po_draft(self, vendor_id: str, lines: list[dict], reason: str) -> None: raise NotImplementedError
    def purchase_orders(self) -> list[dict]: raise NotImplementedError
    def receipts(self) -> list[dict]: raise NotImplementedError
    def bills(self) -> list[dict]: raise NotImplementedError
    def update_bill(self, bill_id: str, status: str, coding: list | None = None, note: str = "") -> None: raise NotImplementedError
    def vendor_requests(self) -> list[dict]: raise NotImplementedError
    def tin_lookup(self, tin: str) -> str | None: raise NotImplementedError
    def create_vendor_draft(self, request_id: str, vendor: dict) -> None: raise NotImplementedError
    def update_vendor_bank(self, vendor_id: str, bank: dict, callback_verified_by: str) -> None: raise NotImplementedError
    def vendor_spend_history(self) -> list[dict]: raise NotImplementedError


class PayrollAdapter:
    """Rippling, Gusto, ADP, Paylocity, Justworks or Deel (the payroll register, not the GL entries).

    On Rillet, the native payroll integration posts one journal entry per finalized run. The
    agents read the register to check that posting and to build what the integration does not:
    stub-period, bonus and PTO accruals.
    """

    def pay_runs(self, period: str) -> list[dict]:
        """Runs paid in the period: id, entity, type (regular/off_cycle), status, period_start, period_end,
        pay_date, gross, employer_taxes, net, lines[{employee_id, gross}]"""
        raise NotImplementedError

    def employees(self) -> list[dict]:
        """id, name, entity, department, annual_salary, status, start_date, termination_date?, pto_hours, bonus_plan"""
        raise NotImplementedError

    def departments(self) -> list[str]: raise NotImplementedError
    def bonus_plans(self) -> dict: raise NotImplementedError


class ExternalLedgerAdapter:
    """Entities whose books are still in another ERP (NetSuite, QuickBooks, Xero, Sage Intacct...)."""

    def sources(self) -> list[dict]:
        """entity, system, currency, name"""
        raise NotImplementedError

    def trial_balance(self, entity: str, period: str) -> dict:
        """Period activity by the source's own account code, debits positive, credits negative."""
        raise NotImplementedError

    def account_name(self, entity: str, account: str) -> str: raise NotImplementedError


class CommsAdapter:
    """Slack and email."""

    def notify(self, channel: str, text: str) -> None: raise NotImplementedError
    def send_email(self, to: str, subject: str, body: str, ref: str = "") -> None: raise NotImplementedError


class ReportingAdapter:
    def publish_pack(self, period: str, path: str, recipients: list[str]) -> None: raise NotImplementedError
