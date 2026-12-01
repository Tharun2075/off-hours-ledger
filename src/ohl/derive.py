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


OUTLIER = 0.05  # a wrapper more than 5% off its siblings' median is shown as "not compared"


def _not_compared_reason(prem: float, prices: list[float]) -> str:
    """Plain-words reason for a wrapper left out of the comparison (prem = price / median - 1)."""
    ratio = prem + 1
    if ratio >= 1.5:  # 1.5x and up: not the same thing priced a little differently
        return f"price is about {ratio:.1f}x its siblings in CMC's data: likely a different instrument or a mapping error at the source"
    if len(prices) >= 2 and len(set(prices)) == 1:
        return f"price unchanged across {len(prices)} samples while its siblings moved: likely a stale feed at the source"
    return f"price is {abs(prem) * 100:.0f}% {'below' if prem < 0 else 'above'} its siblings' median in CMC's data"


def wrappers(live_rows: list[dict], weeks, ranks: dict | None = None, top: int = 10,
             token_points: dict | None = None) -> dict:
    """"Same stock, different wrapper": the top `top` underlyings with 2+ issuer tokens.

    live_rows: snapshot rows (crypto_id 0 = the asset's average price, else one issuer token).
    weeks: [(friday, calendar.Window)]. ranks: {rwa_id: {rank, tokenized_market_cap}} from /assets/list.
    token_points: {crypto_id: {ts: (price, receipt_id)}} per-token history (backfill.token_history); it adds
    weekend samples to wrappers already in live_rows, never new wrappers.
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
    live_prices = {k: [p for _, p, stale, _ in v if not stale] for k, v in pts.items()}
    for (rid, cid), v in pts.items():
        v.extend((ts, p, False, rc) for ts, (p, rc) in ((token_points or {}).get(cid) or {}).items())

    def order(rid):
        mc = (ranks.get(rid) or {}).get("tokenized_market_cap")
        return (mc is None, -(mc or 0), -len(multi[rid]), rid)

    out = []
    for rid in sorted(multi, key=order)[:top]:
        agg = latest.get((rid, 0))
        rows, skipped = [], []
        # median of fresh wrapper prices: CMC's aggregate price is pulled far off by a few odd tokens (e.g. SNDK)
        fresh = sorted(latest[(rid, c)]["price"] for c in multi[rid] if not latest[(rid, c)]["stale"] and latest[(rid, c)]["price"])
        med = (fresh[len(fresh) // 2] if len(fresh) % 2 else (fresh[len(fresh) // 2 - 1] + fresh[len(fresh) // 2]) / 2) if fresh else None
        for cid in multi[rid]:
            last = latest[(rid, cid)]
            prem = (last["price"] / med - 1) if med and not last["stale"] else None
            if prem is not None and abs(prem) > OUTLIER:
                skipped.append({"issuer_name": last.get("issuer_name"), "token_symbol": last.get("symbol"),
                                "crypto_id": cid, "price": round(last["price"], 4),
                                "vs_median_pct": round(prem * 100, 2), "receipt_id": last["receipt_id"],
                                "reason": _not_compared_reason(prem, live_prices[(rid, cid)])})
                continue
            samples = pts[(rid, cid)]
            rid_at = {ts: rc for ts, _, _, rc in samples}
            wks = [stats.weekend_from_samples(cid, [(ts, p, s) for ts, p, s, _ in samples], close=w.close, open_=w.open)
                   for _, w in weeks]
            seen = [w for w in wks if w.drift is not None]
            gaps = [w for w in wks if w.gap is not None]
            sr = stats.stick_rate(seen)
            w_rids = sorted({rid_at[t] for w in seen for t in (w.fri_close_ts, w.pre_open_ts, w.mon_open_ts) if rid_at.get(t)})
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
        skipped.sort(key=lambda x: -abs(x["vs_median_pct"]))
        spread = [w["vs_median_pct"] for w in rows if w["vs_median_pct"] is not None]
        # held best / worst: highest and lowest share of weekends whose Saturday move survived Monday's open
        rated = sorted((w for w in rows if w["stick_rate"] is not None),
                       key=lambda w: (w["stick_rate"], w["n_scored"]), reverse=True)
        best = rated[0] if rated else None
        worst = rated[-1] if len(rated) > 1 and rated[-1]["stick_rate"] < rated[0]["stick_rate"] else None
        pick = lambda w: w and {"issuer_name": w["issuer_name"], "token_symbol": w["token_symbol"],
                                "n_stuck": w["n_stuck"], "n_scored": w["n_scored"]}
        rk = ranks.get(rid) or {}
        out.append({"rwa_id": rid, "symbol": (agg or latest[(rid, multi[rid][0])]).get("rwa_symbol"),
                    "rank": rk.get("rank"), "tokenized_market_cap": rk.get("tokenized_market_cap"),
                    "n_wrappers": len(rows), "wrappers": rows, "not_compared": skipped,
                    "spread_min_pct": min(spread) if spread else None, "spread_max_pct": max(spread) if spread else None,
                    "held_best": pick(best), "held_worst": pick(worst)})
    return {"n_qualifying": len(multi), "n_shown": len(out),
            "enough": len(multi) >= 3, "underlyings": out}
