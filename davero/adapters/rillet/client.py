"""HTTP client for the Rillet Public API.

Implements the conventions in https://docs.api.rillet.com/docs/getting-started:
  - Bearer API key in the Authorization header (key from Organization Settings > API access)
  - X-Rillet-API-Version header on every request (pinned; the default version changes on 2026-08-01)
  - keyset pagination: `limit` (max 100) and `cursor` <- pagination.next_cursor
  - rate limits (600/min production, 100/min sandbox): on HTTP 429 wait for Retry-After,
    otherwise bounded exponential backoff with jitter
  - Idempotency-Key on every POST, reused across retries, so an approved write never posts twice
  - RFC 9457 problem details on errors (type, title, status, detail)
  - money as {"amount": "<decimal string>", "currency": "<ISO-4217>"}

Standard library only. The transport is injectable so the adapters can be tested offline.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import ROUND_HALF_UP, Decimal

BASE_URLS = {"production": "https://api.rillet.com", "sandbox": "https://sandbox.api.rillet.com"}
DEFAULT_API_VERSION = "4"
RETRYABLE = {429, 500, 502, 503, 504}


class RilletAPIError(Exception):
    def __init__(self, status: int, problem: dict | None, method: str, path: str):
        self.status, self.problem, self.method, self.path = status, problem or {}, method, path
        title = self.problem.get("title", "")
        detail = self.problem.get("detail", "")
        super().__init__(f"Rillet API {method} {path} -> {status} {title} {detail}".strip())


def money(amount, currency: str, places: int = 2) -> dict:
    """Rillet monetary object. Amounts are rounded to the currency's default decimals (2 by default)."""
    q = Decimal(str(amount)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return {"amount": format(q, "f"), "currency": currency}


def amount_of(m: dict | None) -> float:
    """Read a Rillet monetary object (or None) as a float for the agents' arithmetic."""
    if not m:
        return 0.0
    return float(Decimal(str(m.get("amount", "0"))))


def deterministic_idempotency_key(*parts) -> str:
    """Same business write -> same key, so a re-approved proposal cannot post twice within 24 hours."""
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()
    return str(uuid.UUID(digest[:32], version=4))


def urllib_transport(method: str, url: str, headers: dict, body: bytes | None, timeout: float):
    """Default transport. Returns (status, headers, body_bytes)."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


class RilletClient:
    def __init__(self, api_key: str | None = None, environment: str = "sandbox", api_version: str = DEFAULT_API_VERSION,
                 transport=None, max_retries: int = 5, timeout: float = 30.0, sleep=time.sleep):
        self.api_key = api_key or os.getenv("RILLET_API_KEY")
        if not self.api_key:
            raise ValueError("Set RILLET_API_KEY (Rillet > Organization Settings > API access) or pass api_key")
        if environment not in BASE_URLS:
            raise ValueError(f"environment must be one of {sorted(BASE_URLS)}")
        self.environment = environment
        self.base_url = BASE_URLS[environment]
        self.api_version = str(api_version)
        self.transport = transport or urllib_transport
        self.max_retries = max_retries
        self.timeout = timeout
        self.sleep = sleep
        self.calls: list[dict] = []   # method, path, status: for the audit log

    # ---- core ------------------------------------------------------------------
    def request(self, method: str, path: str, params: dict | None = None, body: dict | None = None,
                idempotency_key: str | None = None) -> dict | None:
        method = method.upper()
        query = {k: (",".join(v) if isinstance(v, (list, tuple)) else v) for k, v in (params or {}).items() if v is not None}
        url = self.base_url + path + (("?" + urllib.parse.urlencode(query)) if query else "")
        headers = {"Authorization": f"Bearer {self.api_key}", "X-Rillet-API-Version": self.api_version,
                   "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if method == "POST":
            headers["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())   # reused on every retry below
        attempt = 0
        while True:
            status, resp_headers, raw = self.transport(method, url, headers, data, self.timeout)
            self.calls.append({"method": method, "path": path, "status": status})
            if status in RETRYABLE and attempt < self.max_retries:
                self.sleep(self._backoff(attempt, resp_headers))
                attempt += 1
                continue
            if 200 <= status < 300:
                return json.loads(raw) if raw else None
            try:
                problem = json.loads(raw) if raw else None
            except ValueError:
                problem = {"title": raw[:200].decode(errors="replace")}
            raise RilletAPIError(status, problem, method, path)

    @staticmethod
    def _backoff(attempt: int, headers: dict) -> float:
        retry_after = {k.lower(): v for k, v in (headers or {}).items()}.get("retry-after")
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
        return min(30.0, 0.5 * 2 ** attempt) + random.uniform(0, 0.25)

    def get(self, path, **params):
        return self.request("GET", path, params=params)

    def post(self, path, body, idempotency_key=None, **params):
        return self.request("POST", path, params=params, body=body, idempotency_key=idempotency_key)

    def put(self, path, body):
        return self.request("PUT", path, body=body)

    def patch(self, path, body):
        return self.request("PATCH", path, body=body)

    def paginate(self, path: str, key: str, limit: int = 100, max_pages: int = 1000, **params):
        """Yield every item of a list endpoint, following pagination.next_cursor."""
        cursor = None
        for _ in range(max_pages):
            page = self.get(path, limit=limit, cursor=cursor, **params) or {}
            yield from page.get(key, [])
            cursor = (page.get("pagination") or {}).get("next_cursor")
            if not cursor:
                return
        raise RuntimeError(f"Pagination on {path} exceeded {max_pages} pages")
