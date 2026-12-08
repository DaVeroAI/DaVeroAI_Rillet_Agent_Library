"""Real platform adapters: skeletons to be completed per client engagement.

Each class implements an interface from base.py. Fill in the methods with the platform's API
(or its MCP server / native integration), using the client's sandbox credentials first.
API endpoints are deliberately not guessed here: confirm them from each platform's partner
documentation during the Discover phase.

Credentials come from environment variables or a secrets manager, never from config files.
Scope each credential to the actions on the agent cards that use it (least privilege).
"""
from __future__ import annotations

from .base import BillingAdapter, ExternalLedgerAdapter, P2PAdapter, PayrollAdapter


class _NotConnected:
    platform = "unconnected"

    def _todo(self, method: str):
        raise NotImplementedError(
            f"{type(self).__name__}.{method} is not connected yet. Map it to the {self.platform} API "
            f"during discovery, then run the agent's replay tests against the client's sandbox."
        )


# Rillet is fully implemented in davero/adapters/rillet/ (ledger, billing, bank, payables, webhooks).
from .rillet import RilletLedger  # noqa: E402,F401  (kept for backwards compatibility)


class MaxioBilling(_NotConnected, BillingAdapter):
    """Billing, AR and revenue schedules. Agents 1, 5 and 13 extend Maxio's Order Processing, Collections and Close agents."""
    platform = "Maxio"

    def invoices(self, status=None):
        self._todo("invoices")


class TabsBilling(_NotConnected, BillingAdapter):
    """Contract-to-cash. Agent 1 extends the Tabs contract agent."""
    platform = "Tabs"

    def invoices(self, status=None):
        self._todo("invoices")


class ZenskarBilling(_NotConnected, BillingAdapter):
    """Order-to-cash with usage and credits. Agents can be published to Zenskar's Agents Marketplace."""
    platform = "Zenskar"

    def invoices(self, status=None):
        self._todo("invoices")


class JobscopeP2P(_NotConnected, P2PAdapter):
    """ETO/MTO manufacturing ERP. Agent 7 replaces the legacy WinForms Planned PO screens."""
    platform = "Jobscope"

    def planned_orders(self):
        self._todo("planned_orders")


class RampP2P(_NotConnected, P2PAdapter):
    """Spend, bills and vendors."""
    platform = "Ramp"

    def bills(self):
        self._todo("bills")


# ---- Payroll providers (agents 16 and 18). Rillet's native integrations post the run entries;
# these adapters read the payroll register so the agents can check and accrue around them.

class RipplingPayroll(_NotConnected, PayrollAdapter):
    """Rippling payroll register (pay runs, employees, departments). Rillet's Rippling integration posts the entries."""
    platform = "Rippling"

    def pay_runs(self, period):
        self._todo("pay_runs")


class GustoPayroll(_NotConnected, PayrollAdapter):
    """Gusto (also the pattern for Paylocity and Justworks)."""
    platform = "Gusto"

    def pay_runs(self, period):
        self._todo("pay_runs")


class DeelPayroll(_NotConnected, PayrollAdapter):
    """Deel / EOR payroll for countries without a native Rillet payroll integration."""
    platform = "Deel"

    def pay_runs(self, period):
        self._todo("pay_runs")


# ---- Other ERPs (agent 17): entities not yet migrated to Rillet.

class NetSuiteLedger(_NotConnected, ExternalLedgerAdapter):
    """NetSuite trial balance by subsidiary (SuiteQL or a saved search export)."""
    platform = "NetSuite"

    def trial_balance(self, entity, period):
        self._todo("trial_balance")


class QuickBooksLedger(_NotConnected, ExternalLedgerAdapter):
    """QuickBooks Online TrialBalance report."""
    platform = "QuickBooks Online"

    def trial_balance(self, entity, period):
        self._todo("trial_balance")


class XeroLedger(_NotConnected, ExternalLedgerAdapter):
    """Xero Reports/TrialBalance."""
    platform = "Xero"

    def trial_balance(self, entity, period):
        self._todo("trial_balance")


class IntacctLedger(_NotConnected, ExternalLedgerAdapter):
    """Sage Intacct trial balance by entity."""
    platform = "Sage Intacct"

    def trial_balance(self, entity, period):
        self._todo("trial_balance")
