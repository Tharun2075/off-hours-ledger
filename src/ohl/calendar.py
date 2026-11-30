"""US market hours (NYSE, XNYS) and the sampling schedule.

All functions take timezone-aware datetimes and return UTC datetimes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd

LONG_WINDOW = timedelta(hours=24)  # a closed window longer than this spans a weekend or holiday
EDGE = timedelta(minutes=60)       # dense sampling this close to a long window's edges


@lru_cache(maxsize=1)
def _cal():
    return xcals.get_calendar("XNYS")


def _ts(ts: datetime) -> pd.Timestamp:
    if ts.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return pd.Timestamp(ts).tz_convert("UTC").floor("min")


def _dt(ts: pd.Timestamp) -> datetime:
    return ts.tz_convert("UTC").to_pydatetime().astimezone(timezone.utc)


@dataclass(frozen=True)
class Window:
    close: datetime  # session close that started the window
    open: datetime   # session open that ends it

    @property
    def is_long(self) -> bool:
        return self.open - self.close > LONG_WINDOW


def is_open(ts: datetime) -> bool:
    return bool(_cal().is_open_on_minute(_ts(ts)))


def closed_window(ts: datetime) -> Window | None:
    """The closed window containing ts, or None while the market is open."""
    if is_open(ts):
        return None
    t = _ts(ts)
    return Window(close=_dt(_cal().previous_close(t + pd.Timedelta(minutes=1))), open=_dt(_cal().next_open(t)))


def sample_mode(ts: datetime) -> str:
    """'dense' (every 15 min), 'sparse' (hourly at night, 2-hourly in session) or 'skip'."""
    cal, t = _cal(), _ts(ts)
    if not is_open(ts):
        w = closed_window(ts)
        if w.is_long:
            return "dense"
        return "sparse" if t.minute < 15 else "skip"
    nxt_close = cal.next_close(t)
    if nxt_close - t <= EDGE and Window(_dt(nxt_close), _dt(cal.next_open(nxt_close))).is_long:
        return "dense"
    prev_open = cal.previous_open(t + pd.Timedelta(minutes=1))
    if t - prev_open <= EDGE and Window(_dt(cal.previous_close(prev_open)), _dt(prev_open)).is_long:
        return "dense"
    return "sparse" if t.hour % 2 == 0 and t.minute < 15 else "skip"


def last_long_window(ts: datetime) -> Window:
    """The most recent long closed window that started at or before ts (current one if inside it)."""
    cal = _cal()
    t = _ts(ts) + pd.Timedelta(minutes=1)
    for _ in range(30):
        close = cal.previous_close(t)
        w = Window(_dt(close), _dt(cal.next_open(close)))
        if w.is_long:
            return w
        t = cal.previous_open(close)
    raise LookupError("no long closed window in the last 30 sessions")


def friday_window(day) -> Window:
    """The closed window that starts at the XNYS close of session `day` (a date) and ends at the next open."""
    cal = _cal()
    close = cal.session_close(pd.Timestamp(day))
    return Window(_dt(close), _dt(cal.next_open(close)))


def next_open(ts: datetime) -> datetime:
    return _dt(_cal().next_open(_ts(ts)))


def state_since(ts: datetime) -> datetime:
    """When the current market state (open or closed) began."""
    t = _ts(ts) + pd.Timedelta(minutes=1)
    return _dt(_cal().previous_open(t) if is_open(ts) else _cal().previous_close(t))
