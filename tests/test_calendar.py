"""T4: market open/closed for 10 timestamps (XNYS via exchange_calendars)."""
from datetime import datetime, timezone

import pytest

from ohl import calendar


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


CASES = [
    (utc(2025, 12, 5, 20, 59), True, "Fri 20:59 UTC, last regular minute (EST)"),
    (utc(2025, 12, 5, 21, 1), False, "Fri 21:01 UTC, after the close"),
    (utc(2025, 12, 25, 15, 0), False, "25 Dec, Christmas holiday"),
    (utc(2025, 11, 27, 16, 0), False, "Thanksgiving"),
    (utc(2025, 12, 7, 16, 0), False, "Sunday"),
    (utc(2025, 12, 8, 14, 30), True, "Mon 14:30 UTC, the open minute"),
    (utc(2025, 12, 8, 14, 29), False, "Mon 14:29 UTC, one minute before the open"),
    (utc(2025, 11, 28, 18, 30), False, "Black Friday after the 13:00 ET early close"),
    (utc(2026, 1, 1, 15, 0), False, "New Year's Day"),
    (utc(2025, 7, 11, 19, 59), True, "Summer Fri 19:59 UTC (EDT), still open"),
]


@pytest.mark.parametrize("ts,expected,why", CASES, ids=[c[2] for c in CASES])
def test_is_open(ts, expected, why):
    assert calendar.is_open(ts) is expected, why


def test_ten_cases():
    assert len(CASES) == 10


def test_weekend_window_bounds():
    w = calendar.closed_window(utc(2025, 12, 6, 12, 0))  # Saturday
    assert w.close == utc(2025, 12, 5, 21, 0)
    assert w.open == utc(2025, 12, 8, 14, 30)
    assert w.is_long  # spans a weekend


def test_holiday_extends_window():
    # Christmas 2025 is a Thursday: close Wed 24 Dec (early, 18:00 UTC) -> open Fri 26 Dec 14:30 UTC
    w = calendar.closed_window(utc(2025, 12, 25, 12, 0))
    assert w.close == utc(2025, 12, 24, 18, 0)
    assert w.open == utc(2025, 12, 26, 14, 30)
    assert w.is_long


def test_overnight_window_is_short():
    w = calendar.closed_window(utc(2025, 12, 9, 3, 0))  # Tue 03:00 UTC
    assert not w.is_long


def test_open_time_has_no_window():
    assert calendar.closed_window(utc(2025, 12, 8, 15, 0)) is None


@pytest.mark.parametrize(
    "ts,mode",
    [
        (utc(2025, 12, 6, 12, 7), "dense"),   # Saturday
        (utc(2025, 12, 5, 20, 15), "dense"),  # 45 min before the Friday close
        (utc(2025, 12, 8, 15, 0), "dense"),   # 30 min after the Monday open
        (utc(2025, 12, 9, 3, 5), "sparse"),   # Tue night, first quarter of the hour
        (utc(2025, 12, 9, 3, 20), "skip"),    # Tue night, other quarters
        (utc(2025, 12, 10, 17, 50), "skip"),  # mid-session Wednesday, off the 2-hour tick
        (utc(2025, 12, 10, 18, 5), "sparse"), # mid-session Wednesday, on the 2-hour tick
    ],
)
def test_sample_mode(ts, mode):
    assert calendar.sample_mode(ts) == mode
