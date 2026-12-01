"""Thin CoinMarketCap API client: one receipt per HTTP attempt, no hidden retries.

The official SDK (coinmarketcap-sdk) retries inside its transport and returns parsed
models, so a receipt per attempt and the raw body would be lost; we use httpx directly.
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from .receipts import Receipts, iso

BASE_URL = "https://pro-api.coinmarketcap.com"
MAP = "/v5/real-world-assets/map"
QUOTES_LATEST = "/v5/real-world-assets/quotes/latest"
QUOTES_HISTORICAL = "/v5/real-world-assets/quotes/historical"
TOKEN_HISTORICAL = "/v2/cryptocurrency/quotes/historical"  # per issuer token by crypto_id; Basic: 1 month back
INFO = "/v5/real-world-assets/info"
ISSUERS_LIST = "/v5/real-world-assets/issuers/list"
ASSETS_LIST = "/v5/real-world-assets/assets/list"  # rank + tokenized market cap, once a day (meta.refresh_extra)
ISSUER = "/v5/real-world-assets/issuers"  # one issuer with its linked tokens, once a day per top issuer
MARKET_PAIRS = "/v5/real-world-assets/market-pairs/list"  # plan-locked on Basic (1006); ohl venues, off by default
EXCHANGE_MAP = "/v1/exchange/map"  # names market-pair venues (ohl venues)
KEY_INFO = "/v1/key/info"  # credits used today and this month, once a day for the budget panel
ENDPOINTS_USED = (MAP, QUOTES_LATEST, QUOTES_HISTORICAL, TOKEN_HISTORICAL, INFO, ISSUERS_LIST, ASSETS_LIST, ISSUER, MARKET_PAIRS, EXCHANGE_MAP, KEY_INFO)

BACKOFF_SECONDS = 60  # the minute limit (1008) resets each minute

# error_code -> result kind
CODES = {
    1001: "auth_error", 1002: "auth_error", 1003: "auth_error", 1004: "auth_error",
    1005: "auth_error", 1007: "auth_error",
    1006: "plan_locked",
    1008: "rate_limited", 1009: "daily_cap", 1010: "monthly_cap", 1011: "ip_limit",
    1014: "window_locked",
}


def credits_for(path: str, n_items: int = 0) -> int:
    """Credit estimate before the call (docs/ENDPOINTS.md)."""
    if path in (MAP, KEY_INFO):
        return 0
    if path in (QUOTES_LATEST, INFO, ASSETS_LIST):
        return max(1, math.ceil(n_items / 250))
    if path in (QUOTES_HISTORICAL, TOKEN_HISTORICAL):  # n_items = data points (assets x hours); 1 credit per 100 points
        return max(1, math.ceil(n_items / 100))
    return 1


@dataclass
class Result:
    kind: str
    status_code: int | None = None
    error_code: int | None = None
    error_message: str | None = None
    credit_count: int = 0
    data: object = None
    raw_path: str | None = None

    @property
    def ok(self) -> bool:
        return self.kind == "ok"


def _code(v) -> int | None:
    # v1/v2 send an int, v3 sends a string ("0")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class CMCClient:
    def __init__(self, api_key: str, *, data_dir: Path, base_url: str = BASE_URL, transport=None,
                 run_credit_cap: int | None = None, daily_credit_cap: int | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], datetime] | None = None,
                 max_backoff_retries: int = 1, timeout: float = 30.0):
        if not api_key:
            raise ValueError("CMC_API_KEY is empty")
        self.data_dir = Path(data_dir)
        self.receipts = Receipts(self.data_dir)
        self.run_credit_cap = int(os.environ.get("OHL_RUN_CREDIT_CAP", 12)) if run_credit_cap is None else run_credit_cap
        self.daily_credit_cap = int(os.environ.get("OHL_DAILY_CREDIT_CAP", 400)) if daily_credit_cap is None else daily_credit_cap
        self.sleep = sleep
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_backoff_retries = max_backoff_retries
        self.spent = 0
        if callable(transport) and not isinstance(transport, httpx.BaseTransport):
            transport = httpx.MockTransport(transport)
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=timeout,
                                  headers={"X-CMC_PRO_API_KEY": api_key, "Accept": "application/json"})
        self._locks_path = self.data_dir / "state" / "plan_locked.json"

    # plan locks persist across runs so a locked endpoint is never called again by accident
    def plan_locks(self) -> dict:
        return json.loads(self._locks_path.read_text()) if self._locks_path.exists() else {}

    def _lock(self, path: str, res: Result) -> None:
        locks = self.plan_locks()
        locks[path] = {"error_code": res.error_code, "since": iso(self.clock()), "message": res.error_message}
        self._locks_path.parent.mkdir(parents=True, exist_ok=True)
        self._locks_path.write_text(json.dumps(locks, indent=1, sort_keys=True) + "\n")

    def get(self, path: str, params: dict | None = None, est_credits: int | None = None) -> Result:
        params = dict(params or {})
        if path in self.plan_locks():
            return Result("plan_locked", error_code=self.plan_locks()[path].get("error_code"))
        est = credits_for(path) if est_credits is None else est_credits
        if est and (self.spent + est > self.run_credit_cap
                    or self.receipts.credits_on(self.clock()) + est > self.daily_credit_cap):
            return Result("budget")
        for attempt in range(self.max_backoff_retries + 1):
            res = self._once(path, params)
            if res.kind != "rate_limited" or attempt == self.max_backoff_retries:
                break
            self.sleep(BACKOFF_SECONDS)
        if res.kind == "plan_locked":
            self._lock(path, res)
        return res

    def _once(self, path: str, params: dict) -> Result:
        ts = self.clock()
        try:
            r = self._http.get(path, params=params)
        except httpx.HTTPError as e:
            rec = self.receipts.write(ts, path, params, 0, None, 0, str(e).encode(), {"transport_error": type(e).__name__})
            return Result("http_error", error_message=type(e).__name__, raw_path=rec["raw_path"])
        try:
            body = r.json()
        except ValueError:
            body = {}
        status = body.get("status") or {}
        code = _code(status.get("error_code"))
        credits = int(status.get("credit_count") or 0)
        rec = self.receipts.write(ts, path, params, r.status_code, code, credits, r.content)
        self.spent += credits
        if r.status_code == 200 and code in (0, None):
            kind = "ok"
        elif code in CODES:
            kind = CODES[code]
        elif r.status_code == 429:
            kind = "rate_limited"
        elif r.status_code in (401, 403) and code is None:
            kind = "auth_error"
        else:
            kind = "http_error"
        return Result(kind, r.status_code, code, status.get("error_message"), credits,
                      body.get("data"), rec["raw_path"])
