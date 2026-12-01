"""One sampling run: pick the mode, refresh ids, fetch quotes, write a snapshot."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from . import calendar, meta, venues
from .client import MAP, QUOTES_LATEST, CMCClient, credits_for
from .receipts import iso
from .store import Store

ASSET_TYPES = ("stock", "etf")
STALE_AFTER = timedelta(minutes=30)
MAP_PAGE = 250  # map rejects limit > 250 with 400/4001 (docs/FEEDBACK-NOTES.md F5)
QUOTES_CHUNK = 250  # 1 credit per 250 assets
STOP = {"rate_limited", "daily_cap", "monthly_cap", "ip_limit", "plan_locked", "window_locked",
        "auth_error", "http_error", "budget"}
FAIL_EXIT = {"auth_error", "http_error"}


@dataclass
class Report:
    status: str
    mode: str = ""
    snapshot: str | None = None
    rows: int = 0
    credits: int = 0
    notes: list = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return 1 if self.status in FAIL_EXIT else 0


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def rows_from_quotes(assets, fetched: datetime) -> list[dict]:
    """One aggregate row per asset (crypto_id 0) and one per issuer token, each with its stale flag."""
    out = []
    for a in assets:
        lu = _parse(a.get("last_updated"))
        age = (fetched - lu).total_seconds() / 60 if lu else None
        base = {
            "fetched_at": iso(fetched), "rwa_id": a["rwa_id"], "rwa_symbol": a.get("symbol"),
            "asset_type": a.get("asset_type"), "last_updated": iso(lu) if lu else None,
            "stale": age is None or age > STALE_AFTER.total_seconds() / 60,
            "stale_minutes": round(age, 1) if age is not None else None,
        }
        out.append({**base, "crypto_id": 0, "symbol": a.get("symbol"), "issuer_id": None,
                    "issuer_name": None, "price": a.get("average_tokenized_price")})
        for t in a.get("tokens") or []:
            out.append({**base, "crypto_id": t["crypto_id"], "symbol": t.get("symbol"),
                        "issuer_id": t.get("issuer_id"), "issuer_name": t.get("issuer_name"),
                        "price": t.get("price")})
    return [r for r in out if r["last_updated"] is not None]


def refresh_ids(client: CMCClient, store: Store, now: datetime):
    """rwa_ids of tokenized stocks and ETFs, cached per UTC day (map costs 0 credits)."""
    cache = store.data_dir / "state" / "rwa_ids.json"
    if cache.exists():
        c = json.loads(cache.read_text())
        if c.get("day") == now.strftime("%Y-%m-%d"):
            return c["ids"], None
    ids = []
    for kind in ASSET_TYPES:
        start = 1
        while True:
            res = client.get(MAP, {"asset_type": kind, "start": start, "limit": MAP_PAGE})
            if not res.ok:
                return None, res
            page = (res.data or {}).get("rwa_assets") or []
            ids += [a["rwa_id"] for a in page if a.get("has_tokens")]
            if len(page) < MAP_PAGE:
                break
            start += MAP_PAGE
    ids = sorted(set(ids))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"day": now.strftime("%Y-%m-%d"), "ids": ids}) + "\n")
    return ids, None


def run(now: datetime, client: CMCClient, store: Store, force: bool = False) -> Report:
    now = now.astimezone(timezone.utc)
    mode = calendar.sample_mode(now)
    if mode == "skip" and not force:
        return Report("skip", mode)
    with store.lock() as got:
        if not got:
            return Report("locked", mode, notes=["another run holds the lock; nothing written"])
        fetched_at = iso(now)
        if store.snapshot_path(fetched_at).exists() and not force:
            return Report("already_sampled", mode)
        ids, err = refresh_ids(client, store, now)
        if err:
            return Report(err.kind, mode, credits=client.spent, notes=[f"map: {err.error_code} {err.error_message}"])
        assets, receipts = [], []
        for i in range(0, len(ids), QUOTES_CHUNK):
            chunk = ids[i:i + QUOTES_CHUNK]
            res = client.get(QUOTES_LATEST, {"rwa_id": ",".join(map(str, chunk))}, credits_for(QUOTES_LATEST, len(chunk)))
            if res.kind in STOP:
                # a partial sample would bias the weekend series, so nothing is written
                return Report(res.kind, mode, credits=client.spent,
                              notes=[f"quotes/latest: {res.error_code} {res.error_message}"])
            receipts.append(res.raw_path)
            assets += (res.data or {}).get("rwa_assets") or []
        rows = rows_from_quotes(assets, now)
        cas = store.ingest(rows)
        snap = store.write_snapshot(fetched_at, rows, {
            "mode": mode, "receipts": receipts, "credits": client.spent,
            "cas": {"inserted": cas.inserted, "skipped": cas.skipped, "conflicts": cas.conflicts},
            "stale_after_minutes": int(STALE_AFTER.total_seconds() // 60),
        })
        # reference data (info + issuers/list) once per UTC day; it can never fail the sample
        try:
            notes = meta.refresh(client, store.data_dir, ids, now)
        except Exception as e:  # noqa: BLE001
            notes = [f"meta refresh skipped: {type(e).__name__}"]
        # rank list + single-issuer detail, once per UTC day, only within the run's credit cap
        try:
            notes = notes + meta.refresh_extra(client, store.data_dir, now)
        except Exception as e:  # noqa: BLE001
            notes = notes + [f"meta extra skipped: {type(e).__name__}"]
        # per-venue prices: off unless switched on and the plan check passes; never fails the sample
        try:
            notes = notes + venues.run(client, store.data_dir, now)
        except Exception as e:  # noqa: BLE001
            notes = notes + [f"venues skipped: {type(e).__name__}"]
        return Report("ok", mode, snap.relative_to(store.data_dir.parent).as_posix(), len(rows), client.spent,
                      notes=notes)
