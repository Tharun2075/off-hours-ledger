"""`ohl derive`: write every file of the derived-data contract under data/derived/.

Inputs are only committed files: historical raw bodies (backfill and later calls) and live
snapshots. Asset-level series use average_tokenized_price; token -> issuer links come from
quotes/latest tokens[].issuer_id, names from issuers/list. Files are rewritten only when their content changes, and only
summary.json carries generated_at, so a run with no new data leaves git clean.
Historical statistics only.
"""
from __future__ import annotations

import bisect
import json
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import backfill, calendar, derive, stats, venues
from .client import CODES, MAP, QUOTES_LATEST
from . import meta as refdata
from .receipts import iso

FIRST_FRIDAY = date(2026, 8, 28)  # first backfilled weekend
SERIES_PAD = timedelta(hours=3)   # series shown around the closed band
AWAY = 1.0                        # header threshold, percent
NIGHT_REF_MAX = timedelta(hours=3)  # weeknight reference price must be this close to the session close
RAW_BASE = "https://raw.githubusercontent.com/Tharun2075/off-hours-ledger/main/"


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _z(ts: datetime | None) -> str | None:
    return iso(ts) if ts else None


def _price(p: float | None) -> float | None:
    return None if p is None else float(f"{p:.6g}")


def _pct(x: float | None) -> float | None:
    return None if x is None else round(x * 100, 2)


def _rate(stuck: int, scored: int) -> float | None:
    return round(stuck / scored, 4) if scored else None


