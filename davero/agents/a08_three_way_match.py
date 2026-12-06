"""Agent 8 · Three-way match (procure-to-pay)."""
from ..core.agent import Agent, AgentCard
from ..core.util import pct


class ThreeWayMatchAgent(Agent):
    card = AgentCard(
        id=8, name="Three-way match", family="Procure-to-pay",
        purpose="Pay only for what was ordered and received, at the agreed price",
        trigger="Vendor bill received",
        reads="Vendor bills, purchase orders, receipts", writes="Bill status and coding in Ramp or Jobscope; AP entry in Rillet",
        steps=["Check for duplicate bills", "Match bill lines to PO and receipt lines", "Apply price and quantity tolerances",
               "Code the bill from the PO (account, department, entity)", "Approve matches; hold variances for the buyer"],
        approver="AP specialist (payment release is always a person: tier 3)", default_tier=1,
        exceptions=["Duplicate bill", "No PO", "Quantity billed above received", "Price above tolerance"],
        evidence="Match result per line, variance notes, coded bill, AP entry",
        kpis=["Bills matched without touch", "Duplicate payments prevented", "Days to approve"],
        builds_on="Ramp bill pay, Jobscope purchasing, Rillet AP",
        discovery_questions=["Share of spend on POs?", "Bills per month?", "Current tolerance rules?"],
        auto_actions={"update_bill", "post_journal_entry"},
    )

    def execute(self):
        ptol = float(self.setting("price_tolerance_pct", 2))
        qtol = float(self.setting("qty_tolerance_pct", 0))
        pos = {p["id"]: p for p in self.p2p.purchase_orders()}
        received: dict = {}
        for r in self.p2p.receipts():
            received[(r["po_id"], r["line"])] = received.get((r["po_id"], r["line"]), 0) + r["qty"]
        seen: dict = {}
        stats = {"matched": 0, "held": 0}
        for b in self.p2p.bills():
            if b["status"] != "received":
                continue
            total = round(sum((l["qty"] if l.get("qty") is not None else 1) * l["unit_price"] for l in b["lines"]), 2)
            key = (b["vendor_id"], b["vendor_invoice"])
            if key in seen:
                self.flag("duplicate_bill", f"{b['id']} repeats vendor invoice {b['vendor_invoice']} already entered as {seen[key]}", b["id"], "block")
                self.propose("p2p", "update_bill", {"bill_id": b["id"], "status": "duplicate_hold", "note": f"Duplicate of {seen[key]}"},
                             "Hold duplicate bill", confidence=1.0, amount=total, ref=b["id"])
                stats["held"] += 1
                continue
            seen[key] = b["id"]
            po = pos.get(b.get("po_id") or "")
            if not po:
                self.flag("no_po", f"{b['id']} for {total:,.2f} has no purchase order; route to budget owner", b["id"])
                self.propose("p2p", "update_bill", {"bill_id": b["id"], "status": "needs_approval", "note": "No PO: budget owner approval"},
                             "Route non-PO bill", confidence=1.0, amount=total, ref=b["id"])
                stats["held"] += 1
                continue
            issues, coding = [], []
            for l in b["lines"]:
                pl = next(x for x in po["lines"] if x["line"] == l["line"])
                rec = received.get((po["id"], l["line"]), 0)
                if l.get("qty") is None:
                    # Bill line has an amount only (e.g. Rillet bills): match on value received x PO price
                    expected = rec * pl["unit_price"]
                    vv = pct(l["unit_price"], expected) if expected else 100.0
                    if vv > ptol:
                        issues.append(f"line {l['line']}: billed {l['unit_price']:,.2f} vs received value {expected:,.2f} ({vv:+.1f}%)")
                    line_amount = l["unit_price"]
                else:
                    if l["qty"] > rec * (1 + qtol / 100):
                        issues.append(f"line {l['line']}: billed {l['qty']:g}, received {rec:g}")
                    pv = pct(l["unit_price"], pl["unit_price"])
                    if pv > ptol:
                        issues.append(f"line {l['line']}: price {l['unit_price']:,.2f} vs PO {pl['unit_price']:,.2f} ({pv:+.1f}%)")
                    line_amount = l["qty"] * l["unit_price"]
                coding.append({"account": pl["account"], "department": pl["department"], "amount": round(line_amount, 2)})
            if issues:
                for msg in issues:
                    self.flag("match_variance", msg, b["id"])
                self.propose("p2p", "update_bill", {"bill_id": b["id"], "status": "variance_hold", "note": "; ".join(issues)},
                             f"Hold for buyer: {issues[0]}", confidence=1.0, amount=total, ref=b["id"])
                stats["held"] += 1
                continue
            self.propose("p2p", "update_bill", {"bill_id": b["id"], "status": "approved_for_payment", "coding": coding,
                                                 "note": "Three-way match within tolerance"},
                         "Matched to PO and receipt", confidence=1.0, amount=total, ref=b["id"])
            lines = [{"account": c["account"], "department": c["department"], "debit": c["amount"], "credit": 0} for c in coding]
            lines.append({"account": "2000", "debit": 0, "credit": total})
            self.propose("ledger", "post_journal_entry", {"entity": po["entity"], "date": b["date"], "lines": lines,
                                                           "memo": f"AP {b['id']} {b['vendor_invoice']}", "support": {"bill": b["id"], "po": po["id"]},
                                                           "source": "agent-8"},
                         "Post matched bill to AP", confidence=1.0, amount=total, ref=b["id"])
            stats["matched"] += 1
        self.report = {"bills_matched": stats["matched"], "bills_held": stats["held"]}
