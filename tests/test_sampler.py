"""T3: fault replay on recorded fixtures (429/1008, 1009, 1011, 403/1006, stale, budget, lock)."""
import gzip
import json

from conftest import FAKE_KEY, Replay

from ohl import sampler
from ohl.client import CMCClient, MAP, QUOTES_LATEST
from ohl.store import Store

OK_SCRIPT = {
    MAP: [(200, "map_stock.json"), (200, "map_etf.json")],
    QUOTES_LATEST: [(200, "quotes_ok.json")],
}


def make(data_dir, now, script, run_cap=8, daily_cap=400):
    replay = Replay(script)
    sleeps = []
    store = Store(data_dir)
    client = CMCClient(
        FAKE_KEY,
        data_dir=data_dir,
        transport=replay,
        run_credit_cap=run_cap,
        daily_credit_cap=daily_cap,
        sleep=sleeps.append,
        clock=lambda: now,
    )
    return replay, sleeps, store, client


def receipts(data_dir):
    out = []
    for p in sorted((data_dir / "receipts").rglob("*.jsonl")):
        out += [json.loads(line) for line in p.read_text().splitlines()]
    return out


def snapshots(data_dir):
    return sorted((data_dir / "snapshots").rglob("*.json"))


def test_happy_path_writes_snapshot_rows_and_receipts(data_dir, now):
    replay, _, store, client = make(data_dir, now, OK_SCRIPT)
    rep = sampler.run(now, client, store)
    assert rep.status == "ok"
    snaps = snapshots(data_dir)
    assert [s.relative_to(data_dir / "snapshots").as_posix() for s in snaps] == ["2025/12/06/1200.json"]
    snap = json.loads(snaps[0].read_text())
    # 3 assets with tokens -> 3 aggregate rows + 4 token rows
    assert len(snap["rows"]) == 7
    assert {r["rwa_id"] for r in snap["rows"]} == {101, 102, 201}
    assert all(r["fetched_at"] == "2025-12-06T12:00:05Z" for r in snap["rows"])
    # one quotes call covers every asset (one identifier type per request)
    q = [c for c in replay.calls if c.url.path == QUOTES_LATEST]
    assert len(q) == 1 and q[0].url.params["rwa_id"] == "101,102,201"
    rec = receipts(data_dir)
    assert [r["endpoint"] for r in rec] == [MAP, MAP, QUOTES_LATEST]
    for r in rec:
        assert {"endpoint", "params", "http_status", "error_code", "credit_count", "ts", "raw_path"} <= r.keys()
        assert (data_dir.parent / r["raw_path"]).exists()
    assert sum(r["credit_count"] for r in rec) == 1
    assert store.count_rows() == 7


def test_stale_rows_are_flagged(data_dir, now):
    _, _, store, client = make(data_dir, now, OK_SCRIPT)
    sampler.run(now, client, store)
    rows = json.loads(snapshots(data_dir)[0].read_text())["rows"]
    stale = {r["symbol"] for r in rows if r["stale"]}
    assert stale == {"SPY", "SPYx"}  # last_updated 45 min before the fetch
    assert all(r["stale_minutes"] is not None for r in rows)


def test_429_1008_backs_off_then_succeeds(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(429, "err_429_1008.json"), (200, "quotes_ok.json")]}
    _, sleeps, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "ok"
    assert sleeps == [60]
    assert len(snapshots(data_dir)) == 1


def test_429_1008_twice_writes_nothing(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(429, "err_429_1008.json")]}
    _, sleeps, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "rate_limited"
    assert snapshots(data_dir) == []
    assert store.count_rows() == 0
    # each attempt still leaves a receipt
    assert [r["error_code"] for r in receipts(data_dir) if r["endpoint"] == QUOTES_LATEST] == [1008, 1008]


def test_1009_daily_cap_stops_run(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(429, "err_429_1009.json")]}
    _, sleeps, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "daily_cap"
    assert sleeps == []
    assert snapshots(data_dir) == []


def test_1011_ip_limit_stops_run(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(429, "err_429_1011.json")]}
    _, _, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "ip_limit"
    assert snapshots(data_dir) == []


