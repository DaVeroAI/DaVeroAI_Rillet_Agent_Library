"""Rillet webhooks: signature verification and routing to agents.

Verification follows https://docs.api.rillet.com/docs/webhooks:
  signed string = "{X-Rillet-Timestamp}.{X-Rillet-Id}.{X-Rillet-Entity}.{X-Rillet-Event}.{raw body}"
  key = base64-decoded endpoint token (returned once by POST /webhook-endpoints)
  signature = base64(HMAC-SHA256(key, signed string)); the header may hold up to 10
  comma-separated signatures; any constant-time match is valid.
Return 2xx within 30 seconds: queue the agent run, don't run it inline in production.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime, timezone

HEADERS = ("X-Rillet-Timestamp", "X-Rillet-Id", "X-Rillet-Entity", "X-Rillet-Event", "X-Rillet-Signature")

# (entity, event) -> agent numbers to run
ROUTES = {
    ("CONTRACT", "CREATED"): [6], ("CONTRACT", "UPDATED"): [6],
    ("INVOICE", "CREATED"): [3], ("INVOICE", "UPDATED"): [3],
    ("INVOICE", "PAYMENT_UPDATED"): [5], ("CREDIT_MEMO", "PAYMENT_UPDATED"): [5],
    ("BILL", "CREATED"): [8], ("BILL", "UPDATED"): [8],
    ("VENDOR", "CREATED"): [9], ("VENDOR", "UPDATED"): [9],
    ("JOURNAL_ENTRY", "CREATED"): [13], ("JOURNAL_ENTRY", "UPDATED"): [13],
}


class InvalidSignature(Exception):
    pass


def sign(token_b64: str, timestamp: str, event_id: str, entity: str, event: str, body: bytes) -> str:
    msg = f"{timestamp}.{event_id}.{entity}.{event}.".encode() + body
    return base64.b64encode(hmac.new(base64.b64decode(token_b64), msg, hashlib.sha256).digest()).decode()


def verify(headers: dict, body: bytes, token_b64: str, max_age_seconds: int | None = 300) -> dict:
    h = {k.lower(): v for k, v in headers.items()}
    missing = [x for x in HEADERS if x.lower() not in h]
    if missing:
        raise InvalidSignature(f"Missing headers: {missing}")
    sigs = [s.strip() for s in h["x-rillet-signature"].split(",")]
    if len(sigs) > 10:
        raise InvalidSignature("More than 10 signatures")
    expected = sign(token_b64, h["x-rillet-timestamp"], h["x-rillet-id"], h["x-rillet-entity"], h["x-rillet-event"], body)
    if not any(hmac.compare_digest(expected, s) for s in sigs):
        raise InvalidSignature("Signature mismatch")
    if max_age_seconds is not None:   # replay protection (our addition, not in Rillet's docs)
        ts = datetime.fromisoformat(h["x-rillet-timestamp"].replace("Z", "+00:00"))
        if abs((datetime.now(timezone.utc) - ts).total_seconds()) > max_age_seconds:
            raise InvalidSignature("Timestamp outside the allowed window")
    return {"id": h["x-rillet-id"], "entity": h["x-rillet-entity"], "event": h["x-rillet-event"]}


def agents_for(entity: str, event: str) -> list[int]:
    return ROUTES.get((entity, event), [])


def handle(headers: dict, body: bytes, token_b64: str, enqueue) -> list[int]:
    """Verify, then hand the agent numbers to `enqueue(agent_ids, event)`. Returns the agents queued."""
    ev = verify(headers, body, token_b64)
    ids = agents_for(ev["entity"], ev["event"])
    if ids:
        enqueue(ids, ev)
    return ids
