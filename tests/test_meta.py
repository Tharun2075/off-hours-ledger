"""Reference data: info / issuers/list / token links parsers, the once-a-day refresh and the issuer table."""
from datetime import timedelta

from conftest import FAKE_KEY, Replay, load

from ohl import backfill, meta, publish
from ohl.client import INFO, ISSUERS_LIST, KEY_INFO, MARKET_PAIRS, QUOTES_LATEST, CMCClient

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
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              KEY_INFO: [(200, "key_info.json")]}
    replay, c = client(data_dir, now, script)
    assert meta.refresh(c, data_dir, [3, 14, 191], now) == []
    assert replay.paths() == [INFO, ISSUERS_LIST, KEY_INFO]
    assert replay.calls[0].url.params["rwa_id"] == "3,14,191"
    assert replay.calls[1].url.params["limit"] == "100"
    assert meta.refresh(c, data_dir, [3, 14, 191], now + timedelta(hours=3)) == []
    assert len(replay.calls) == 3  # same UTC day: no second call
    meta.refresh(c, data_dir, [3], now + timedelta(days=1))
    assert len(replay.calls) == 6


def test_refresh_reports_a_refusal_and_retries_next_run(data_dir, now):
    replay, c = client(data_dir, now, {INFO: [(403, "market_pairs_403_1006.json")]})
    notes = meta.refresh(c, data_dir, [3], now)
    assert notes and notes[0].startswith("info:")
    assert not (data_dir / "state" / "meta_day.json").exists()


def test_load_and_issuer_table_join_receipts(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              QUOTES_LATEST: [(200, "quotes_latest_tokens.json")], KEY_INFO: [(200, "key_info.json")]}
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


def test_key_info_parses_the_recorded_body():
    u = meta.parse_key_info(load("key_info.json"))
    assert (u["month_used"], u["month_left"], u["month_limit"]) == (3281, 11719, 15000)
    assert u["reset"].startswith("2026-12-01")
    assert meta.parse_key_info(load("market_pairs_403_1006.json")) == {}


def test_key_info_reaches_the_page_header_with_its_receipt(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              KEY_INFO: [(200, "key_info.json")]}
    _, c = client(data_dir, now, script)
    meta.refresh(c, data_dir, [3], now)
    recs = backfill.all_receipts(data_dir)
    u = meta.load(data_dir, recs)["key_usage"]
    rid = next(r["receipt_id"] for r in recs if r["endpoint"] == KEY_INFO)
    assert u["receipt_id"] == rid and u["month_used"] == 3281
    assert next(r for r in recs if r["endpoint"] == KEY_INFO)["credit_count"] == 0


def test_refused_key_info_leaves_no_usage_and_does_not_block_the_day(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              KEY_INFO: [(403, "market_pairs_403_1006.json")]}
    _, c = client(data_dir, now, script)
    notes = meta.refresh(c, data_dir, [3], now)
    assert notes and notes[0].startswith("key/info:")
    assert (data_dir / "state" / "meta_day.json").exists()
    assert meta.load(data_dir, backfill.all_receipts(data_dir))["key_usage"] is None


# ---- /v5/real-world-assets/assets/list and the single-issuer call (gap: interesting use) ----
from ohl.client import ASSETS_LIST, ISSUER  # noqa: E402


def test_parse_assets_list_ranks_and_skips_null_ids():
    ranks = meta.parse_assets_list(load("assets_list_ok.json"))
    assert set(ranks) == {1, 2, 3, 4, 7}  # the null-rwa_id row is dropped
    assert ranks[3]["rank"] == 2 and ranks[1]["rank"] == 1
    assert meta.parse_assets_list(load("market_pairs_403_1006.json")) == {}


def test_parse_issuer_lists_linked_tokens():
    d = meta.parse_issuer(load("issuer_ok.json"))
    assert d["issuer_id"] == BACKED and d["name"] == "Backed Assets" and d["num_tokens"] == 1218
    assert [t["symbol"] for t in d["tokens"]] == ["COINX", "NVDAX", "AAPLX", "MSTRX"]
    assert d["tokens"][2]["crypto_id"] == 36994 and d["tokens"][2]["rwa_id"] == 3
    assert meta.parse_issuer(load("market_pairs_403_1006.json")) is None


def test_refresh_extra_once_a_day_then_load_exposes_ranks_and_issuer_detail(data_dir, now):
    script = {INFO: [(200, "info_ok.json")], ISSUERS_LIST: [(200, "issuers_list_ok.json")],
              KEY_INFO: [(200, "key_info.json")], ASSETS_LIST: [(200, "assets_list_ok.json")],
              ISSUER: [(200, "issuer_ok.json")] * 8}
    replay, c = client(data_dir, now, script)
    meta.refresh(c, data_dir, [3, 14, 191], now)
    assert meta.refresh_extra(c, data_dir, now) == []
    paths = replay.paths()[3:]
    assert paths[0] == ASSETS_LIST and set(paths[1:]) == {ISSUER} and len(paths) == 5  # list + 4 issuers
    assert replay.calls[3].url.params["limit"] == "250"
    assert meta.refresh_extra(c, data_dir, now + timedelta(hours=2)) == []
    assert len(replay.calls) == 8  # same UTC day: nothing new
    ref = meta.load(data_dir, backfill.all_receipts(data_dir))
    assert ref["ranks"][3]["rank"] == 2 and ref["rank_rid"]
    assert ref["issuer_detail"][BACKED]["receipt_id"] and len(ref["issuer_detail"][BACKED]["tokens"]) == 4


def test_refresh_extra_respects_the_run_credit_cap(data_dir, now):
    replay = Replay({ASSETS_LIST: [(200, "assets_list_ok.json")], ISSUER: [(200, "issuer_ok.json")] * 8})
    c = CMCClient(FAKE_KEY, data_dir=data_dir, transport=replay, run_credit_cap=1,
                  daily_credit_cap=400, sleep=lambda s: None, clock=lambda: now)
    meta.refresh_extra(c, data_dir, now)
    assert len(replay.calls) <= 1 and c.spent <= 1
