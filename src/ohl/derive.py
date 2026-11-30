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
