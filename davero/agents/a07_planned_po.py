"""Agent 7 · Planned PO agent (procure-to-pay, Jobscope)."""
from ..core.agent import Agent, AgentCard
from ..core.util import add_days, days_between, pct


class PlannedPOAgent(Agent):
    card = AgentCard(
        id=7, name="Planned PO agent", family="Procure-to-pay",
        purpose="Turn planned orders into correct, consolidated purchase orders with less buyer effort",
        trigger="MRP run completes in Jobscope",
        reads="Planned orders, item master, vendor price lists and lead times, delivery history, last prices",
        writes="Draft POs in Jobscope (never releases a PO)",
        steps=["Drop items on hold and vendors not approved", "Keep vendors whose lead time meets the need date",
               "Score vendors on price, on-time delivery and lead time", "Consolidate lines per vendor within the window",
               "Draft POs with the reason for each choice and route to the buyer"],
        approver="Buyer; purchasing manager above the value limit", default_tier=1,
        exceptions=["No approved vendor", "Lead time misses the need date", "Price above tolerance vs last paid", "Item on hold"],
        evidence="Draft POs, vendor scoring, approval log",
        kpis=["POs accepted without edits", "POs per buyer hour", "Late POs"],
        builds_on="Jobscope MRP and purchasing (replaces the legacy WinForms Planned PO screens)",
        discovery_questions=["Planned orders per MRP run?", "Which vendor rules do buyers apply from memory?"],
    )

    def execute(self):
        items = self.p2p.items()
        vendors = {v["id"]: v for v in self.p2p.vendors()}
        tol = float(self.setting("po_price_increase_pct", 5))
        window = int(self.setting("consolidation_window_days", 7))
        mgr_limit = float(self.setting("manager_limit", 10000))
        groups: dict = {}
        for pl in self.p2p.planned_orders():
            item = items[pl["item_id"]]
            if item.get("on_hold"):
                self.flag("item_on_hold", f"{pl['id']} {item['name']} is on hold; no PO drafted", pl["id"])
                continue
            options = [o for o in self.p2p.vendor_items(pl["item_id"]) if vendors.get(o["vendor_id"], {}).get("approved")]
            if not options:
                self.flag("no_approved_vendor", f"{pl['id']} {item['name']}: no approved vendor; source one before {pl['need_date']}", pl["id"], "block")
                continue
            on_time = [o for o in options if add_days(self.as_of, o["lead_time_days"]) <= pl["need_date"]]
            for o in (options if on_time else []):
                if o not in on_time:
                    self.flag("vendor_excluded_lead_time",
                              f"{pl['id']}: {vendors[o['vendor_id']]['name']} at {o['price']:,.2f} cannot deliver by {pl['need_date']} ({o['lead_time_days']} days)",
                              pl["id"], "info")
            pool = on_time or options
            best_price = min(o["price"] for o in pool)
            shortest = min(o["lead_time_days"] for o in pool)
            score = lambda o: 0.5 * best_price / o["price"] + 0.3 * o["on_time_rate"] + 0.2 * shortest / o["lead_time_days"]
            choice = max(pool, key=score)
            notes = [f"{vendors[choice['vendor_id']]['name']} scored {score(choice):.2f} (price {choice['price']:,.2f}, "
                     f"on-time {choice['on_time_rate']:.0%}, lead {choice['lead_time_days']} days)"]
            if not on_time:
                late = days_between(pl["need_date"], add_days(self.as_of, choice["lead_time_days"]))
                self.flag("lead_time_miss", f"{pl['id']}: best vendor delivers {late} days after the need date {pl['need_date']}; expedite or reschedule", pl["id"])
                notes.append(f"misses need date by {late} days")
            last = self.p2p.last_price(pl["item_id"])
            if last and pct(choice["price"], last) > tol:
                self.flag("price_above_tolerance", f"{pl['id']}: {choice['price']:,.2f} is {pct(choice['price'], last):.1f}% above last paid {last:,.2f}", pl["id"])
                notes.append("price above tolerance")
            groups.setdefault(choice["vendor_id"], []).append(
                {"planned_order": pl["id"], "item_id": pl["item_id"], "item": item["name"], "qty": pl["qty"],
                 "unit_price": choice["price"], "need_date": pl["need_date"], "job": pl["job"], "notes": "; ".join(notes)})

        drafted = 0
        for vid, lines in groups.items():
            lines.sort(key=lambda l: l["need_date"])
            batches, cur = [], [lines[0]]
            for l in lines[1:]:
                if days_between(cur[0]["need_date"], l["need_date"]) <= window:
                    cur.append(l)
                else:
                    batches.append(cur)
                    cur = [l]
            batches.append(cur)
            for b in batches:
                value = round(sum(l["qty"] * l["unit_price"] for l in b), 2)
                flagged = any("misses" in l["notes"] or "tolerance" in l["notes"] for l in b)
                reason = (f"{vendors[vid]['name']}: {len(b)} planned order(s) consolidated, {value:,.2f}"
                          + ("; purchasing manager approval needed" if value > mgr_limit else ""))
                self.propose("p2p", "create_po_draft", {"vendor_id": vid, "lines": b, "reason": reason}, reason,
                             confidence=0.7 if flagged else 0.95, amount=value,
                             ref=",".join(l["planned_order"] for l in b), second=value > mgr_limit)
                drafted += 1
        self.report = {"planned_orders": len(self.p2p.planned_orders()), "po_drafts": drafted}
