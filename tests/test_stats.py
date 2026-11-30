"""T5: a 4-weekend fixture gives stick rate 50% with exact gap signs."""
from datetime import datetime, timedelta, timezone

import pytest

from ohl import stats

FRI = [datetime(2025, 11, 7, 21, tzinfo=timezone.utc) + timedelta(days=7 * i) for i in range(4)]

# (fri_close, last_pre_open, monday_open) per weekend
PRICES = [
    (100.0, 103.0, 102.0),  # drift +3%, gap +2%  -> stuck
    (100.0, 102.0, 99.0),   # drift +2%, gap -1%  -> faded
    (200.0, 196.0, 194.0),  # drift -2%, gap -3%  -> stuck
    (50.0, 49.0, 50.5),     # drift -2%, gap +1%  -> faded
]


def fixture_weekends():
    out = []
    for fri, (c, pre, mon) in zip(FRI, PRICES):
        out.append(
            stats.Weekend(
                key="TSLAx|Backed",
                fri_close_ts=fri,
                fri_close=c,
                pre_open_ts=fri + timedelta(days=2, hours=17),
                pre_open=pre,
                mon_open_ts=fri + timedelta(days=2, hours=17, minutes=45),
                mon_open=mon,
            )
        )
    return out


def test_drift_and_gap_values():
    w = fixture_weekends()
    assert [round(x.drift, 4) for x in w] == [0.03, 0.02, -0.02, -0.02]
    assert [round(x.gap, 4) for x in w] == [0.02, -0.01, -0.03, 0.01]


def test_gap_signs_exact():
    assert [stats.sign(x.gap) for x in fixture_weekends()] == [1, -1, -1, 1]


def test_stuck_flags():
    assert [x.stuck for x in fixture_weekends()] == [True, False, True, False]


def test_stick_rate_is_50_percent():
    r = stats.stick_rate(fixture_weekends())
    assert r.scored == 4
    assert r.stuck == 2
    assert r.rate == pytest.approx(0.5)


def test_flat_weekend_is_not_scored():
    w = fixture_weekends()[0]
    flat = stats.Weekend(**{**w.__dict__, "pre_open": 100.0, "mon_open": 101.0})
    assert flat.stuck is None
    r = stats.stick_rate([flat])
    assert r.scored == 0 and r.rate is None


def test_missing_price_is_not_scored():
    w = fixture_weekends()[0]
    gone = stats.Weekend(**{**w.__dict__, "mon_open": None})
    assert gone.gap is None and gone.stuck is None


def test_drift_from_series():
    # Build a weekend from raw (ts, price, stale) samples.
    fri = FRI[0]
    samples = [
        (fri - timedelta(minutes=10), 99.0, False),
        (fri, 100.0, False),                       # Friday close reference
        (fri + timedelta(days=1), 101.0, False),
        (fri + timedelta(days=2, hours=17, minutes=15), 103.0, False),  # last before 14:30 open
        (fri + timedelta(days=2, hours=17, minutes=30), 104.0, True),   # stale: ignored
        (fri + timedelta(days=2, hours=18, minutes=30), 102.0, False),  # first at open + 60 min
    ]
    w = stats.weekend_from_samples(
        "X",
        samples,
        close=fri,
        open_=fri + timedelta(days=2, hours=17, minutes=30),
    )
    assert w.fri_close == 100.0
    assert w.pre_open == 103.0
    assert w.mon_open == 102.0
    assert w.stuck is True


def test_live_header_counts_over_one_percent():
    rows = [
        {"key": "a", "price": 101.5, "fri_close": 100.0, "stale": False},
        {"key": "b", "price": 98.0, "fri_close": 100.0, "stale": False},
        {"key": "c", "price": 100.5, "fri_close": 100.0, "stale": False},
        {"key": "d", "price": 150.0, "fri_close": 100.0, "stale": True},  # stale: excluded
        {"key": "e", "price": 150.0, "fri_close": None, "stale": False},  # no reference
    ]
    h = stats.live_header(rows)
    assert h.count == 2
    assert h.excluded_stale == 1
    assert h.text == "2 tokenized securities trading >1% away from Friday's close right now"
