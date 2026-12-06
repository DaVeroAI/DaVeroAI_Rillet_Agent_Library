"""Agent 5 · Collections and promise-to-pay (order-to-cash)."""
from ..core.agent import Agent, AgentCard
from ..core.util import days_between


class CollectionsAgent(Agent):
    card = AgentCard(
        id=5, name="Collections and promise-to-pay", family="Order-to-cash",
        purpose="Collect overdue cash with less chasing and fewer upset customers",
        trigger="Daily ageing refresh",
        reads="Open invoices, promises to pay, customer tags, account owners",
        writes="Draft collection emails; escalations to account owners in Slack",
        steps=["Rank overdue accounts by amount and age", "Skip accounts policy says not to contact",
               "Check promises to pay", "Draft outreach in the right tone (Claude drafts)", "Escalate to the account owner"],
        approver="Collector", default_tier=1,
        exceptions=["Disputed invoice", "Strategic account", "Broken promise to pay", "Over 60 days past due"],
        evidence="Drafted and sent messages, promise log, escalation log",
        kpis=["Days sales outstanding", "Past due over 60 days", "Promises kept"],
        builds_on="Maxio Collections agent, Tabs collections, Zenskar dunning",
        discovery_questions=["Who collects today, and how much time does it take?",
                             "Which accounts should never get automated reminders?"],
    )

    def execute(self):
        never = set(self.setting("never_contact_tags", ["strategic", "disputed"]))
        cust = {c["id"]: c for c in self.billing.customers()}
        broken = {p["invoice_id"] for p in self.billing.promises() if p["promise_date"] < self.as_of and p.get("kept") is not True}
        by_cust: dict = {}
        for inv in self.billing.invoices("open"):
            bal = round(inv["total"] - inv.get("amount_paid", 0), 2)
            days = days_between(inv["due_date"], self.as_of)
            if days <= 0 or bal <= 0:
                continue
            by_cust.setdefault(inv["customer_id"], []).append({**inv, "balance": bal, "days": days})
        ranked = sorted(by_cust.items(), key=lambda kv: -sum(i["balance"] * (1 + i["days"] / 30) for i in kv[1]))
        total_due = drafted = 0
        channel = self.setting("slack_collections_channel", "#collections")
        for cid, invs in ranked:
            c = cust[cid]
            total = round(sum(i["balance"] for i in invs), 2)
            worst = max(i["days"] for i in invs)
            total_due += total
            ids = ", ".join(i["id"] for i in invs)
            tags = set(c.get("tags", []))
            if tags & never:
                tag = sorted(tags & never)[0]
                self.flag(f"{tag}_account", f"{c['name']}: {total:,.2f} overdue ({ids}); no automated contact, routed to {c['owner']}", cid)
                self.propose("comms", "notify", {"channel": f"@{c['owner']}", "text": f"{c['name']} has {total:,.2f} overdue up to {worst} days ({ids}). Tagged {tag}: please handle personally."},
                             f"Escalate {tag} account to owner", ref=cid)
                continue
            if "reliable_late_payer" in tags and worst <= 30:
                self.flag("reliable_late_payer", f"{c['name']}: {worst} days late, usually pays; no reminder yet", cid, "info")
                continue
            promise_broken = [i["id"] for i in invs if i["id"] in broken]
            if promise_broken:
                self.flag("broken_promise", f"{c['name']}: promise to pay {', '.join(promise_broken)} was not kept", cid)
            stage = "final notice" if worst > 60 else "firm reminder" if worst > 30 or promise_broken else "friendly reminder"
            facts = {"customer": c["name"], "invoices": [{"id": i["id"], "balance": i["balance"], "days_past_due": i["days"]} for i in invs],
                     "total": total, "stage": stage, "broken_promise": promise_broken}

            def template(c=c, invs=invs, total=total, stage=stage, promise_broken=promise_broken):
                lines = "\n".join(f"  - {i['id']}: ${i['balance']:,.2f}, {i['days']} days past due" for i in invs)
                opener = {"friendly reminder": "A quick reminder that the following invoices are now past due:",
                          "firm reminder": "Our records show the following invoices remain unpaid:",
                          "final notice": "Despite earlier reminders, the following invoices remain unpaid:"}[stage]
                extra = f"\nWe had expected payment of {', '.join(promise_broken)} by the date your team gave us. " if promise_broken else ""
                return (f"Hello {c['name']} accounts payable team,\n\n{opener}\n{lines}\n\nTotal due: ${total:,.2f}.{extra}\n"
                        "Could you confirm a payment date by reply? If anything is in dispute, let us know and we will look at it straight away.\n\n"
                        "Thank you,\nAccounts Receivable")
            body = self.llm.write(f"Draft a short, courteous {stage} collections email. Use only the facts given.", facts, template)
            self.propose("comms", "send_email", {"to": c["email"], "subject": f"Past due invoices: {ids}", "body": body, "ref": cid},
                         f"{stage.capitalize()} to {c['name']} for {total:,.2f}", confidence=0.9, amount=total, ref=cid)
            drafted += 1
            if worst > 60:
                self.propose("comms", "notify", {"channel": channel, "text": f"{c['name']}: {total:,.2f} over 60 days. Owner {c['owner']}."},
                             "Escalation over 60 days", ref=cid)
        self.report = {"overdue_customers": len(ranked), "overdue_total": round(total_due, 2), "emails_drafted": drafted}
