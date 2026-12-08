"""Agent registry: catalog number -> agent class."""
from .a01_contract_intake import ContractIntakeAgent
from .a02_usage_reconciler import UsageReconcilerAgent
from .a03_invoice_triage import InvoiceTriageAgent
from .a04_cash_application import CashApplicationAgent
from .a05_collections import CollectionsAgent
from .a06_revenue_edge_cases import RevenueEdgeCaseAgent
from .a07_planned_po import PlannedPOAgent
from .a08_three_way_match import ThreeWayMatchAgent
from .a09_vendor_onboarding import VendorOnboardingAgent
from .a10_spend_accrual import SpendAccrualAgent
from .a11_subledger_reconciler import SubledgerReconcilerAgent
from .a12_recurring_entries import RecurringEntriesAgent
from .a13_close_readiness import CloseReadinessAgent
from .a14_flux_explainer import FluxExplainerAgent
from .a15_reporting_pack import ReportingPackAgent
from .a16_board_deck import BoardDeckAgent
from .a17_multi_erp import MultiERPAgent
from .a18_payroll_close import PayrollCloseAgent

AGENTS = {cls.card.id: cls for cls in [
    ContractIntakeAgent, UsageReconcilerAgent, InvoiceTriageAgent, CashApplicationAgent, CollectionsAgent,
    RevenueEdgeCaseAgent, PlannedPOAgent, ThreeWayMatchAgent, VendorOnboardingAgent, SpendAccrualAgent,
    SubledgerReconcilerAgent, RecurringEntriesAgent, CloseReadinessAgent, FluxExplainerAgent, ReportingPackAgent,
    BoardDeckAgent, MultiERPAgent, PayrollCloseAgent,
]}