def test_403_1006_marks_plan_locked_and_skips_next_run(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(403, "err_403_1006.json")]}
    replay, _, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "plan_locked"
    locked = json.loads((data_dir / "state" / "plan_locked.json").read_text())
    assert QUOTES_LATEST in locked
    replay2, _, store2, client2 = make(data_dir, now, script)
    rep2 = sampler.run(now, client2, store2)
    assert rep2.status == "plan_locked"
    assert QUOTES_LATEST not in replay2.paths()  # skipped, no request made


def test_run_credit_cap_blocks_call(data_dir, now):
    replay, _, store, client = make(data_dir, now, OK_SCRIPT, run_cap=0)
    rep = sampler.run(now, client, store)
    assert rep.status == "budget"
    assert QUOTES_LATEST not in replay.paths()  # map is free, quotes is not
    assert snapshots(data_dir) == []


def test_daily_credit_cap_counts_earlier_receipts(data_dir, now):
    _, _, store, client = make(data_dir, now, OK_SCRIPT, daily_cap=1)
    assert sampler.run(now, client, store).status == "ok"  # spends 1
    replay2, _, store2, client2 = make(data_dir, now, OK_SCRIPT, daily_cap=1)
    assert sampler.run(now, client2, store2, force=True).status == "budget"
    assert QUOTES_LATEST not in replay2.paths()


def test_overlapping_run_exits_without_writing(data_dir, now):
    _, _, store, client = make(data_dir, now, OK_SCRIPT)
    with store.lock() as got:
        assert got
        rep = sampler.run(now, client, store)
    assert rep.status == "locked" and rep.exit_code == 0
    assert snapshots(data_dir) == [] and receipts(data_dir) == []


def test_string_error_code_is_success(data_dir, now):
    script = {**OK_SCRIPT, QUOTES_LATEST: [(200, "quotes_v3_string_code.json")]}
    _, _, store, client = make(data_dir, now, script)
    rep = sampler.run(now, client, store)
    assert rep.status == "ok"
    assert receipts(data_dir)[-1]["error_code"] == 0


def test_key_never_written(data_dir, now):
    _, _, store, client = make(data_dir, now, OK_SCRIPT)
    sampler.run(now, client, store)
    for p in data_dir.rglob("*"):
        if p.is_file():
            raw = p.read_bytes()
            if p.suffix == ".gz":
                raw = gzip.decompress(raw)
            assert FAKE_KEY.encode() not in raw, p


def test_skip_mode_makes_no_calls(data_dir):
    from datetime import datetime, timezone

    tue = datetime(2025, 12, 9, 3, 20, tzinfo=timezone.utc)
    replay, _, store, client = make(data_dir, tue, OK_SCRIPT)
    rep = sampler.run(tue, client, store)
    assert rep.status == "skip" and replay.calls == []


def test_map_pages_at_250_and_never_sends_a_bigger_limit(data_dir, now):
    """Live 2026-11-30: map with limit=500 -> 400/4001 "Must be an integer between 1 and 250"."""
    import httpx

    sent = []
    total = {"stock": 260, "etf": 3}

    def transport(request):
        q = request.url.params
        if request.url.path == QUOTES_LATEST:
            return httpx.Response(200, json={"status": {"error_code": 0, "credit_count": 1}, "data": {"rwa_assets": []}})
        limit, start = int(q["limit"]), int(q["start"])
        sent.append((q["asset_type"], start, limit))
        if limit > 250:
            return httpx.Response(400, json={"status": {"error_code": 4001, "credit_count": 0,
                                  "error_message": "limit: '500' is not valid. Must be an integer between 1 and 250."}})
        n = max(0, min(limit, total[q["asset_type"]] - start + 1))
        page = [{"rwa_id": start + i + (0 if q["asset_type"] == "stock" else 10_000), "has_tokens": True} for i in range(n)]
        return httpx.Response(200, json={"status": {"error_code": 0, "credit_count": 0}, "data": {"rwa_assets": page}})

    client = CMCClient(FAKE_KEY, data_dir=data_dir, transport=transport, clock=lambda: now)
    ids, err = sampler.refresh_ids(client, Store(data_dir), now)
    assert err is None
    assert len(ids) == 263
    assert sent == [("stock", 1, 250), ("stock", 251, 250), ("etf", 1, 250)]
