"""Where the 10 most-held tokens trade: per-venue price and spread from /market-pairs/list.

Off by default. `ohl venues --enable` writes data/state/venues.json; the hourly sampler then
fetches a few tokens per run, but only while the plan check passes (key/info shows a plan above
Basic, or a `--probe` came back 200). A 1006 refusal is recorded once and shown as "plan-locked";
it is never retried in a loop.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import statistics
from datetime import datetime, timedelta
from pathlib import Path

from . import calendar, meta
from .client import EXCHANGE_MAP, MARKET_PAIRS, CMCClient
from .receipts import iso

# Same list and order as the README table (scripts/top_held.py, receipt 61fae2e91b22): (rwa_id, symbol).
TOP_HELD = [(2, "NVDA"), (9, "SPCX"), (115, "CRCL"), (118, "QQQ"), (4, "GOOGL"),
            (114, "MSTR"), (86, "SPY"), (7750, "SOXL"), (12, "MU"), (14, "TSLA")]
BASIC_LIMIT = 15000           # credit_limit_monthly of the Basic plan
EVERY = timedelta(hours=6)    # each token at most 4 times a day
PAIR_LIMIT = 250              # 1 credit per 250 pairs (docs), so one call = 1 credit
SAMPLE_CREDITS = 4            # one quotes/latest sample (912 ids in 4 chunks); reserved for the rest of the day
MAX_PER_DAY = len(TOP_HELD) * (timedelta(days=1) // EVERY) + 1   # + the daily exchange map
STATE = "venues.json"


# ---------- switch ----------
def _state_path(data_dir: Path) -> Path:
    return Path(data_dir) / "state" / STATE


def state(data_dir: Path) -> dict:
    p = _state_path(data_dir)
    return json.loads(p.read_text()) if p.exists() else {}


def _save(data_dir: Path, st: dict) -> None:
    p = _state_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, indent=1, sort_keys=True) + "\n")


def enabled(data_dir: Path) -> bool:
    env = os.environ.get("OHL_VENUES")
    if env is not None:
        return env.strip().lower() in ("1", "on", "true", "yes")
    return bool(state(data_dir).get("enabled"))


def set_enabled(data_dir: Path, on: bool) -> None:
    _save(data_dir, {**state(data_dir), "enabled": on})


def plan_check(data_dir: Path, client: CMCClient) -> tuple[bool, str, dict]:
    """(ok, why, key_usage). OK when market-pairs is not plan-locked, or the newest key/info shows a plan above Basic."""
    usage = meta.load(Path(data_dir), _receipts(data_dir)).get("key_usage") or {}
    if MARKET_PAIRS not in client.plan_locks():
        return True, "market-pairs not plan-locked", usage
    limit = usage.get("month_limit") or 0
    if limit > BASIC_LIMIT:
        return True, f"plan above Basic (month limit {limit})", usage
    return False, f"market-pairs plan-locked on a {limit or 'unknown'}-credit plan", usage


def _unlock(client: CMCClient) -> None:
    locks = client.plan_locks()
    if locks.pop(MARKET_PAIRS, None) is not None:
        client._locks_path.write_text(json.dumps(locks, indent=1, sort_keys=True) + "\n")


def _receipts(data_dir: Path) -> list[dict]:
    from . import backfill
    return backfill.all_receipts(Path(data_dir))


# ---------- pure parsing ----------
def exchange_names(body: dict) -> dict[int, str]:
    return {e["id"]: e["name"] for e in (body or {}).get("data") or [] if e.get("id") is not None and e.get("name")}


def parse_pairs(body: dict) -> list[dict]:
    """One row per pair that has a USD quote. Pairs without one are left out, never filled in."""
    out = []
    for p in ((body or {}).get("data") or {}).get("market_pairs") or []:
        usd = next((q for q in p.get("quotes") or [] if q.get("symbol") == "USD" and q.get("price") is not None), None)
        ex = p.get("exchange") or {}
        if usd is None or ex.get("exchange_id") is None:
            continue
        out.append({"exchange_id": ex["exchange_id"], "pair_name": ex.get("name"), "market_pair": p.get("market_pair"),
                    "price": float(usd["price"]), "volume_24h": float(usd.get("volume_24h") or 0),
                    "last_updated": usd.get("last_updated")})
    return out


def token_row(symbol: str, rwa_id: int, pairs: list[dict], names: dict[int, str], receipt_id: str,
              ts: str, ref_price: float | None = None) -> dict:
    """Venues (busiest USD pair per venue), spread (max-min as % of the median) and the venue furthest from ref."""
    best: dict[int, dict] = {}
    for p in pairs:
        if p["exchange_id"] not in best or p["volume_24h"] > best[p["exchange_id"]]["volume_24h"]:
            best[p["exchange_id"]] = p
    venues = []
    for eid, p in sorted(best.items(), key=lambda kv: -kv[1]["volume_24h"]):
        name = names.get(eid) or p["pair_name"]
        venues.append({"exchange_id": eid, "venue": name or f"venue #{eid}", "name_missing": not name,
                       "market_pair": p["market_pair"], "price": p["price"], "volume_24h": p["volume_24h"]})
    prices = [v["price"] for v in venues]
    med = statistics.median(prices) if prices else None
    ref = ref_price if ref_price else med
    spread = round((max(prices) - min(prices)) / med * 100, 3) if len(prices) > 1 and med else None
    far = max(venues, key=lambda v: abs(v["price"] - ref)) if venues and len(venues) > 1 else None
    return {"rwa_id": rwa_id, "symbol": symbol, "status": "ok", "ts": ts, "receipt_id": receipt_id,
            "n_venues": len(venues), "venues": venues, "median_price": med, "spread_pct": spread,
            "reference": "given" if ref_price else "venue median",
            "furthest": None if far is None else {"venue": far["venue"], "price": far["price"],
                                                  "off_pct": round((far["price"] - ref) / ref * 100, 3)}}


# ---------- sampling ----------
def _left_today(now: datetime) -> int:
    """Scheduled quote samples still to come today (each needs SAMPLE_CREDITS)."""
    t = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0) + timedelta(minutes=15)
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    n = 0
    while t < end:
        n += calendar.sample_mode(t) != "skip"
        t += timedelta(minutes=15)
    return n


def run(client: CMCClient, data_dir: Path, now: datetime, *, force: bool = False) -> list[str]:
    """Fetch the stalest tokens that fit this run's credits. Returns notes; never raises on API errors."""
    data_dir = Path(data_dir)
    if not force and not enabled(data_dir):
        return []
    ok, why, usage = plan_check(data_dir, client)
    if not ok:
        return [f"venues: skipped, {why}"]
    st = state(data_dir)
    if MARKET_PAIRS in client.plan_locks():
        # an upgraded plan lifts the stored 1006 lock once per key/info reading, never in a loop
        if st.get("unlocked_for") == usage.get("receipt_id"):
            return ["venues: skipped, market-pairs still plan-locked after the plan change"]
        st["unlocked_for"] = usage.get("receipt_id")
        _save(data_dir, st)
        _unlock(client)
    last = st.get("last", {})
    day = now.strftime("%Y-%m-%d")
    reserve = SAMPLE_CREDITS * _left_today(now)
    notes, done = [], 0

    def room(cost: int) -> bool:
        return (client.spent + cost <= client.run_credit_cap
                and client.receipts.credits_on(now) + cost + reserve <= client.daily_credit_cap)

    if st.get("map_day") != day and room(1):
        res = client.get(EXCHANGE_MAP, {"limit": 5000}, 1)
        if res.ok:
            st["map_day"] = day
        else:
            notes.append(f"venues: exchange/map {res.kind} {res.error_code}")
    due = [(rid, sym) for rid, sym in TOP_HELD
           if force or not last.get(str(rid)) or now - datetime.fromisoformat(last[str(rid)].replace("Z", "+00:00")) >= EVERY]
    due.sort(key=lambda t: last.get(str(t[0]), ""))
    for rid, sym in due:
        if not room(1):
            break
        res = client.get(MARKET_PAIRS, {"rwa_id": rid, "limit": PAIR_LIMIT, "convert": "USD"}, 1)
        if res.kind == "plan_locked":
            notes.append(f"venues: market-pairs plan-locked ({res.error_code}), stopped")
            break
        if not res.ok:
            notes.append(f"venues: {sym} {res.kind} {res.error_code}")
            break
        last[str(rid)] = iso(now)
        done += 1
    _save(data_dir, {**st, "last": last})
    if done:
        notes.append(f"venues: {done} token(s)")
    return notes


