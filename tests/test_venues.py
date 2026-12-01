"""Venue join: names, spread math, missing names, the 1006 path and the December budget."""
import re
import statistics
from pathlib import Path

import pytest

from conftest import FAKE_KEY, Replay, load
from ohl import backfill, cli, venues
from ohl.client import EXCHANGE_MAP, MARKET_PAIRS, CMCClient

DOCS = Path(__file__).parents[1] / "docs"


@pytest.fixture(autouse=True)
def _no_env_switch(monkeypatch):
    monkeypatch.delenv("OHL_VENUES", raising=False)
    monkeypatch.delenv("OHL_RUN_CREDIT_CAP", raising=False)
    monkeypatch.delenv("OHL_DAILY_CREDIT_CAP", raising=False)


def _row():
    names = venues.exchange_names(load("exchange_map_real.json"))
    pairs = venues.parse_pairs(load("market_pairs_ok.json"))
    return venues.token_row("NVDA", 2, pairs, names, "rid123", "2026-12-01T12:00:00Z")


def test_exchange_map_names_from_real_body():
    names = venues.exchange_names(load("exchange_map_real.json"))
    assert names[270] == "Binance" and names[24] == "Kraken" and names[294] == "OKX"


def test_pairs_without_usd_quote_are_left_out():
    ids = [p["exchange_id"] for p in venues.parse_pairs(load("market_pairs_ok.json"))]
    assert 99999 not in ids and ids.count(270) == 2


def test_join_keeps_busiest_pair_per_venue_and_receipt():
    row = _row()
    by = {v["venue"]: v for v in row["venues"]}
    assert row["n_venues"] == 4 and row["receipt_id"] == "rid123"
    assert by["Binance"]["price"] == 211.33  # the USDT pair, not the thinner USDC one
    assert by["Binance"]["market_pair"] == "NVDAX/USDT"
    assert [v["venue"] for v in row["venues"]][0] == "Binance"  # busiest venue first


def test_spread_math():
    row = _row()
    prices = [211.33, 210.80, 212.40, 211.90]
    med = statistics.median(prices)
    assert row["median_price"] == pytest.approx(211.615)
    assert row["spread_pct"] == round((212.40 - 210.80) / med * 100, 3) == 0.756
    # Kraken is 0.815 below the median, OKX 0.785 above: the furthest venue is Kraken
    assert row["furthest"] == {"venue": "Kraken", "price": 210.80, "off_pct": round((210.80 - med) / med * 100, 3)}
    assert row["reference"] == "venue median"


def test_missing_venue_name_is_labelled_not_invented():
    v = next(v for v in _row()["venues"] if v["exchange_id"] == 424242)
    assert v["venue"] == "venue #424242" and v["name_missing"] is True


def test_one_venue_has_no_spread():
    pairs = [p for p in venues.parse_pairs(load("market_pairs_ok.json")) if p["exchange_id"] == 24]
    row = venues.token_row("NVDA", 2, pairs, {}, "r", "t")
    assert row["n_venues"] == 1 and row["spread_pct"] is None and row["furthest"] is None


def _client(data_dir, now, mp):
    t = Replay({EXCHANGE_MAP: [(200, "exchange_map_real.json")], MARKET_PAIRS: mp})
    return CMCClient(FAKE_KEY, data_dir=data_dir, transport=t, sleep=lambda s: None, clock=lambda: now), t


def test_off_by_default_makes_no_call(data_dir, now):
    c, t = _client(data_dir, now, [(200, "market_pairs_ok.json")])
    assert venues.run(c, data_dir, now) == [] and t.calls == []


def test_1006_is_recorded_once_and_never_retried(data_dir, now):
    venues.set_enabled(data_dir, True)
    c, t = _client(data_dir, now, [(403, "market_pairs_403_1006.json")])
    notes = venues.run(c, data_dir, now)
    assert any("plan-locked" in n for n in notes)
    assert t.paths().count(MARKET_PAIRS) == 1  # stopped at the first refusal, not 10 calls
    c2, t2 = _client(data_dir, now, [(403, "market_pairs_403_1006.json")])
    assert venues.run(c2, data_dir, now) == ["venues: skipped, market-pairs plan-locked on a unknown-credit plan"]
    assert t2.calls == []
    out = venues.derive(data_dir, backfill.all_receipts(data_dir))
    assert out["status"] == "plan_locked" and out["error_code"] == 1006 and out["http"] == 403
    assert out["receipt_id"] and out["tokens"] == []
    assert out["map_receipt_id"] and out["n_exchanges"] > 0  # the venue-name map still reaches the drawer


def test_upgrade_lifts_the_lock_once_per_key_reading(data_dir, now, monkeypatch):
    venues.set_enabled(data_dir, True)
    c, _ = _client(data_dir, now, [(403, "market_pairs_403_1006.json")])
    venues.run(c, data_dir, now)
    monkeypatch.setattr(venues.meta, "load", lambda *a: {"key_usage": {"month_limit": 110000, "receipt_id": "k1"}})
    c2, t2 = _client(data_dir, now, [(403, "market_pairs_403_1006.json")])
    venues.run(c2, data_dir, now)
    assert t2.paths().count(MARKET_PAIRS) == 1  # one try after the plan change
    c3, t3 = _client(data_dir, now, [(403, "market_pairs_403_1006.json")])
    assert "still plan-locked" in venues.run(c3, data_dir, now)[0] and t3.calls == []


def test_ok_run_derives_every_token_with_receipts(data_dir, now):
    venues.set_enabled(data_dir, True)
    c, t = _client(data_dir, now, [(200, "market_pairs_ok.json")])
    notes = venues.run(c, data_dir, now)
    assert t.paths().count(EXCHANGE_MAP) == 1 and notes[-1] == "venues: 10 token(s)"
    out = venues.derive(data_dir, backfill.all_receipts(data_dir))
    assert out["status"] == "ok" and len(out["tokens"]) == 10 and out["map_receipt_id"]
    assert all(tok["receipt_id"] and tok["spread_pct"] == 0.756 for tok in out["tokens"])
    c2, t2 = _client(data_dir, now, [(200, "market_pairs_ok.json")])
    assert venues.run(c2, data_dir, now) == [] and t2.calls == []  # nothing due within 6 h, map cached today


def test_run_respects_the_run_cap(data_dir, now):
    venues.set_enabled(data_dir, True)
    c, t = _client(data_dir, now, [(200, "market_pairs_ok.json")])
    c.run_credit_cap = 3
    venues.run(c, data_dir, now)
    assert len(t.calls) <= 3 and c.spent <= 3


def test_december_budget_stays_under_basic():
    assert venues.month_credits(2026, 12) == 41 * 31 == 1271
    planned = 6511 + venues.month_credits(2026, 12)
    assert planned == 7782 < venues.BASIC_LIMIT
    text = (DOCS / "BUDGET.md").read_text()
    assert "1,271" in text and "7,782" in text
    assert re.search(r"6,356 \+ 155\) \| \*\*6,511\*\*", text)


def test_cli_switch(data_dir, capsys):
    cli.main(["--data", str(data_dir), "venues", "--enable"])
    assert venues.enabled(data_dir)
    cli.main(["--data", str(data_dir), "venues", "--disable"])
    assert not venues.enabled(data_dir)
    assert '"status": "off"' in capsys.readouterr().out
