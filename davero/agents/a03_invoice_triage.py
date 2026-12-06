"""Agent 3 · Invoice exception triage (order-to-cash)."""
from ..core.agent import Agent, AgentCard
from ..core.util import pct


class InvoiceTriageAgent(Agent):
    card = AgentCard(
        id=3, name="Invoice exception triage", family="Order-to-cash",
        purpose="Catch wrong invoices before customers see them",
        trigger="Draft invoice run created in the billing platform",
        reads="Draft invoices, subscriptions, prior invoices, customer settings", writes="Hold or release flags on draft invoices",
        steps=["Check each line against the subscription price", "Compare with the customer's prior invoice",
               "Check PO numbers and tax settings", "Hold suspect invoices with a reason", "Release clean invoices"],
        approver="Billing lead", default_tier=1,
        exceptions=["Price differs from contract", "Line not on subscription", "Large change from last period",
                    "Missing PO number", "Tax rate changed"],
        evidence="Run summary, held list with reasons, release log",
        kpis=["Credit memos issued", "Invoice disputes", "Time to release the run"],
        builds_on="Billing platform invoice review screens",
        discovery_questions=["How many invoices a run?", "What share are disputed or credited today, and why?"],
        auto_actions={"release_invoice", "hold_invoice"},
    )

    def execute(self):
        limit = float(self.setting("invoice_change_pct", 25))
        cust = {c["id"]: c for c in self.billing.customers()}
        usage_skus = {sku for sku, p in self.crm.price_book().items() if p["unit"] == "usage"}
        prior = {}
        for i in self.billing.invoices():
            if i["period"] == self.period:
                prior[i["customer_id"]] = i
        held = released = 0
        for inv in self.billing.invoices("draft"):
            issues = []
            subs = self.billing.subscriptions(inv["customer_id"])
            contracted = {l["sku"]: l["unit_price"] for s in subs for l in s["lines"]}
            for line in inv["lines"]:
                if line["sku"] in usage_skus:  # usage lines are checked by agent 2
                    continue
                if line["sku"] not in contracted:
                    issues.append(f"{line['sku']} {line['qty'] * line['unit_price']:,.2f} is not on the subscription")
                elif abs(line["unit_price"] - contracted[line["sku"]]) > 0.005:
                    issues.append(f"{line['sku']} billed at {line['unit_price']:,.2f}, contract {contracted[line['sku']]:,.2f}")
            p = prior.get(inv["customer_id"])
            if p:
                ch = pct(inv["subtotal"], p["subtotal"])
                if abs(ch) > limit:
                    issues.append(f"subtotal {inv['subtotal']:,.2f} is {ch:+.0f}% vs last period")
                if inv["tax_rate"] != p["tax_rate"]:
                    issues.append(f"tax rate changed from {p['tax_rate']:.0%} to {inv['tax_rate']:.0%}")
            if cust.get(inv["customer_id"], {}).get("po_required") and not inv.get("po_number"):
                issues.append("customer requires a PO number and none is on the invoice")
            if issues:
                held += 1
                for msg in issues:
                    self.flag("invoice_issue", msg, inv["id"])
                self.propose("billing", "hold_invoice", {"invoice_id": inv["id"], "reason": "; ".join(issues)},
                             f"Hold: {issues[0]}" + (f" (+{len(issues) - 1} more)" if len(issues) > 1 else ""),
                             confidence=0.99, amount=inv["total"], ref=inv["id"])
            else:
                released += 1
                self.propose("billing", "release_invoice", {"invoice_id": inv["id"]}, "Clean: matches contract and prior period",
                             confidence=0.98, amount=inv["total"], ref=inv["id"])
        self.report = {"invoices_checked": held + released, "held": held, "clean": released}
