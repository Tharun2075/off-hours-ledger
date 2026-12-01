"""Backfill import + `ohl derive`: the DATA-CONTRACT files from a small fake backfill dir."""
import gzip
import json
from datetime import datetime, timezone

from ohl import backfill, cli, publish

NOW = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)  # after the 2026-08-28 weekend


def _quotes(prices):
    return [{"timestamp": ts, "average_tokenized_price": p} for ts, p in prices]


def make_backfill(root):
    """One historical call for the 2026-08-28 weekend (XNYS close 20:00 UTC, open Mon 13:30 UTC)."""
    raw = root / "raw"
    raw.mkdir(parents=True)
    body = {"status": {"error_code": "0", "credit_count": 1}, "data": {"rwa_assets": [
        {"rwa_id": 1, "name": "Alpha", "symbol": "AAA", "slug": "a", "asset_type": "stock", "has_tokens": True,
         "quotes": _quotes([("2026-08-28T19:00:00.000Z", 100.0), ("2026-08-29T12:00:00.000Z", 103.0),
                            ("2026-08-31T13:00:00.000Z", 104.0), ("2026-08-31T15:00:00.000Z", 102.0)])},
        {"rwa_id": 2, "name": "Beta", "symbol": "BBB", "slug": "b", "asset_type": "etf", "has_tokens": True,
         "quotes": _quotes([("2026-08-28T19:00:00.000Z", 50.0), ("2026-08-30T12:00:00.000Z", 50.0),
                            ("2026-08-31T13:00:00.000Z", 50.0), ("2026-08-31T15:00:00.000Z", 49.0)])},
    ]}}
    (raw / "h1.json.gz").write_bytes(gzip.compress(json.dumps(body).encode()))
    rec = {"ts": "2026-11-30T18:30:00+00:00", "endpoint": "/v5/real-world-assets/quotes/historical",
           "params": {"rwa_id": "1,2,3", "time_start": "2026-08-28T19:00:00Z", "time_end": "2026-08-31T16:00:00Z",
                      "interval": "hourly", "skip_invalid": "true"},
           "http": 200, "error_code": "0", "credit_count": 1, "raw": "raw/h1.json.gz"}
    (root / "receipts.jsonl").write_text(json.dumps(rec) + "\n")
    (root / "map.json").write_text(json.dumps({"data": [{"rwa_id": 1, "has_tokens": True},
                                                        {"rwa_id": 2, "has_tokens": True},
                                                        {"rwa_id": 3, "has_tokens": False}]}))


def test_import_is_idempotent_and_adds_receipt_id(tmp_path):
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    make_backfill(src)
    assert backfill.import_dir(src, data) == {"added": 1, "total": 1}
    assert backfill.import_dir(src, data) == {"added": 0, "total": 1}
    rec = json.loads((data / "receipts" / "backfill.jsonl").read_text())
    assert rec["raw_path"] == "data/raw/backfill/h1.json.gz" and len(rec["receipt_id"]) == 12
    assert rec["credit_count"] == 1 and rec["params"]["interval"] == "hourly"


