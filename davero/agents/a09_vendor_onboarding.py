"""Agent 9 · Vendor onboarding and master data (procure-to-pay)."""
import re
from difflib import SequenceMatcher

from ..core.agent import Agent, AgentCard

REQUIRED_DOCS = ["W-9", "bank_letter"]


def _norm(name: str) -> str:
    """Lower-case and drop punctuation and legal suffixes (Inc, LLC, Co., Corp...)."""
    n = re.sub(r"[.,]", " ", name.lower())
    n = re.sub(r"\b(inc|llc|ltd|co|corp|corporation|company)\b", " ", n)
    return " ".join(n.split())


class VendorOnboardingAgent(Agent):
    card = AgentCard(
        id=9, name="Vendor onboarding and master data", family="Procure-to-pay",
        purpose="Set up vendors correctly and keep payment fraud out",
        trigger="New vendor request or change to vendor details",
        reads="Vendor requests, documents, tax ID registry, existing vendor master", writes="Draft vendor records; bank detail changes",
        steps=["Check required documents", "Validate tax ID against the registered name", "Check for duplicates",
               "Hold bank detail changes for call-back verification", "Create the draft vendor"],
        approver="AP lead; bank detail changes always need a second person (tier 3)", default_tier=1,
        exceptions=["Missing documents", "Tax ID and name mismatch", "Possible duplicate vendor",
                    "Bank change requested by email or from an unknown domain"],
        evidence="Document checklist, validation results, approval log",
        kpis=["Days to onboard", "Duplicate vendors", "Bank changes verified by call-back"],
        builds_on="Ramp vendor management, Jobscope vendor master",
        discovery_questions=["Who can request vendors today?", "How are bank detail changes verified?"],
    )

    def execute(self):
        vendors = self.p2p.vendors()
        created = 0
        for r in self.p2p.vendor_requests():
            ref = r["id"]
            if r["type"] == "bank_change":
                v = next((x for x in vendors if x["id"] == r["vendor_id"]), None)
                domain = r["requested_by"].split("@")[-1]
                severity = "block" if v and v.get("email_domain") and domain != v["email_domain"] else "review"
                self.flag("bank_change_request",
                          f"{r['name']}: bank change to account ending {r['bank']['account_last4']} requested by {r['requested_by']} via {r.get('channel', 'unknown')}"
                          + (f"; domain {domain} does not match vendor domain {v['email_domain']}" if severity == "block" else ""), ref, severity)
                self.propose("p2p", "update_vendor_bank",
                             {"vendor_id": r["vendor_id"], "bank": r["bank"], "callback_verified_by": "two approvers, call-back on file number (see audit log)"},
                             "Bank change: call the vendor on the number already on file before approving",
                             confidence=0.3, ref=ref, second=True)
                continue
            before = len(self.findings)
            missing = [d for d in REQUIRED_DOCS if d not in r.get("documents", [])]
            if missing:
                self.flag("missing_documents", f"{r['name']}: missing {', '.join(missing)}", ref)
            registered = self.p2p.tin_lookup(r.get("tin", ""))
            if not registered:
                self.flag("tin_not_found", f"{r['name']}: tax ID {r.get('tin')} not found", ref)
            elif _norm(registered) != _norm(r["name"]):
                self.flag("tin_name_mismatch", f"{r['name']}: tax ID {r['tin']} is registered to {registered}", ref)
            for v in vendors:
                if SequenceMatcher(None, _norm(v["name"]), _norm(r["name"])).ratio() >= 0.85:
                    self.flag("possible_duplicate", f"{r['name']} looks like existing vendor {v['id']} {v['name']}", ref)
                    break
            if len(self.findings) > before:
                continue
            vendor = {"id": f"V-N{len(vendors) + created + 1:02d}", "name": r["name"], "approved": False,
                      "tin": r["tin"], "bank": r["bank"], "source_request": ref}
            self.propose("p2p", "create_vendor_draft", {"request_id": ref, "vendor": vendor},
                         "Documents complete, tax ID matches, no duplicate found", confidence=0.97, ref=ref)
            created += 1
        self.report = {"requests": len(self.p2p.vendor_requests()), "ready_to_create": created}
