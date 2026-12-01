"""Derived tables from stored rows: per-weekend drift/gap/stick and the live header.

The sample time of a row is its last_updated (when the price was set), never the fetch time.
Every output number carries the fetch time and stale flag of the row it came from.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from . import calendar, stats
from .store import Store


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def series(store: Store) -> dict:
    out = defaultdict(list)
    for r in store.db.execute("SELECT * FROM quotes ORDER BY last_updated"):
        out[(r["rwa_id"], r["crypto_id"])].append(dict(r))
    return out


def label(r: dict) -> str:
    return r["rwa_symbol"] if r["crypto_id"] == 0 else f"{r['symbol']} ({r['issuer_name'] or 'unknown issuer'})"


def weekends(store: Store, now: datetime, n: int = 12) -> list[dict]:
    """The last n long closed windows that have ended, scored per asset/token."""
    windows, t = [], now
    while len(windows) < n:
        try:
            w = calendar.last_long_window(t)
        except LookupError:
            break
        if w.open <= now:
            windows.append(w)
        t = w.close - timedelta(minutes=1)
    out = []
    for (rwa_id, crypto_id), rows in series(store).items():
        samples = [(_t(r["last_updated"]), r["price"], bool(r["stale"])) for r in rows]
        scored = []
        for w in windows:
            wk = stats.weekend_from_samples(label(rows[-1]), samples, close=w.close, open_=w.open)
            if wk.fri_close is None and wk.mon_open is None:
                continue
            scored.append(wk)
            out.append({"rwa_id": rwa_id, "crypto_id": crypto_id, "label": wk.key,
                        "close": w.close.isoformat(), "open": w.open.isoformat(),
                        "fri_close": wk.fri_close, "pre_open": wk.pre_open, "mon_open": wk.mon_open,
                        "drift": wk.drift, "gap": wk.gap, "stuck": wk.stuck})
    return out


def header(store: Store, now: datetime) -> dict:
    """Latest row per asset/token vs the price at the most recent long-window close."""
    w = calendar.last_long_window(now)
    rows = []
    for (rwa_id, crypto_id), rs in series(store).items():
        ref = [r for r in rs if _t(r["last_updated"]) <= w.close and not r["stale"]]
        last = rs[-1]
        rows.append({"key": label(last), "price": last["price"], "stale": bool(last["stale"]),
                     "fetched_at": last["fetched_at"], "fri_close": ref[-1]["price"] if ref else None})
    h = stats.live_header(rows)
    return {"text": h.text, "count": h.count, "scored": h.total, "excluded_stale": h.excluded_stale,
            "excluded_no_reference": h.excluded_no_ref, "reference_close": w.close.isoformat(),
            "computed_at": now.isoformat(), "rows": rows}


def wrappers(live_rows: list[dict], weeks, ranks: dict | None = None, top: int = 10) -> dict:
    """"Same stock, different wrapper": the top `top` underlyings with 2+ issuer tokens.

    live_rows: snapshot rows (crypto_id 0 = the asset's average price, else one issuer token).
    weeks: [(friday, calendar.Window)]. ranks: {rwa_id: {rank, tokenized_market_cap}} from /assets/list.
    Underlyings are ordered by tokenized market cap (then wrapper count). Per wrapper: weekends seen
    (Friday close and a pre-open price both recorded), mean weekend drift, stick rate, last Monday gap.
    """
    ranks = ranks or {}
    pts, latest = defaultdict(list), {}
    for r in live_rows:
        if r["crypto_id"] == 0 or r.get("price") is None:
            if r["crypto_id"] == 0:
                latest[(r["rwa_id"], 0)] = r
            continue
        pts[(r["rwa_id"], r["crypto_id"])].append((_t(r["last_updated"]), r["price"], bool(r["stale"]), r["receipt_id"]))
        latest[(r["rwa_id"], r["crypto_id"])] = r
    by_asset = defaultdict(list)
    for (rid, cid) in pts:
        by_asset[rid].append(cid)
    multi = {rid: cids for rid, cids in by_asset.items() if len(cids) >= 2}

    def order(rid):
        mc = (ranks.get(rid) or {}).get("tokenized_market_cap")
        return (mc is None, -(mc or 0), -len(multi[rid]), rid)

    out = []
    for rid in sorted(multi, key=order)[:top]:
        agg = latest.get((rid, 0))
        rows = []
        # median of fresh wrapper prices: CMC's aggregate price is pulled far off by a few odd tokens (e.g. SNDK)
        fresh = sorted(latest[(rid, c)]["price"] for c in multi[rid] if not latest[(rid, c)]["stale"] and latest[(rid, c)]["price"])
        med = (fresh[len(fresh) // 2] if len(fresh) % 2 else (fresh[len(fresh) // 2 - 1] + fresh[len(fresh) // 2]) / 2) if fresh else None
        for cid in multi[rid]:
            samples = pts[(rid, cid)]
            rid_at = {ts: rc for ts, _, _, rc in samples}
            wks = [stats.weekend_from_samples(cid, [(ts, p, s) for ts, p, s, _ in samples], close=w.close, open_=w.open)
                   for _, w in weeks]
            seen = [w for w in wks if w.drift is not None]
            gaps = [w for w in wks if w.gap is not None]
            sr = stats.stick_rate(seen)
            last = latest[(rid, cid)]
            w_rids = sorted({rid_at[t] for w in seen for t in (w.fri_close_ts, w.pre_open_ts, w.mon_open_ts) if rid_at.get(t)})
            prem = (last["price"] / med - 1) if med and not last["stale"] else None
            rows.append({
                "issuer_name": last.get("issuer_name"), "token_symbol": last.get("symbol"), "crypto_id": cid,
                "price": round(last["price"], 4), "stale": bool(last["stale"]),
                "vs_median_pct": None if prem is None else round(prem * 100, 2),
                "weekends_seen": len(seen),
                "mean_drift_pct": round(sum(w.drift for w in seen) / len(seen) * 100, 2) if seen else None,
                "n_scored": sr.scored, "n_stuck": sr.stuck,
                "stick_rate": None if sr.rate is None else round(sr.rate, 4),
                "last_gap_pct": round(gaps[-1].gap * 100, 2) if gaps else None,
                "receipt_id": last["receipt_id"], "weekend_receipt_ids": w_rids,
            })
        rows.sort(key=lambda x: (x["issuer_name"] or "", x["token_symbol"] or ""))
        rk = ranks.get(rid) or {}
        out.append({"rwa_id": rid, "symbol": (agg or latest[(rid, multi[rid][0])]).get("rwa_symbol"),
                    "rank": rk.get("rank"), "tokenized_market_cap": rk.get("tokenized_market_cap"),
                    "n_wrappers": len(rows), "wrappers": rows})
    return {"n_qualifying": len(multi), "n_shown": len(out),
            "enough": len(multi) >= 3, "underlyings": out}
