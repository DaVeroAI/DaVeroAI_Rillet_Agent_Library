"""Agent 4 · Cash application matcher (order-to-cash)."""
import re

from ..core.agent import Agent, AgentCard

SCHEMA = {
    "type": "object",
    "properties": {"allocations": {"type": "array", "items": {"type": "object", "properties": {
        "invoice_id": {"type": "string"}, "amount": {"type": "number"}}, "required": ["invoice_id", "amount"]}}},
    "required": ["allocations"],
}


def parse_remittance(text: str) -> dict:
    allocs = [{"invoice_id": m.group(1), "amount": float(m.group(2).replace(",", ""))}
              for m in re.finditer(r"(INV-\d+)\s*\(\s*\$?([\d,]+\.\d{2})\s*\)", text)]
    return {"allocations": allocs}


class CashApplicationAgent(Agent):
    card = AgentCard(
        id=4, name="Cash application matcher", family="Order-to-cash",
        purpose="Apply every customer receipt to the right invoice, fast",
        trigger="Daily bank feed or lockbox file",
        reads="Bank receipts, remittance emails, open invoices", writes="Payment applications in billing; bank fee entries in Rillet",
        steps=["Read remittance details from the bank memo and emails (Claude reads free-text remittances)",
               "Match on invoice number, amount and payer", "Propose splits, short pays and bank fees",
               "Apply confident matches within limits", "Queue the rest with reasons"],
        approver="AR specialist", default_tier=1,
        exceptions=["Unidentified payer", "Short or over payment", "Invoice already paid", "Remittance does not add up"],
        evidence="Match log with confidence and rule used, unapplied cash report, entries in Rillet",
        kpis=["Auto-match rate", "Unapplied cash at period end", "Days to apply"],
        builds_on="Rillet bank feeds and Aura AI; billing platform payment application",
        discovery_questions=["Receipts per month?", "How do customers send remittance details?",
                             "How much cash sits unapplied at month end?"],
        auto_actions={"apply_payment"},
    )

    def execute(self):
        fee_tol = float(self.setting("bank_fee_tolerance", 50))
        open_inv = {i["id"]: i for i in self.billing.invoices("open")}
        names = {c["id"]: c["name"].upper() for c in self.billing.customers()}
        done = {p["receipt_id"] for p in self.billing.payments()}
        bal = lambda i: round(i["total"] - i.get("amount_paid", 0), 2)
        matched = unapplied = 0.0
        for r in self.bank.receipts():
            if r["id"] in done:
                continue
            refs = re.findall(r"INV-\d+", r.get("memo", ""))
            remit = self.bank.remittance(r["id"])
            if remit:
                a = self.llm.extract("List each invoice this payment covers and the amount paid against it.", remit,
                                     SCHEMA, lambda: parse_remittance(remit), "record_remittance")["allocations"]
                total = round(sum(x["amount"] for x in a), 2)
                if abs(total - r["amount"]) > 0.005:
                    self.flag("remittance_mismatch", f"Remittance lists {total:,.2f} but receipt is {r['amount']:,.2f}", r["id"])
                    unapplied += r["amount"]
                    continue
                for x in a:
                    inv = open_inv.get(x["invoice_id"])
                    if not inv or x["amount"] > bal(inv) + 0.005:
                        self.flag("invoice_not_open", f"{x['invoice_id']} is not open for {x['amount']:,.2f}", r["id"])
                        continue
                    self.propose("billing", "apply_payment", {"invoice_id": inv["id"], "amount": x["amount"], "receipt_id": r["id"]},
                                 f"{r['payer']}: per remittance advice", confidence=0.95, amount=x["amount"], ref=f"{r['id']}>{inv['id']}")
                    matched += x["amount"]
                continue
            if len(refs) == 1 and refs[0] in open_inv:
                inv = open_inv[refs[0]]
                diff = round(bal(inv) - r["amount"], 2)
                payer_ok = names.get(inv["customer_id"], "") in r["payer"].upper() or r["payer"].upper() in names.get(inv["customer_id"], "")
                if diff == 0 and payer_ok:
                    self.propose("billing", "apply_payment", {"invoice_id": inv["id"], "amount": r["amount"], "receipt_id": r["id"]},
                                 "Exact match: invoice number, amount and payer", confidence=0.99, amount=r["amount"], ref=f"{r['id']}>{inv['id']}")
                elif 0 < diff <= fee_tol:
                    self.flag("short_pay_fee", f"{inv['id']} short by {diff:,.2f}, within bank fee tolerance {fee_tol:,.0f}", r["id"], "info")
                    self.propose("billing", "apply_payment",
                                 {"invoice_id": inv["id"], "amount": r["amount"], "receipt_id": r["id"], "fee_writeoff": diff},
                                 f"Apply and write off {diff:,.2f} as bank fee", confidence=0.9, amount=r["amount"], ref=f"{r['id']}>{inv['id']}")
                    self.propose("ledger", "post_journal_entry", {
                        "entity": r["entity"], "date": r["date"], "memo": f"Bank fee on {r['id']} for {inv['id']}",
                        "lines": [{"account": "6400", "debit": diff, "credit": 0}, {"account": "1100", "debit": 0, "credit": diff}],
                        "support": {"receipt": r["id"], "invoice": inv["id"]}, "source": "agent-4"},
                        "Bank fee write-off", confidence=0.9, amount=diff, ref=r["id"])
                else:
                    self.flag("payment_difference", f"{inv['id']} balance {bal(inv):,.2f}, received {r['amount']:,.2f}", r["id"])
                    unapplied += r["amount"]
                    continue
                matched += r["amount"]
                continue
            # No reference: try payer name plus a single open invoice with the same balance
            cands = [i for i in open_inv.values() if names.get(i["customer_id"], "#") in r["payer"].upper() and bal(i) == r["amount"]]
            if len(cands) == 1:
                inv = cands[0]
                self.propose("billing", "apply_payment", {"invoice_id": inv["id"], "amount": r["amount"], "receipt_id": r["id"]},
                             "Matched on payer and amount (no invoice reference)", confidence=0.85, amount=r["amount"], ref=f"{r['id']}>{inv['id']}")
                matched += r["amount"]
            else:
                self.flag("unidentified_payer", f"{r['payer']} paid {r['amount']:,.2f} with no usable reference", r["id"], "block")
                unapplied += r["amount"]
        self.report = {"cash_matched": round(matched, 2), "cash_unapplied": round(unapplied, 2)}