def test_derive_writes_contract(tmp_path, monkeypatch, capsys):
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    make_backfill(src)
    backfill.import_dir(src, data)
    files = publish.build(data, NOW)
    a1 = files["asset/1.json"]["weekends"][0]
    assert a1["fri_close"] == 100.0 and a1["pre_open"] == 104.0 and a1["post_open"] == 102.0
    assert a1["drift_pct"] == 4.0 and a1["gap_pct"] == 2.0 and a1["stuck"] is True
    assert a1["closed_band"] == {"start": "2026-08-28T20:00:00Z", "end": "2026-08-31T13:30:00Z"}
    a2 = files["asset/2.json"]["weekends"][0]
    assert a2["drift_pct"] == 0.0 and a2["stuck"] is None  # flat weekend is not scored
    s = files["summary.json"]
    assert s["overall"]["n_asset_weekends"] == 2 and s["overall"]["stick_rate"] == 1.0
    assert s["weekends"] == [{"friday": "2026-08-28", "monday": "2026-08-31", "n_assets": 2, "n_scored": 1,
                              "n_stuck": 1, "stick_rate": 1.0, "median_drift_pct": 2.0, "source": "backfill"}]
    # no live snapshot yet: header falls back to the last weekend, never null/0 when data exists
    h = s["header"]
    assert h["n_tracked"] == 2 and h["source"] == "last_weekend"
    assert h["receipt_id"] == a1["receipt_ids"][0] and f"receipts/{h['receipt_id']}.json" in files
    assert h["as_of"] == files[f"receipts/{h['receipt_id']}.json"]["ts"]
    assert files["issuers.json"] == []  # issuers come only from live tokens[]
    rid = a1["receipt_ids"][0]
    assert files[f"receipts/{rid}.json"]["raw_url"].endswith("data/raw/backfill/h1.json.gz")
    cov = files["coverage.json"][0]
    assert (cov["n_asked"], cov["n_asked_has_tokens"], cov["n_ge2_points"], cov["n_changed"]) == (3, 2, 2, 1)
    assert (cov["status"], cov["n_refused"]) == ("ok", 0)
    assert [a["symbol"] for a in files["assets.json"]] == ["AAA", "BBB"]
    text = json.dumps(files).lower()
    for word in ("buy", "sell", "hold"):
        assert f'"{word}' not in text

    # second run with no new data rewrites nothing
    monkeypatch.setenv("OHL_DATA_DIR", str(data))
    assert cli.main(["derive"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["written"] > 0
    cli.main(["derive"])
    assert json.loads(capsys.readouterr().out)["written"] == 0


def test_coverage_marks_refused_weekend(tmp_path):
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    make_backfill(src)
    # a refused (403/1014) call for the 2026-09-04 weekend, like the windows Basic does not serve
    old = {"ts": "2026-11-30T18:49:00+00:00", "endpoint": "/v5/real-world-assets/quotes/historical",
           "params": {"rwa_id": "1,2", "time_start": "2026-09-04T19:00:00Z", "time_end": "2026-09-08T16:00:00Z",
                      "interval": "hourly", "skip_invalid": "true"},
           "http": 403, "error_code": "1014", "credit_count": 0, "raw": "raw/h0.json.gz"}
    (src / "raw" / "h0.json.gz").write_bytes(gzip.compress(b'{"status": {"error_code": "1014"}}'))
    with (src / "receipts.jsonl").open("a") as fh:
        fh.write(json.dumps(old) + "\n")
    backfill.import_dir(src, data)
    cov = {c["friday"]: c for c in publish.build(data, datetime(2026, 9, 10, tzinfo=timezone.utc))["coverage.json"]}
    assert (cov["2026-09-04"]["status"], cov["2026-09-04"]["n_refused"], cov["2026-09-04"]["n_asked"]) == ("refused", 2, 0)
    assert cov["2026-08-28"]["status"] == "ok"


def test_backfill_cli_respects_budget(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CMC_API_KEY", "")
    assert cli.main(["--data", str(tmp_path), "backfill", "--friday", "2026-08-28", "--ids", "1"]) == 0
    assert "nothing fetched" in capsys.readouterr().out


def test_history_patch_counts_as_backfill_not_live():
    from ohl.publish import is_history
    assert is_history({"raw_path": "data/raw/2026/11/30/184708-v5-real-world-assets-quotes-historical-0.json.gz",
                       "endpoint": "/v5/real-world-assets/quotes/historical"})
    assert is_history({"raw_path": "data/raw/backfill/x.json.gz"})
    assert not is_history({"raw_path": "data/raw/2026/12/01/000000-v5-real-world-assets-quotes-latest-0.json.gz",
                           "endpoint": "/v5/real-world-assets/quotes/latest"})


def test_weeknights_two_night_fixture(tmp_path):
    """Two weeknights (XNYS close 21:00 UTC, open 14:30 UTC in November) with a known answer."""
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    raw = src / "raw"
    raw.mkdir(parents=True)
    body = {"status": {"error_code": "0", "credit_count": 1}, "data": {"rwa_assets": [
        # night 1: 100 -> 102 overnight (+2%), 101 after the open: held. night 2: 101 -> 99 (-1.98%), 102: reversed.
        {"rwa_id": 1, "name": "Alpha", "symbol": "AAA", "asset_type": "stock", "quotes": _quotes([
            ("2026-11-16T20:00:00.000Z", 100.0), ("2026-11-17T03:00:00.000Z", 102.0),
            ("2026-11-17T15:30:00.000Z", 101.0), ("2026-11-17T20:00:00.000Z", 101.0),
            ("2026-11-18T03:00:00.000Z", 99.0), ("2026-11-18T15:30:00.000Z", 102.0)])},
        # flat night: counted as an asset-night, not scored
        {"rwa_id": 2, "name": "Beta", "symbol": "BBB", "asset_type": "etf", "quotes": _quotes([
            ("2026-11-16T20:00:00.000Z", 50.0), ("2026-11-17T03:00:00.000Z", 50.0),
            ("2026-11-17T15:30:00.000Z", 51.0)])},
    ]}}
    (raw / "n1.json.gz").write_bytes(gzip.compress(json.dumps(body).encode()))
    rec = {"ts": "2026-11-30T18:50:00+00:00", "endpoint": "/v5/real-world-assets/quotes/historical",
           "params": {"rwa_id": "1,2", "time_start": "2026-11-16T20:00:00Z", "time_end": "2026-11-18T16:00:00Z",
                      "interval": "hourly"}, "http": 200, "error_code": "0", "credit_count": 1,
           "raw": "raw/n1.json.gz"}
    (src / "receipts.jsonl").write_text(json.dumps(rec) + "\n")
    backfill.import_dir(src, data)
    files = publish.build(data, datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc))
    nt = files["summary.json"]["weeknights"]
    rid = backfill.all_receipts(data)[0]["receipt_id"]
    assert nt == {"n_nights": 2, "n_asset_nights": 3, "n_scored": 2, "n_stuck": 1, "stick_rate": 0.5,
                  "median_abs_drift_pct": 1.98, "first_night": "2026-11-16", "last_night": "2026-11-17",
                  "receipt_id": rid}
    assert f"receipts/{rid}.json" in files
    assert files["summary.json"]["overall"]["n_asset_weekends"] == 0  # weekends stay separate


def _live(ts, ok=True, history=False):
    return {"receipt_id": "r" + ts[8:10] + ts[11:13] + ts[14:16] + ts[17:19], "ts": ts, "endpoint": "/v5/real-world-assets/quotes/latest", "http_status": 200 if ok else 403,
            "error_code": "0" if ok else "1006",
            "raw_path": "data/raw/backfill/x.json.gz" if history else "data/raw/2026/12/01/x.json.gz"}


def test_plan_names_by_credit_limit(tmp_path):
    for limit, name in ((15000, "Basic"), (30000, "Startup (hackathon)"), (None, "unknown"), (500, "unknown")):
        assert publish.plan(tmp_path, [], {"month_limit": limit}, NOW)["name"] == name
    assert publish.plan(tmp_path, [], None, NOW)["name"] == "unknown"


def test_plan_counts_runs_not_chunk_calls(tmp_path):
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    recs = [_live("2026-11-30T19:21:54Z"), _live("2026-11-30T19:21:58Z"),      # run 1 (two chunks)
            _live("2026-12-01T01:11:02Z"), _live("2026-12-01T01:11:05Z"), _live("2026-12-01T01:11:09Z"),
            _live("2026-12-01T11:41:00Z"), _live("2026-12-01T11:50:00Z", ok=False),   # refused call is no sample
            _live("2026-12-01T11:45:00Z", history=True)]                       # backfill is no sample
    p = publish.plan(tmp_path, recs, {"month_limit": 15000}, now)
    assert p == {"name": "Basic", "credit_limit_monthly": 15000, "since": "2026-11-30T19:21:54Z",
                 "last_sample_at": "2026-12-01T11:41:00Z", "last_sample_receipt_id": "r01114100",
                 "samples_last_24h": 3}


def test_plan_since_survives_in_state_and_resets_on_change(tmp_path):
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    recs = [_live("2026-11-30T19:21:54Z"), _live("2026-12-01T11:41:00Z")]
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "plan_since.json").write_text('{"name": "Startup (hackathon)", "since": "2026-11-20T00:00:00Z"}')
    assert publish.plan(tmp_path, recs, {"month_limit": 30000}, now)["since"] == "2026-11-20T00:00:00Z"
    # plan changed to Basic: since = the first sample seen on it
    assert publish.plan(tmp_path, recs, {"month_limit": 15000}, now)["since"] == "2026-12-01T11:41:00Z"


def test_write_keeps_plan_state_file_idempotent(tmp_path):
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    make_backfill(src)
    backfill.import_dir(src, data)
    publish.write(data, NOW)
    assert publish.build(data, NOW)["summary.json"]["header"]["plan"]["name"] == "unknown"  # no key info yet
    assert not (data / "state" / "plan_since.json").exists()
