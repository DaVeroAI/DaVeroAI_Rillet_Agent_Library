"""Agent 1 · Contract-to-order intake (order-to-cash)."""
import re

from ..core.agent import Agent, AgentCard

SCHEMA = {
    "type": "object",
    "properties": {
        "customer_name": {"type": "string"},
        "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "term_months": {"type": "integer"},
        "billing_frequency": {"type": "string", "enum": ["monthly", "quarterly", "annual"]},
        "payment_terms": {"type": "string"},
        "lines": {"type": "array", "items": {"type": "object", "properties": {
            "sku": {"type": "string"}, "qty": {"type": "number"}, "unit_price": {"type": "number"}},
            "required": ["sku", "qty", "unit_price"]}},
        "special_terms": {"type": "string", "description": "Any non-standard terms, or 'none'"},
    },
    "required": ["customer_name", "start_date", "term_months", "billing_frequency", "lines", "special_terms"],
}


def parse_order_form(text: str) -> dict:
    """Deterministic parser for the standard order form layout (offline fallback)."""
    def field(label):
        m = re.search(rf"^{label}:\s*(.+)$", text, re.M | re.I)
        return m.group(1).strip() if m else ""

    lines = [{"sku": m.group(1).strip(), "qty": float(m.group(2)), "unit_price": float(m.group(3).replace(",", ""))}
             for m in re.finditer(r"^Line:\s*([\w-]+)\s*\|\s*Qty:\s*([\d.]+)\s*\|\s*Unit price:\s*([\d,.]+)", text, re.M)]
    return {"customer_name": field("Customer"), "start_date": field("Start date"),
            "term_months": int(field("Term \\(months\\)") or 0), "billing_frequency": field("Billing frequency").lower(),
            "payment_terms": field("Payment terms"), "lines": lines, "special_terms": field("Special terms") or "none"}


class ContractIntakeAgent(Agent):
    card = AgentCard(
        id=1, name="Contract-to-order intake", family="Order-to-cash",
        purpose="Every signed contract becomes a correct subscription or order in billing, first time",
        trigger="Deal marked closed-won in CRM, or a signed order form arrives",
        reads="CRM deal, signed contract, price book", writes="Draft customer and subscription in Maxio, Tabs or Zenskar",
        steps=["Read the signed contract (Claude extracts the terms)", "Compare with the CRM deal and price book",
               "Check discounts against policy", "Build the draft subscription (the contract governs)",
               "Route to billing with every mismatch listed"],
        approver="Billing specialist", default_tier=1,
        exceptions=["Contract and CRM disagree", "Discount above policy", "Product not in price book",
                    "Non-standard terms", "Contract missing"],
        evidence="Draft subscription, contract-vs-CRM comparison, approver and timestamp",
        kpis=["Orders accepted without edits", "Days from signature to first invoice", "Billing errors traced to setup"],
        builds_on="Maxio Order Processing agent, Tabs contract agent, Zenskar contract model",
        discovery_questions=["How many new contracts and amendments a month?", "Where do signed contracts live?",
                             "Which terms most often cause rework?"],
    )

    def execute(self):
        price_book = self.crm.price_book()
        max_disc = float(self.setting("max_discount_pct", 20))
        done = {s.get("source_deal") for s in self.billing.subscriptions()}
        created = 0
        for deal in self.crm.closed_won_deals():
            if deal["deal_id"] in done:
                continue
            ref = deal["deal_id"]
            text = self.crm.contract_text(deal["contract_ref"]) if deal.get("contract_ref") else ""
            if not text:
                self.flag("missing_contract", f"{deal['customer_name']}: closed-won with no signed contract on file", ref, "block")
                continue
            k = self.llm.extract("Extract the commercial terms from this signed order form.", text, SCHEMA,
                                 lambda: parse_order_form(text), "record_order_form")
            before = len(self.findings)

            crm_lines = {l["sku"]: l for l in deal["lines"]}
            k_lines = {l["sku"]: l for l in k["lines"]}
            for sku in sorted(set(crm_lines) | set(k_lines)):
                if sku not in price_book:
                    self.flag("unknown_product", f"{sku} is not in the price book", ref)
                if sku not in k_lines or sku not in crm_lines:
                    where = "contract" if sku in k_lines else "CRM"
                    self.flag("line_mismatch", f"{sku} appears only in the {where}", ref)
                    continue
                kl, cl = k_lines[sku], crm_lines[sku]
                if abs(kl["unit_price"] - cl["unit_price"]) > 0.005 or kl["qty"] != cl["qty"]:
                    self.flag("contract_crm_mismatch",
                              f"{sku}: contract {kl['qty']:g} x {kl['unit_price']:,.2f} vs CRM {cl['qty']:g} x {cl['unit_price']:,.2f}", ref)
                pb = price_book.get(sku)
                if pb and pb["unit"] != "usage":
                    disc = (1 - kl["unit_price"] / pb["list_price"]) * 100
                    if disc > max_disc + 1e-9:
                        self.flag("discount_above_policy", f"{sku} discount {disc:.1f}% exceeds policy {max_disc:.0f}%", ref)
            for f in ("start_date", "term_months", "billing_frequency"):
                if str(k.get(f)) != str(deal.get(f)):
                    self.flag("contract_crm_mismatch", f"{f}: contract {k.get(f)} vs CRM {deal.get(f)}", ref)
            if k.get("special_terms", "none").strip().lower() not in ("", "none"):
                self.flag("non_standard_terms", f"Non-standard term: {k['special_terms']}", ref)

            issues = len(self.findings) - before
            customer = self.billing.find_customer_by_name(k["customer_name"]) or {
                "id": "C-" + ref.split("-")[1], "name": k["customer_name"], "entity": deal.get("entity", "US01"),
                "po_required": False, "email": "", "owner": deal.get("owner", ""), "tags": []}
            sub = {"id": "S-" + ref.split("-")[1], "customer_id": customer["id"], "lines": k["lines"],
                   "start_date": k["start_date"], "term_months": k["term_months"],
                   "billing_frequency": k["billing_frequency"], "payment_terms": k.get("payment_terms", ""),
                   "source_deal": ref, "source_contract": deal["contract_ref"]}
            recurring = sum(l["qty"] * l["unit_price"] for l in k["lines"]
                            if price_book.get(l["sku"], {}).get("unit") == "month")
            reason = (f"New subscription for {k['customer_name']} from {deal['contract_ref']}"
                      + (f"; {issues} issue(s) to review" if issues else "; contract matches CRM and policy"))
            self.propose("billing", "create_subscription", {"customer": customer, "subscription": sub}, reason,
                         confidence=0.97 if not issues else 0.6, amount=recurring, ref=ref)
            created += 1
        self.report = {"deals_processed": created}
