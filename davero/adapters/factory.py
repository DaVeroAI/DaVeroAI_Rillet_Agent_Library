"""Chooses mock or live adapters from the client config.

config["rillet"]["enabled"] = true switches on live Rillet adapters:
  systems.ledger  == "rillet"  -> RilletLedger
  systems.billing == "rillet"  -> RilletBilling + RilletBank (cash matching on Rillet bank feeds)
  systems.payables == "rillet" -> RilletPayables (bills and vendors in Rillet; POs from systems.p2p)
Everything not connected yet (CRM, usage feed, email, Jobscope/Ramp) stays on the sandbox mocks.
"""
from __future__ import annotations

from .mock import build_mock_adapters


def build_adapters(store: dict, config: dict, rillet_client=None) -> dict:
    adapters = build_mock_adapters(store, config)
    rcfg = dict(config.get("rillet") or {})
    if not rcfg.get("enabled"):
        return adapters
    from .rillet import RilletBank, RilletBilling, RilletClient, RilletLedger, RilletLookups, RilletPayables

    rcfg["_period"], rcfg["_as_of"] = config["period"], config["as_of"]
    client = rillet_client or RilletClient(environment=rcfg.get("environment", "sandbox"),
                                           api_version=rcfg.get("api_version", "4"))
    lk = RilletLookups(client, rcfg)
    systems = config.get("systems", {})
    if systems.get("ledger") == "rillet":
        adapters["ledger"] = RilletLedger(client, rcfg, lk)
    if systems.get("billing") == "rillet":
        adapters["billing"] = RilletBilling(client, rcfg, lk)
        adapters["bank"] = RilletBank(client, rcfg, lk)
    if systems.get("payables") == "rillet":
        adapters["p2p"] = RilletPayables(client, rcfg, purchasing=adapters["p2p"], lookups=lk)
    adapters["_rillet_client"] = client
    return adapters
