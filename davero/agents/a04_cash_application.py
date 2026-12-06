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
        reads="Bank receipts, remittance emails, open invoices", writes="Receipt matches in billing (Rillet cash matching when Rillet bills); bank fee entries",
        steps=["Read remittance details from the bank memo and emails (Claude reads free-text remittances)",
               "Match on invoice number, amount and payer", "Propose splits, short pays and bank fees",
               "Apply confident matches within limits", "Queue the rest with reasons"],
        approver="AR specialist", default_tier=1,
        exceptions=["Unidentified payer", "Short or over payment", "Invoice already paid", "Remittance does not add up"],
        evidence="Match log with confidence and rule used, unapplied cash report, entries in Rillet",
        kpis=["Auto-match rate", "Unapplied cash at period end", "Days to apply"],
        builds_on="Rillet bank feeds and cash matching; billing platform payment application",
        discovery_questions=["Receipts per month?", "How do customers send remittance details?",
                             "How much cash sits unapplied at month end?"],
        auto_actions={"apply_receipt"},
    )

    def execute(self):
        fee_tol = float(self.setting("bank_fee_tolerance", 50))
        open_inv = {}
        for i in self.billing.invoices("open"):
            open_inv[i["id"]] = i
            open_inv.setdefault(i.get("number") or i["id"], i)   # memos and remittances quote invoice numbers
        names = {c["id"]: c["name"].upper() for c in self.billing.customers()}
        done = {p["receipt_id"] for p in self.billing.payments()}
        bal = lambda i: round(i["total"] - i.get("amount_paid", 0), 2)
        matched = unapplied = 0.0
        for r in self.bank.receipts():
            if r["id"] in done:
                continue
            refs = re.findall(r"INV-\d+", r.get("memo", "").upper())
            remit = self.bank.remittance(r["id"])
            if remit:
                a = self.llm.extract("List each invoice this payment covers and the amount paid against it.", remit,
                                     SCHEMA, lambda: parse_remittance(remit), "record_remittance")["allocations"]
                total = round(sum(x["amount"] for x in a), 2)
                if abs(total - r["amount"]) > 0.005:
                    self.flag("remittance_mismatch", f"Remittance lists {total:,.2f} but receipt is {r['amount']:,.2f}", r["id"])
                    unapplied += r["amount"]
                    continue
                allocs = []
                for x in a:
                    inv = open_inv.get(x["invoice_id"])
                    if not inv or x["amount"] > bal(inv) + 0.005:
                        self.flag("invoice_not_open", f"{x['invoice_id']} is not open for {x['amount']:,.2f}", r["id"])
                        continue
                    allocs.append({"invoice_id": inv["id"], "amount": x["amount"]})
                if allocs:
                    applied = round(sum(x["amount"] for x in allocs), 2)
                    self.propose("billing", "apply_receipt", {"receipt_id": r["id"], "allocations": allocs},
                                 f"{r['payer']}: per remittance advice across {', '.join(x['invoice_id'] for x in allocs)}",
                                 confidence=0.95, amount=applied, ref=r["id"])
                    matched += applied
                continue
            if len(refs) == 1 and refs[0] in open_inv:
                inv = open_inv[refs[0]]
                diff = round(bal(inv) - r["amount"], 2)
                payer_ok = names.get(inv["customer_id"], "") in r["payer"].upper() or r["payer"].upper() in names.get(inv["customer_id"], "")
                if diff == 0 and payer_ok:
                    self.propose("billing", "apply_receipt", {"receipt_id": r["id"], "allocations": [{"invoice_id": inv["id"], "amount": r["amount"]}]},
                                 f"Exact match to {inv['id']}: invoice number, amount and payer", confidence=0.99, amount=r["amount"], ref=r["id"])
                elif 0 < diff <= fee_tol:
                    self.flag("short_pay_fee", f"{inv['id']} short by {diff:,.2f}, within bank fee tolerance {fee_tol:,.0f}", r["id"], "info")
                    self.propose("billing", "apply_receipt",
                                 {"receipt_id": r["id"], "allocations": [{"invoice_id": inv["id"], "amount": r["amount"]}], "fee_writeoff": diff},
                                 f"Apply to {inv['id']} and write off {diff:,.2f} as bank fee", confidence=0.9, amount=r["amount"], ref=r["id"])
                    if not self.billing.books_bank_fees:
                        self.propose("ledger", "post_journal_entry", {
                            "entity": r["entity"], "date": r["date"], "memo": f"Bank fee on {r['id']} for {inv['id']}",
                            "lines": [{"account": "6400", "debit": diff, "credit": 0}, {"account": "1100", "debit": 0, "credit": diff}],
                            "support": {"receipt": r["id"], "invoice": inv["id"]}, "source": "agent-4"},
                            "Bank fee write-off", confidence=0.9, amount=diff, ref=r["id"] + "-fee")
                else:
                    self.flag("payment_difference", f"{inv['id']} balance {bal(inv):,.2f}, received {r['amount']:,.2f}", r["id"])
                    unapplied += r["amount"]
                    continue
                matched += r["amount"]
                continue
            # No reference: try payer name plus a single open invoice with the same balance
            cands = [i for i in {v["id"]: v for v in open_inv.values()}.values() if names.get(i["customer_id"], "#") in r["payer"].upper() and bal(i) == r["amount"]]
            if len(cands) == 1:
                inv = cands[0]
                self.propose("billing", "apply_receipt", {"receipt_id": r["id"], "allocations": [{"invoice_id": inv["id"], "amount": r["amount"]}]},
                             f"Matched to {inv['id']} on payer and amount (no invoice reference)", confidence=0.85, amount=r["amount"], ref=r["id"])
                matched += r["amount"]
            else:
                self.flag("unidentified_payer", f"{r['payer']} paid {r['amount']:,.2f} with no usable reference", r["id"], "block")
                unapplied += r["amount"]
        self.report = {"cash_matched": round(matched, 2), "cash_unapplied": round(unapplied, 2)}