def probe(client: CMCClient, data_dir: Path) -> dict:
    """One market-pairs call that ignores the stored plan lock (1 credit at most). Clears the lock on 200."""
    res = client._once(MARKET_PAIRS, {"rwa_id": TOP_HELD[0][0], "limit": PAIR_LIMIT, "convert": "USD"})
    if res.ok:
        _unlock(client)
    elif res.kind == "plan_locked":
        client._lock(MARKET_PAIRS, res)
    return {"kind": res.kind, "http": res.status_code, "error_code": res.error_code, "credits": res.credit_count,
            "receipt": res.raw_path}


# ---------- derive ----------
def derive(data_dir: Path, recs: list[dict]) -> dict:
    """venues.json: newest OK market-pairs body per top token joined to the newest exchange map.

    status "ok" only when at least one token has real rows; "plan_locked" (with the refusal's receipt)
    when the newest market-pairs call was refused with 1006; "off" when it was never called.
    """
    data_dir = Path(data_dir)
    mp = sorted((r for r in recs if r.get("endpoint") == MARKET_PAIRS), key=lambda r: (r["ts"], r["raw_path"]))
    if not mp:
        return {"status": "off", "receipt_id": None, "tokens": []}
    names, map_rid = {}, None
    for r, body in meta.latest_bodies(data_dir, recs, EXCHANGE_MAP):
        names.update(exchange_names(body))
        map_rid = r["receipt_id"]
    newest: dict[int, dict] = {}
    for r in mp:
        rid = (r.get("params") or {}).get("rwa_id")
        if meta._ok(r) and rid is not None:
            newest[int(rid)] = r
    tokens = []
    for rwa_id, sym in TOP_HELD:
        r = newest.get(rwa_id)
        p = data_dir.parent / r["raw_path"] if r else None
        if not r or not p.exists():
            continue
        body = json.loads(gzip.decompress(p.read_bytes()))
        row = token_row(sym, rwa_id, parse_pairs(body), names, r["receipt_id"], r["ts"])
        if row["n_venues"]:
            tokens.append({**row, "map_receipt_id": map_rid})
    last = mp[-1]
    if tokens:
        return {"status": "ok", "receipt_id": None, "map_receipt_id": map_rid, "tokens": tokens}
    if str(last.get("error_code")) == "1006":
        return {"status": "plan_locked", "receipt_id": last["receipt_id"], "http": last.get("http_status"),
                "error_code": 1006, "ts": last["ts"], "tokens": [],
                "map_receipt_id": map_rid, "n_exchanges": len(names)}
    return {"status": "off", "receipt_id": last["receipt_id"], "tokens": []}


def month_credits(year: int, month: int) -> int:
    """Most venue credits a month can take (every token every 6 h plus the daily exchange map)."""
    days = (datetime(year + (month == 12), month % 12 + 1, 1) - datetime(year, month, 1)).days
    return MAX_PER_DAY * days


assert MAX_PER_DAY == 41 and math.ceil(PAIR_LIMIT / 250) == 1