def _median(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def fridays(now: datetime, first: date = FIRST_FRIDAY) -> list[tuple[date, calendar.Window]]:
    """Fridays from `first` whose weekend is over (post-open point can exist), with their XNYS window."""
    out, d = [], first
    while True:
        try:
            w = calendar.friday_window(d)
        except Exception:  # Friday holiday: no session close
            d += timedelta(days=7)
            continue
        if w.open + stats.POST_OPEN_DELAY > now:
            return out
        out.append((d, w))
        d += timedelta(days=7)


def live_inputs(data_dir: Path, receipts: dict) -> tuple[dict, list[dict]]:
    """Asset points {rwa_id: {ts: (price, receipt_id)}} and all live rows (with receipt_id) from snapshots."""
    points, rows = defaultdict(dict), []
    for p in sorted((data_dir / "snapshots").rglob("*.json")):
        snap = json.loads(p.read_text())
        by_id = {}
        for raw in snap.get("receipts") or []:
            r = receipts.get(raw)
            if r and r["endpoint"] == QUOTES_LATEST:
                for i in str(r["params"].get("rwa_id", "")).split(","):
                    if i:
                        by_id[int(i)] = r["receipt_id"]
        for row in snap.get("rows") or []:
            row = {**row, "receipt_id": by_id.get(row["rwa_id"])}
            rows.append(row)
            if row["crypto_id"] == 0 and not row["stale"] and row["price"] is not None:
                points[row["rwa_id"]].setdefault(_t(row["last_updated"]), (float(row["price"]), row["receipt_id"]))
    return points, rows


def asset_weekend(pts: dict, friday: date, w: calendar.Window, backfill_ids: set) -> dict | None:
    samples = [(ts, p, False) for ts, (p, _) in pts.items()]
    wk = stats.weekend_from_samples(str(friday), samples, close=w.close, open_=w.open)
    if wk.fri_close is None and wk.pre_open is None:
        return None
    span = sorted((ts, p, rid) for ts, (p, rid) in pts.items() if w.close - SERIES_PAD <= ts <= w.open + SERIES_PAD)
    if not span:  # nothing recorded near this weekend (refused or never asked): a close carried from days back is not a row
        return None
    rids = sorted({rid for _, _, rid in span if rid})
    return {
        "friday": str(friday),
        "fri_close_ts": _z(wk.fri_close_ts), "fri_close": _price(wk.fri_close),
        "pre_open_ts": _z(wk.pre_open_ts), "pre_open": _price(wk.pre_open),
        "post_open_ts": _z(wk.mon_open_ts), "post_open": _price(wk.mon_open),
        "drift_pct": _pct(wk.drift), "gap_pct": _pct(wk.gap), "stuck": wk.stuck,
        "series": [[_z(ts), _price(p)] for ts, p, _ in span],
        "closed_band": {"start": _z(w.close), "end": _z(w.open)},
        "receipt_ids": rids,
        "_source": "backfill" if rids and set(rids) <= backfill_ids else "live",
        "_drift": wk.drift,
    }


def weeknight_windows(now: datetime, first: date) -> list[calendar.Window]:
    """Short (one-night) XNYS closed windows from session `first` whose first open hour is over."""
    out, d = [], first
    while d <= now.date():
        try:
            w = calendar.friday_window(d)  # any session day: its close -> next open
        except Exception:  # not a session day
            d += timedelta(days=1)
            continue
        if w.open + stats.POST_OPEN_DELAY > now:
            break
        if not w.is_long:
            out.append(w)
        d += timedelta(days=1)
    return out


def weeknights(pts: dict, now: datetime, by_rid: dict) -> dict | None:
    """Weeknight section: same drift/stuck rule as weekends over each short closed window.

    drift = last price inside the night vs the last price at or before the close (21:00 UTC in winter);
    stuck = the first price >= 1 h after the open keeps the drift's sign. An asset-night needs a point
    inside the night, so nights with no overnight data are left out.
    """
    firsts = [min(d) for d in pts.values() if d]
    if not firsts:
        return None
    wins = weeknight_windows(now, min(firsts).date())
    rows, nights, feed = [], set(), set()
    for d in pts.values():
        ts_sorted = sorted(d)
        for w in wins:
            lo, hi = bisect.bisect_right(ts_sorted, w.close), bisect.bisect_left(ts_sorted, w.open)
            inside = ts_sorted[lo:hi]
            if not inside:
                continue
            near = ts_sorted[max(lo - 1, 0):bisect.bisect_right(ts_sorted, w.open + timedelta(hours=6))]
            wk = stats.weekend_from_samples(str(w.close.date()), [(ts, d[ts][0], False) for ts in near],
                                            close=w.close, open_=w.open)
            if wk.drift is None or wk.fri_close_ts < w.close - NIGHT_REF_MAX:
                continue
            rows.append(wk)
            nights.add(w.close)
            feed.update(d[ts][1] for ts in inside if d[ts][1] in by_rid)
    if not rows:
        return None
    scored = [w for w in rows if w.stuck is not None]
    rid = max(feed, key=lambda r: (_t(by_rid[r]["ts"]), r)) if feed else None
    return {"n_nights": len(nights), "n_asset_nights": len(rows), "n_scored": len(scored),
            "n_stuck": sum(w.stuck for w in scored), "stick_rate": _rate(sum(w.stuck for w in scored), len(scored)),
            "median_abs_drift_pct": _median(abs(w.drift) * 100 for w in rows),
            "first_night": str(min(nights).date()), "last_night": str(max(nights).date()), "receipt_id": rid}


def last_fault(recs: list[dict]) -> dict | None:
    """The newest sampler call (map or quotes/latest), labelled when CMC refused it; None when it succeeded.
    The page keeps the last good numbers and shows this label instead of going blank."""
    calls = [(i, r) for i, r in enumerate(recs) if r.get("endpoint") in (MAP, QUOTES_LATEST) and not is_history(r)]
    if not calls:
        return None
    # calls in one run share a second; the log order breaks the tie
    _, r = max(calls, key=lambda c: (_t(c[1]["ts"]), c[0]))
    code = int(r.get("error_code") or 0)
    if not code:
        return None
    return {"error_code": code, "kind": CODES.get(code, "error"), "receipt_id": r["receipt_id"],
            "ts": iso(_t(r["ts"]))}


def is_history(receipt: dict) -> bool:
    """History (imported backfill or a later quotes/historical patch), not a live quotes/latest sample."""
    return "/backfill/" in receipt["raw_path"] or receipt.get("endpoint", "").endswith("/quotes/historical")


RUN_GAP = timedelta(minutes=5)  # quotes/latest calls of one sampler run sit within seconds of each other
BASIC_CREDITS = 15000


def live_runs(recs: list[dict]) -> list[tuple[datetime, datetime, str]]:
    """(first call, newest call, newest receipt id) of each live sampler run: OK quotes/latest calls,
    history excluded, calls of one run clustered by time gap."""
    calls = sorted((_t(r["ts"]), r["receipt_id"]) for r in recs if r.get("endpoint") == QUOTES_LATEST
                   and not is_history(r) and (r.get("http_status") or r.get("http")) == 200
                   and str(r.get("error_code")) in ("0", "None"))
    runs: list[tuple[datetime, datetime, str]] = []
    for t, rid in calls:
        if runs and t - runs[-1][1] <= RUN_GAP:
            runs[-1] = (runs[-1][0], t, rid)
        else:
            runs.append((t, t, rid))
    return runs


def plan_name(limit: int | None) -> str:
    if limit == BASIC_CREDITS:
        return "Basic"
    return "Startup (hackathon)" if limit and limit > BASIC_CREDITS else "unknown"


def plan(data_dir: Path, recs: list[dict], usage: dict | None, now: datetime) -> dict:
    """The key's plan, since when it has been sampled on it (state file keeps it), newest sample and runs in 24 h."""
    runs = live_runs(recs)
    limit = (usage or {}).get("month_limit")
    name = plan_name(limit)
    state_p = Path(data_dir) / "state" / "plan_since.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    last = runs[-1] if runs else None  # (first, newest, receipt)
    if state.get("name") == name and state.get("since"):
        since = state["since"]
    elif not state and runs:
        since = _z(runs[0][0])  # first live sample on record
    else:
        since = _z(last[1]) if last else None  # the plan changed: first sample seen on the new one
    return {"name": name, "credit_limit_monthly": limit, "since": since, "last_sample_at": _z(last[1]) if last else None,
            "last_sample_receipt_id": last[2] if last else None,
            "samples_last_24h": sum(now - timedelta(hours=24) < r[0] <= now for r in runs)}


def build(data_dir: Path, now: datetime) -> dict[str, object]:
    """All derived files as {relative path: content}."""
    data_dir = Path(data_dir)
    now = now.astimezone(timezone.utc).replace(microsecond=0)
    recs = backfill.all_receipts(data_dir)
    by_raw = {r["raw_path"]: r for r in recs}
    by_rid = {r["receipt_id"]: r for r in recs}
    backfill_ids = {r["receipt_id"] for r in recs if is_history(r)}
    meta, hist = backfill.history(data_dir)
    live_pts, live_rows = live_inputs(data_dir, by_raw)
    ref = refdata.load(data_dir, recs)

    pts = defaultdict(dict)
    for src in (hist, live_pts):
        for rid, d in src.items():
            for ts, v in d.items():
                pts[rid].setdefault(ts, v)
    latest_live = {}
    for row in live_rows:
        meta.setdefault(row["rwa_id"], {"symbol": row["rwa_symbol"], "name": None, "asset_type": row["asset_type"]})
        latest_live[(row["rwa_id"], row["crypto_id"])] = row

    weeks = fridays(now)
    per_asset = {}
    for rid in sorted(pts):
        wks = [x for f, w in weeks if (x := asset_weekend(pts[rid], f, w, backfill_ids))]
        if wks:
            per_asset[rid] = wks

    # live header: latest non-stale aggregate row vs the price at the last long-window close
    ref_w = calendar.last_long_window(now)
    away, tracked, as_of, head_rid, current = 0, 0, None, None, {}
    for (rid, cid), row in latest_live.items():
        if cid != 0 or row["stale"] or row["price"] is None:
            continue
        before = [ts for ts in pts.get(rid, {}) if ts <= ref_w.close]
        if not before:
            continue
        base = pts[rid][max(before)][0]
        if not base:
            continue
        tracked += 1
        current[rid] = row["price"] / base - 1
        away += abs(current[rid]) * 100 > AWAY
        if as_of is None or row["fetched_at"] > as_of:
            as_of, head_rid = row["fetched_at"], row["receipt_id"]

    head_src = "live" if tracked else None
    if not tracked and weeks:
        # no live sample in the current window (market open): describe the last recorded weekend,
        # counting assets with >= 2 points in its closed band; receipt = newest call that fed them
        # walking back past weekends CMC refused (1014) so the header is never blank while data exists
        feed = set()
        for _, lw in reversed(weeks):
            tracked, feed = 0, set()
            for rid, d in pts.items():
                inside = [r for ts, (_, r) in d.items() if lw.close <= ts <= lw.open]
                if len(inside) >= 2:
                    tracked += 1
                    feed.update(r for r in inside if r in by_rid)
            if feed:
                break
        if feed:
            head_rid = max(feed, key=lambda r: (_t(by_rid[r]["ts"]), r))
            as_of, head_src = iso(_t(by_rid[head_rid]["ts"])), "last_weekend"

    fault = last_fault(recs)
    if fault:
        head_rid = head_rid or fault["receipt_id"]

    tokens = defaultdict(list)
    for (rid, cid), row in sorted(latest_live.items()):
        if cid != 0 and row.get("issuer_name"):
            tokens[rid].append({"issuer_name": row["issuer_name"], "token_symbol": row["symbol"], "crypto_id": cid,
                                "price": _price(row["price"]), "last_updated": row["last_updated"],
                                "receipt_id": row["receipt_id"]})

    files: dict[str, object] = {}
    shown_rids = {head_rid} if head_rid else set()
    if fault:
        shown_rids.add(fault["receipt_id"])
    if ref.get("key_usage"):
        shown_rids.add(ref["key_usage"]["receipt_id"])
    plan_hdr = plan(data_dir, recs, ref.get("key_usage"), now)
    if plan_hdr["last_sample_receipt_id"]:
        shown_rids.add(plan_hdr["last_sample_receipt_id"])
    assets = []
    for rid, wks in per_asset.items():
        m = meta.get(rid, {})
        scored = [w for w in wks if w["stuck"] is not None]
        last = wks[-1]
        for w in wks:
            shown_rids.update(w["receipt_ids"])
        for t in tokens.get(rid, []):
            shown_rids.add(t["receipt_id"])
        info, links = ref["info"].get(rid), ref["links"].get(rid, {})
        names = sorted({ref["issuers"].get(i, {}).get("name") or n for i, n in links.items()}
                       | {t["issuer_name"] for t in tokens.get(rid, [])})
        ref_rids = ref["info_rids"] if info else []
        ref_rids = ref_rids + ([ref["link_rid"][rid]] if links else []) + (ref["issuer_rids"] if links else [])
        shown_rids.update(ref_rids)
        files[f"asset/{rid}.json"] = {
            "rwa_id": rid, "symbol": m.get("symbol"), "name": m.get("name"), "asset_type": m.get("asset_type"),
            "weekends": [{k: v for k, v in w.items() if not k.startswith("_")} for w in wks],
            "tokens": tokens.get(rid, []),
            "info": {**(info or {}), "issuers": names, "receipt_ids": ref_rids} if (info or names) else None,
        }
        assets.append({
            "rwa_id": rid, "symbol": m.get("symbol"), "name": m.get("name"), "asset_type": m.get("asset_type"),
            "n_weekends": len(wks), "n_stuck": sum(w["stuck"] for w in scored),
            "stick_rate": _rate(sum(w["stuck"] for w in scored), len(scored)),
            "last_friday": last["friday"], "last_drift_pct": last["drift_pct"], "last_gap_pct": last["gap_pct"],
            "last_stuck": last["stuck"], "current_away_pct": _pct(current.get(rid)),
            "issuers": names,
        })
    assets.sort(key=lambda a: (-a["n_weekends"], a["symbol"] or ""))
    files["assets.json"] = assets

    by_friday = defaultdict(list)
    for wks in per_asset.values():
        for w in wks:
            by_friday[w["friday"]].append(w)
    all_w = [w for ws in by_friday.values() for w in ws]
    all_scored = [w for w in all_w if w["stuck"] is not None]
    weekends_out = []
    for f, w in weeks:
        ws = by_friday.get(str(f), [])
        if not ws:
            continue
        sc = [w for w in ws if w["stuck"] is not None]
        weekends_out.append({"friday": str(f), "monday": str(w.open.date()), "n_assets": len(ws),
                             "n_scored": len(sc), "n_stuck": sum(w["stuck"] for w in sc),
                             "stick_rate": _rate(sum(w["stuck"] for w in sc), len(sc)),
                             "median_drift_pct": _median(w["drift_pct"] for w in ws),
                             "source": "live" if any(w["_source"] == "live" for w in ws) else "backfill"})

    files["issuers.json"] = issuers(ref, per_asset)
    for row in files["issuers.json"]:
        shown_rids.update(row["receipt_ids"])
    for row in files["issuers.json"]:
        if row.get("detail_receipt_id"):
            shown_rids.add(row["detail_receipt_id"])
    wr = derive.wrappers(live_rows, weeks, ref.get("ranks"), token_points=backfill.token_history(data_dir))
    wr["rank_receipt_id"] = ref.get("rank_rid")
    files["wrappers.json"] = wr
    for u in wr["underlyings"]:
        for w in u["wrappers"]:
            shown_rids.add(w["receipt_id"])
            shown_rids.update(w["weekend_receipt_ids"])
        shown_rids.update(x["receipt_id"] for x in u["not_compared"])
    if wr["rank_receipt_id"]:
        shown_rids.add(wr["rank_receipt_id"])
    files["coverage.json"] = coverage(data_dir, recs, pts, weeks)
    nights = weeknights(pts, now, by_rid)
    if nights and nights["receipt_id"]:
        shown_rids.add(nights["receipt_id"])
    files["venues.json"] = venues.derive(data_dir, recs)
    shown_rids.update(x for x in [files["venues.json"].get("receipt_id"), files["venues.json"].get("map_receipt_id")] if x)
    shown_rids.update(t["receipt_id"] for t in files["venues.json"]["tokens"])
    for r in sorted(x for x in shown_rids if x in by_rid):
        rec = by_rid[r]
        files[f"receipts/{r}.json"] = {
            "receipt_id": r, "ts": rec["ts"].replace("+00:00", "Z") if "+" in rec["ts"] else rec["ts"],
            "endpoint": rec["endpoint"], "params": rec["params"], "http": rec.get("http_status", rec.get("http")),
            "error_code": rec.get("error_code"), "credit_count": rec.get("credit_count"),
            "raw_url": RAW_BASE + rec["raw_path"],
        }
    is_open = calendar.is_open(now)
    files["summary.json"] = {
        "generated_at": iso(now), "market_state": "open" if is_open else "closed",
        "state_since": _z(calendar.state_since(now)), "next_open": _z(calendar.next_open(now)),
        "header": {"n_away_1pct": away, "n_tracked": tracked, "ref_friday_close_ts": _z(ref_w.close),
                   "as_of": as_of, "receipt_id": head_rid, "source": head_src, "last_fault": fault,
                   "key_usage": ref.get("key_usage"),
                   "plan": plan_hdr},
        "overall": {"n_assets": len(per_asset), "n_weekends": len(weekends_out), "n_asset_weekends": len(all_w),
                    "n_scored": len(all_scored), "n_stuck": sum(w["stuck"] for w in all_scored),
                    "stick_rate": _rate(sum(w["stuck"] for w in all_scored), len(all_scored)),
                    "median_abs_drift_pct": _median(abs(w["drift_pct"]) for w in all_w if w["drift_pct"] is not None)},
        "weekends": weekends_out,
        "weeknights": nights,
    }
    return files


def issuers(ref: dict, per_asset: dict) -> list[dict]:
    """One row per issuer_id: the asset-level weekends of every tracked security it tokenizes.

    Links come from quotes/latest tokens[].issuer_id, names from issuers/list. The weekend
    stats are the security's (average tokenized price), not the issuer's own token price.
    """
    assets_of = defaultdict(set)
    for rid, m in ref["links"].items():
        for iid in m:
            assets_of[iid].add(rid)
    out = []
    for iid, rids in assets_of.items():
        info = ref["issuers"].get(iid, {})
        name = info.get("name") or next(ref["links"][r][iid] for r in sorted(rids))
        ws = [w for rid in rids for w in per_asset.get(rid, [])]
        sc = [w for w in ws if w["stuck"] is not None]
        link_rids = sorted({ref["link_rid"][r] for r in rids})
        det = (ref.get("issuer_detail") or {}).get(iid)
        out.append({"issuer_id": iid, "issuer_name": name, "website": info.get("website"),
                    "n_tokens": info.get("num_tokens"), "n_assets": len(rids), "n_asset_weekends": len(ws),
                    "n_scored": len(sc), "n_stuck": sum(w["stuck"] for w in sc),
                    "stick_rate": _rate(sum(w["stuck"] for w in sc), len(sc)),
                    "median_abs_drift_pct": _median(abs(w["drift_pct"]) for w in ws if w["drift_pct"] is not None),
                    "receipt_ids": link_rids + (ref["issuer_rids"] if info else []), "source": "asset_level",
                    "detail": {"n_linked": det["num_tokens"], "n_listed": len(det["tokens"]),
                               "sample": [t["symbol"] for t in det["tokens"][:12]]} if det else None,
                    "detail_receipt_id": det["receipt_id"] if det else None})
    out.sort(key=lambda r: (-r["n_assets"], r["issuer_name"]))
    return out


def coverage(data_dir: Path, recs: list[dict], pts: dict, weeks) -> list[dict]:
    """Per Friday: ids asked for, ids with >= 2 points inside the closed band, ids whose price moved there.

    n_refused counts ids whose history call was refused (e.g. 403/1014: Basic serves one month back);
    status is "ok", "partial" (some refused), "refused" (all refused) or "not_asked".
    """
    has_tokens = set()
    mp = data_dir / "backfill" / "map.json"
    if mp.exists():
        body = json.loads(mp.read_text())
        rows = body.get("data", body) if isinstance(body, dict) else body
        rows = rows.get("rwa_assets", rows) if isinstance(rows, dict) else rows
        has_tokens = {r["rwa_id"] for r in rows if isinstance(r, dict) and r.get("has_tokens")}
    out = []
    for f, w in weeks:
        asked, refused = set(), set()
        for r in recs:
            if r["endpoint"] != backfill.QUOTES_HISTORICAL:
                continue
            s, e = _t(r["params"]["time_start"]), _t(r["params"]["time_end"])
            if s <= w.open and e >= w.close:
                ids = {int(i) for i in str(r["params"]["rwa_id"]).split(",") if i}
                (asked if backfill._ok(r) else refused).update(ids)
        refused -= asked
        inside = {rid: [p for ts, (p, _) in d.items() if w.close <= ts <= w.open] for rid, d in pts.items()}
        ge2 = {rid for rid, ps in inside.items() if len(ps) >= 2}
        moved = {rid for rid in ge2 if len(set(inside[rid])) > 1}
        out.append({"friday": str(f), "close": _z(w.close), "open": _z(w.open),
                    "status": ("ok" if not refused else "partial") if asked else ("refused" if refused else "not_asked"),
                    "n_asked": len(asked), "n_refused": len(refused), "n_asked_has_tokens": len(asked & has_tokens) if has_tokens else None,
                    "n_ge2_points": len(ge2), "n_changed": len(moved),
                    "pct_changed": round(100 * len(moved) / len(ge2), 1) if ge2 else None})
    return out


def write(data_dir: Path, now: datetime) -> dict:
    """Write data/derived/; returns counts of written and unchanged files."""
    out_dir = Path(data_dir) / "derived"
    written = same = 0
    files = build(data_dir, now)
    pl = files["summary.json"]["header"]["plan"]
    state_p = Path(data_dir) / "state" / "plan_since.json"
    if pl["name"] != "unknown" and pl["since"] and (not state_p.exists() or json.loads(state_p.read_text()).get("name") != pl["name"]):
        state_p.parent.mkdir(parents=True, exist_ok=True)
        state_p.write_text(json.dumps({"name": pl["name"], "since": pl["since"]}, indent=1) + "\n")
    for rel, content in files.items():
        p = out_dir / rel
        text = json.dumps(content, sort_keys=True, separators=(",", ":") if rel.startswith("asset/") else None,
                          indent=None if rel.startswith(("asset/", "receipts/")) else 1) + "\n"
        if rel == "summary.json" and p.exists():
            old = json.loads(p.read_text())
            if {**old, "generated_at": None} == {**content, "generated_at": None}:
                same += 1
                continue
        if p.exists() and p.read_text() == text:
            same += 1
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        written += 1
    return {"written": written, "unchanged": same}
