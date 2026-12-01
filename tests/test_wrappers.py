"""'Same stock, different wrapper': derive.wrappers groups issuer tokens of one underlying."""
from datetime import datetime, timezone

from ohl import calendar, derive

UTC = timezone.utc
W = calendar.Window(close=datetime(2026, 12, 4, 21, 0, tzinfo=UTC), open=datetime(2026, 12, 7, 14, 30, tzinfo=UTC))


def row(rid, cid, price, ts, rc, issuer="Backed Assets", sym="X", stale=False):
    return {"rwa_id": rid, "crypto_id": cid, "rwa_symbol": f"U{rid}", "issuer_name": issuer, "symbol": sym,
            "price": price, "stale": stale, "last_updated": ts, "fetched_at": ts, "receipt_id": rc}


def test_only_underlyings_with_two_wrappers_and_market_cap_order():
    t = "2026-12-01T10:00:00+00:00"
    rows = [row(1, 0, 100, t, "a0"), row(1, 11, 101, t, "a1", "Backed", "AX"), row(1, 12, 99, t, "a2", "Ondo", "AON"),
            row(2, 21, 50, t, "b1"), row(2, 22, 51, t, "b2", "Ondo"), row(2, 23, 52, t, "b3", "Dinari"),
            row(3, 31, 10, t, "c1")]  # rwa 3 has one wrapper: excluded
    out = derive.wrappers(rows, [], {1: {"rank": 1, "tokenized_market_cap": 9e9}, 2: {"rank": 2, "tokenized_market_cap": 1e9}})
    assert out["n_qualifying"] == 2 and not out["enough"]
    assert [u["rwa_id"] for u in out["underlyings"]] == [1, 2]
    u1 = out["underlyings"][0]
    assert u1["n_wrappers"] == 2 and u1["symbol"] == "U1" and u1["rank"] == 1
    ax = next(w for w in u1["wrappers"] if w["token_symbol"] == "AX")
    assert ax["vs_median_pct"] == 1.0 and ax["receipt_id"] == "a1"
    assert ax["weekends_seen"] == 0 and ax["mean_drift_pct"] is None and ax["stick_rate"] is None


def test_top_n_cap_and_enough_flag():
    t = "2026-12-01T10:00:00+00:00"
    rows = [row(r, r * 10 + k, 1, t, f"r{r}{k}") for r in range(1, 13) for k in (1, 2)]
    out = derive.wrappers(rows, [], None, top=10)
    assert out["n_qualifying"] == 12 and out["n_shown"] == 10 and out["enough"]


def test_weekend_drift_gap_stick_and_receipts_per_wrapper():
    rows = [
        row(5, 51, 100, "2026-12-04T20:55:00+00:00", "f1"), row(5, 51, 103, "2026-12-07T13:00:00+00:00", "p1"),
        row(5, 51, 104, "2026-12-07T16:00:00+00:00", "m1"),
        row(5, 52, 100, "2026-12-04T20:55:00+00:00", "f2", "Ondo"), row(5, 52, 98, "2026-12-07T13:00:00+00:00", "p2", "Ondo"),
        row(5, 52, 101, "2026-12-07T16:00:00+00:00", "m2", "Ondo"),
    ]
    out = derive.wrappers(rows, [(None, W)])
    by = {w["crypto_id"]: w for w in out["underlyings"][0]["wrappers"]}
    a, b = by[51], by[52]
    assert a["weekends_seen"] == 1 and a["mean_drift_pct"] == 3.0 and a["last_gap_pct"] == 4.0
    assert a["n_scored"] == 1 and a["n_stuck"] == 1 and a["stick_rate"] == 1.0
    assert b["mean_drift_pct"] == -2.0 and b["last_gap_pct"] == 1.0 and b["stick_rate"] == 0.0  # weekend dip reversed
    assert a["weekend_receipt_ids"] == ["f1", "m1", "p1"] and a["receipt_id"] == "m1"


def test_stale_and_priceless_rows_never_count():
    t = "2026-12-01T10:00:00+00:00"
    rows = [row(6, 61, None, t, "x"), row(6, 62, 5, t, "y"), row(6, 63, 5, "2026-12-04T20:00:00+00:00", "z", stale=True)]
    out = derive.wrappers(rows, [(None, W)])
    u = out["underlyings"][0]
    assert u["n_wrappers"] == 2 and all(w["weekends_seen"] == 0 for w in u["wrappers"])
    assert next(w for w in u["wrappers"] if w["crypto_id"] == 63)["vs_median_pct"] is None


def test_vs_median_ignores_one_odd_token():
    t = "2026-12-01T10:00:00+00:00"
    rows = [row(1, 0, 300, t, "a0"), row(1, 11, 90, t, "a1", "Backed", "AX"), row(1, 12, 91, t, "a2", "Ondo", "AON"),
            row(1, 13, 89, t, "a3", "Dinari", "AD"), row(1, 14, 720, t, "a4", "Backpack", "AB")]
    out = derive.wrappers(rows, [], {1: {"rank": 1, "tokenized_market_cap": 9e9}})
    w = {x["token_symbol"]: x["vs_median_pct"] for x in out["underlyings"][0]["wrappers"]}
    assert abs(w["AX"]) < 2 and abs(w["AD"]) < 2 and w["AB"] > 500  # median 90.5, not pulled up by 720
