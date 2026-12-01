"""Past weekends from /quotes/historical: a budget-guarded fetch, an importer for a backfill
directory, and a reader that turns every historical raw body back into price points.

Every point keeps the receipt_id of the call that returned it.
"""
from __future__ import annotations

import gzip
import json
import math
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import calendar
from .client import QUOTES_HISTORICAL, TOKEN_HISTORICAL, CMCClient, credits_for
from .receipts import iso, receipt_id

CHUNK = 10  # ids per request, as in the first backfill
BACKFILL_RECEIPTS = "receipts/backfill.jsonl"


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def weekend_span(friday: date) -> tuple[datetime, datetime]:
    """Hourly span that covers one weekend: the hour before the XNYS close to 2 h after the next open."""
    w = calendar.friday_window(friday)
    start = (w.close - timedelta(hours=1)).replace(minute=0)
    end = (w.open + timedelta(hours=2)).replace(minute=0)
    return start, end


def fetch(client: CMCClient, ids: list[int], start: datetime, end: datetime, *, max_credits: int,
          chunk: int = CHUNK, log=print) -> dict:
    """Fetch hourly history for ids, chunk by chunk; stop before max_credits would be passed."""
    hours = int((end - start).total_seconds() // 3600) + 1
    spent, calls, stopped = 0, 0, None
    for i in range(0, len(ids), chunk):
        part = ids[i:i + chunk]
        est = credits_for(QUOTES_HISTORICAL, len(part) * hours)
        if spent + est > max_credits:
            stopped = f"credit cap {max_credits} reached before ids {part[0]}.."
            break
        res = client.get(QUOTES_HISTORICAL, {"rwa_id": ",".join(map(str, part)), "time_start": iso(start),
                                             "time_end": iso(end), "interval": "hourly",
                                             "skip_invalid": "true"}, est)
        calls += 1
        spent += res.credit_count
        log(f"{res.kind} ids={len(part)} credits={res.credit_count} raw={res.raw_path}")
        if not res.ok:
            stopped = f"{res.kind}: {res.error_code} {res.error_message}"
            break
    return {"calls": calls, "credits": spent, "stopped": stopped}


def fetch_tokens(client: CMCClient, crypto_ids: list[int], start: datetime, end: datetime, *, max_credits: int,
                 chunk: int = CHUNK, log=print) -> dict:
    """Hourly history per issuer token (/v2/cryptocurrency/quotes/historical by crypto_id), same guard as fetch."""
    hours = int((end - start).total_seconds() // 3600) + 1
    spent, calls, stopped = 0, 0, None
    for i in range(0, len(crypto_ids), chunk):
        part = crypto_ids[i:i + chunk]
        est = credits_for(TOKEN_HISTORICAL, len(part) * hours)
        if spent + est > max_credits:
            stopped = f"credit cap {max_credits} reached before ids {part[0]}.."
            break
        res = client.get(TOKEN_HISTORICAL, {"id": ",".join(map(str, part)), "time_start": iso(start),
                                            "time_end": iso(end), "interval": "hourly",
                                            "skip_invalid": "true"}, est)
        calls += 1
        spent += res.credit_count
        log(f"{res.kind} ids={len(part)} credits={res.credit_count} raw={res.raw_path}")
        if not res.ok:
            stopped = f"{res.kind}: {res.error_code} {res.error_message}"
            break
    return {"calls": calls, "credits": spent, "stopped": stopped}


def token_history(data_dir: Path) -> dict:
    """points[crypto_id] = {ts: (price, receipt_id)} from every OK per-token historical receipt."""
    data_dir = Path(data_dir)
    points = {}
    for r in all_receipts(data_dir):
        if r["endpoint"] != TOKEN_HISTORICAL or not _ok(r):
            continue
        data = json.loads(gzip.decompress((data_dir.parent / r["raw_path"]).read_bytes())).get("data") or {}
        # one id: data is the token; several ids: data is {id: token}
        for t in ([data] if "quotes" in data else data.values()):
            if not isinstance(t, dict) or t.get("id") is None:
                continue
            pts = points.setdefault(int(t["id"]), {})
            for q in t.get("quotes") or []:
                p = ((q.get("quote") or {}).get("USD") or {}).get("price")
                if p is None or not q.get("timestamp"):
                    continue
                pts.setdefault(_t(q["timestamp"]).replace(microsecond=0), (float(p), r["receipt_id"]))
    return points


def import_dir(src: Path, data_dir: Path) -> dict:
    """Copy a backfill dir (receipts.jsonl + raw/*.json.gz + map.json) into data/.

    Receipt fields are kept; raw_path (repo path) and receipt_id are added.
    Importing the same dir twice adds nothing.
    """
    src, data_dir = Path(src), Path(data_dir)
    raw_dir = data_dir / "raw" / "backfill"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = data_dir / BACKFILL_RECEIPTS
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if out.exists():
        seen = {json.loads(line)["receipt_id"] for line in out.read_text().splitlines() if line}
    added = 0
    with out.open("a") as fh:
        for line in (src / "receipts.jsonl").read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            name = Path(rec["raw"]).name
            rec["raw_path"] = (raw_dir / name).relative_to(data_dir.parent).as_posix()
            rec["receipt_id"] = receipt_id(rec["raw_path"])
            if rec["receipt_id"] in seen:
                continue
            shutil.copyfile(src / rec["raw"], raw_dir / name)
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
            seen.add(rec["receipt_id"])
            added += 1
    if (src / "map.json").exists():
        (data_dir / "backfill").mkdir(exist_ok=True)
        shutil.copyfile(src / "map.json", data_dir / "backfill" / "map.json")
    return {"added": added, "total": len(seen)}


def all_receipts(data_dir: Path) -> list[dict]:
    """Every receipt in data/ (live day files and imported backfill), each with a receipt_id."""
    data_dir = Path(data_dir)
    out = []
    for f in sorted((data_dir / "receipts").rglob("*.jsonl")):
        for line in f.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                r.setdefault("receipt_id", receipt_id(r["raw_path"]))
                out.append(r)
    return out


def _ok(r: dict) -> bool:
    return (r.get("http_status") or r.get("http")) == 200 and str(r.get("error_code")) in ("0", "None")


def history(data_dir: Path) -> tuple[dict, dict]:
    """Price points from every OK historical receipt.

    Returns (meta, points): meta[rwa_id] = {symbol, name, asset_type};
    points[rwa_id] = {ts: (price, receipt_id)} (a later call never overwrites an earlier point).
    """
    data_dir = Path(data_dir)
    meta, points = {}, {}
    for r in all_receipts(data_dir):
        if r["endpoint"] != QUOTES_HISTORICAL or not _ok(r):
            continue
        body = json.loads(gzip.decompress((data_dir.parent / r["raw_path"]).read_bytes()))
        for a in (body.get("data") or {}).get("rwa_assets") or []:
            rid = a.get("rwa_id")
            if rid is None:
                continue
            meta.setdefault(rid, {"symbol": a.get("symbol"), "name": a.get("name"), "asset_type": a.get("asset_type")})
            pts = points.setdefault(rid, {})
            for q in a.get("quotes") or []:
                p = q.get("average_tokenized_price")
                if p is None or not q.get("timestamp"):
                    continue
                ts = _t(q["timestamp"]).replace(microsecond=0)
                pts.setdefault(ts, (float(p), r["receipt_id"]))
    return meta, points


def credits_of(receipts: list[dict]) -> int:
    return sum(int(r.get("credit_count") or 0) for r in receipts)


def hours_between(start: datetime, end: datetime) -> int:
    return math.floor((end - start).total_seconds() / 3600) + 1
