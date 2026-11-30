"""Fault -> page: when CMC refuses a call (1006, 1008, 1009, 1014) the derived page data keeps the
last good numbers with a label, never a blank header or a crash. Bodies are the recorded fixtures."""
import json
from datetime import datetime, timezone

import httpx
import pytest
from conftest import FAKE_KEY, Replay, load
from test_publish import make_backfill

from ohl import backfill, publish, sampler
from ohl.client import CMCClient, MAP, QUOTES_HISTORICAL, QUOTES_LATEST
from ohl.store import Store

OPEN = datetime(2026, 9, 2, 15, 0, 5, tzinfo=timezone.utc)  # Wednesday, market open, after the 08-28 weekend
OK = {MAP: [(200, "map_stock.json"), (200, "map_etf.json")], QUOTES_LATEST: [(200, "quotes_ok.json")]}


def seeded(tmp_path):
    data = tmp_path / "repo" / "data"
    make_backfill(tmp_path / "bf")
    backfill.import_dir(tmp_path / "bf", data)
    return data


def sample(data, now, transport):
    client = CMCClient(FAKE_KEY, data_dir=data, transport=transport, run_credit_cap=8,
                       daily_credit_cap=400, sleep=lambda s: None, clock=lambda: now)
    return sampler.run(now, client, Store(data), force=True)


def assert_labelled(files, code, kind):
    h = files["summary.json"]["header"]
    # last good data stays on the page, labelled, with a receipt that opens
    assert h["source"] == "last_weekend" and h["n_tracked"] == 2
    assert h["receipt_id"] and f"receipts/{h['receipt_id']}.json" in files and h["as_of"]
    assert files["summary.json"]["overall"]["n_asset_weekends"] == 2
    assert [a["symbol"] for a in files["assets.json"]] == ["AAA", "BBB"]
    lf = h["last_fault"]
    assert (lf["error_code"], lf["kind"]) == (code, kind)
    assert files[f"receipts/{lf['receipt_id']}.json"]["error_code"] == code


@pytest.mark.parametrize("status,fixture,code,kind", [
    (403, "err_403_1006.json", 1006, "plan_locked"),
    (429, "err_429_1008.json", 1008, "rate_limited"),
    (429, "err_429_1009.json", 1009, "daily_cap"),
])
def test_fault_keeps_last_weekend_labelled(tmp_path, status, fixture, code, kind):
    data = seeded(tmp_path)
    rep = sample(data, OPEN, Replay({**OK, QUOTES_LATEST: [(status, fixture)]}))
    assert rep.status == kind
    assert_labelled(publish.build(data, OPEN), code, kind)


def test_fault_1014_history_window_refused_is_labelled(tmp_path):
    src, data = tmp_path / "bf", tmp_path / "repo" / "data"
    make_backfill(src)
    body = load("err_403_1014.json")
    (src / "raw" / "h0.json.gz").write_bytes(__import__("gzip").compress(json.dumps(body).encode()))
    with (src / "receipts.jsonl").open("a") as fh:
        fh.write(json.dumps({"ts": "2026-11-30T18:49:00+00:00", "endpoint": QUOTES_HISTORICAL,
                             "params": {"rwa_id": "1,2", "time_start": "2026-09-04T19:00:00Z",
                                        "time_end": "2026-09-08T16:00:00Z", "interval": "hourly"},
                             "http": 403, "error_code": "1014", "credit_count": 0, "raw": "raw/h0.json.gz"}) + "\n")
    backfill.import_dir(src, data)
    files = publish.build(data, datetime(2026, 9, 9, 15, tzinfo=timezone.utc))
    cov = {c["friday"]: c for c in files["coverage.json"]}
    assert cov["2026-09-04"]["status"] == "refused" and cov["2026-08-28"]["status"] == "ok"
    h = files["summary.json"]["header"]
    assert h["receipt_id"] and h["as_of"] and h["source"] in ("last_weekend", None)
    assert files["summary.json"]["overall"]["n_asset_weekends"] == 2  # earlier weekend still shown


def test_fault_cleared_by_next_good_sample(tmp_path):
    """A later successful sample removes the label; a live sample next to history builds without a crash."""
    data = seeded(tmp_path)
    sat = datetime(2026, 8, 29, 12, 0, 5, tzinfo=timezone.utc)  # inside the 08-28 closed window
    assert sample(data, sat, Replay({**OK, QUOTES_LATEST: [(429, "err_429_1009.json")]})).status == "daily_cap"
    later = datetime(2026, 8, 29, 13, 0, 5, tzinfo=timezone.utc)
    body = load("quotes_ok.json")
    for a in body["data"]["rwa_assets"]:
        a["rwa_id"], a["last_updated"] = {101: 1, 102: 2, 201: 3}[a["rwa_id"]], "2026-08-29T12:59:00.000Z"
        for t in a.get("tokens") or []:
            t["last_updated"] = "2026-08-29T12:59:00.000Z"

    def transport(request):
        if request.url.path == QUOTES_LATEST:
            return httpx.Response(200, json=body)
        return Replay(OK)(request)

    (data / "state" / "rwa_ids.json").unlink(missing_ok=True)
    assert sample(data, later, transport).status == "ok"
    h = publish.build(data, later)["summary.json"]["header"]
    assert h["last_fault"] is None and h["source"] == "live" and h["n_tracked"] >= 1
