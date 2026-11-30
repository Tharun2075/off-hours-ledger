"""Reference data: info / issuers/list / token links parsers, the once-a-day refresh and the issuer table."""
from datetime import timedelta

from conftest import FAKE_KEY, Replay, load

from ohl import backfill, meta, publish
from ohl.client import INFO, ISSUERS_LIST, MARKET_PAIRS, QUOTES_LATEST, CMCClient

BACKED, DINARI, ONDO, NA = ("6878977dcbbf471de3366e85", "688c6172abae9b5b9fb30359",
                            "688ca4ccabae9b5b9fb3167a", "695e11f774b54210f3b95dc3")


def client(data_dir, now, script):
    replay = Replay(script)
    return replay, CMCClient(FAKE_KEY, data_dir=data_dir, transport=replay, run_credit_cap=20,
                             daily_credit_cap=400, sleep=lambda s: None, clock=lambda: now)


def test_parse_info_casts_ids_and_keeps_nulls():
    info = meta.parse_info(load("info_ok.json"))
    assert set(info) == {3, 14, 191}
    assert info[3]["primary_exchange"] == "Nasdaq" and info[3]["industry"] == "Electronic Computers"
    assert info[191]["primary_exchange"] is None and info[191]["industry"] is None


def test_parse_issuers_and_token_links():
    iss = meta.parse_issuers(load("issuers_list_ok.json"))
    assert iss[BACKED] == {"name": "Backed Assets", "website": iss[BACKED]["website"], "num_tokens": 1218}
    assert len(iss) == 4
    links = meta.token_issuers(load("quotes_latest_tokens.json"))
    assert set(links) == {3, 14} and set(links[3]) == {BACKED, DINARI, ONDO, NA}
    assert links[14][ONDO] == "Ondo Assets"


def test_plan_locked_and_empty_bodies_parse_to_nothing():
    body = load("market_pairs_403_1006.json")
    assert meta.parse_info(body) == {} and meta.parse_issuers(body) == {} and meta.token_issuers(body) == {}


def test_refresh_runs_once_per_utc_day(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")]}
    replay, c = client(data_dir, now, script)
    assert meta.refresh(c, data_dir, [3, 14, 191], now) == []
    assert replay.paths() == [INFO, ISSUERS_LIST]
    assert replay.calls[0].url.params["rwa_id"] == "3,14,191"
    assert replay.calls[1].url.params["limit"] == "100"
    assert meta.refresh(c, data_dir, [3, 14, 191], now + timedelta(hours=3)) == []
    assert len(replay.calls) == 2  # same UTC day: no second call
    meta.refresh(c, data_dir, [3], now + timedelta(days=1))
    assert len(replay.calls) == 4


def test_refresh_reports_a_refusal_and_retries_next_run(data_dir, now):
    replay, c = client(data_dir, now, {INFO: [(403, "market_pairs_403_1006.json")]})
    notes = meta.refresh(c, data_dir, [3], now)
    assert notes and notes[0].startswith("info:")
    assert not (data_dir / "state" / "meta_day.json").exists()


def test_load_and_issuer_table_join_receipts(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              QUOTES_LATEST: [(200, "quotes_latest_tokens.json")]}
    _, c = client(data_dir, now, script)
    c.get(QUOTES_LATEST, {"rwa_id": "3,14"}, 1)
    meta.refresh(c, data_dir, [3, 14], now)
    ref = meta.load(data_dir, backfill.all_receipts(data_dir))
    assert ref["info"][14]["primary_exchange"] == "Nasdaq"
    assert len(ref["info_rids"]) == 1 and len(ref["issuer_rids"]) == 1 and set(ref["link_rid"]) == {3, 14}
    per_asset = {3: [{"stuck": True, "drift_pct": 1.0}, {"stuck": False, "drift_pct": -3.0}],
                 14: [{"stuck": True, "drift_pct": 2.0}, {"stuck": None, "drift_pct": None}]}
    rows = {r["issuer_id"]: r for r in publish.issuers(ref, per_asset)}
    b = rows[BACKED]
    assert (b["issuer_name"], b["n_tokens"], b["n_assets"], b["n_asset_weekends"]) == ("Backed Assets", 1218, 2, 4)
    assert (b["n_scored"], b["n_stuck"], b["stick_rate"]) == (3, 2, 0.6667)
    assert b["median_abs_drift_pct"] == 2.0
    assert ref["link_rid"][3] in b["receipt_ids"] and ref["issuer_rids"][0] in b["receipt_ids"]


def test_market_pairs_is_documented_as_plan_locked():
    assert MARKET_PAIRS.endswith("market-pairs/list")
    assert load("market_pairs_403_1006.json")["status"]["error_code"] in ("1006", 1006)
