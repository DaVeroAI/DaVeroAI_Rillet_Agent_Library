"""Real platform adapters: skeletons to be completed per client engagement.

Each class implements an interface from base.py. Fill in the methods with the platform's API
(or its MCP server / native integration), using the client's sandbox credentials first.
API endpoints are deliberately not guessed here: confirm them from each platform's partner
documentation during the Discover phase.

Credentials come from environment variables or a secrets manager, never from config files.
Scope each credential to the actions on the agent cards that use it (least privilege).
"""
from __future__ import annotations

from .base import BillingAdapter, LedgerAdapter, P2PAdapter


class _NotConnected:
    platform = "unconnected"

    def _todo(self, method: str):
        raise NotImplementedError(
            f"{type(self).__name__}.{method} is not connected yet. Map it to the {self.platform} API "
            f"during discovery, then run the agent's replay tests against the client's sandbox."
        )


class RilletLedger(_NotConnected, LedgerAdapter):
    """General ledger, close and reporting. Extends Rillet's native Aura AI rather than duplicating it."""
    platform = "Rillet"

    def post_journal_entry(self, entity, date, lines, memo, support=None, source=""):
        self._todo("post_journal_entry")

    def balances(self, entity, period):
        self._todo("balances")

    def trial_balance(self, entity, period):
        self._todo("trial_balance")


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
