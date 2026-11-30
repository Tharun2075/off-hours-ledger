"""Weekend drift, Monday gap and stick rate. Historical statistics only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

# post-open = first price at or after open + 60 min: the first hour after the bell is when
# tokenized prices catch up with the exchange, so the gap is read once that hour is over
POST_OPEN_DELAY = timedelta(minutes=60)


def sign(x: float | None) -> int | None:
    if x is None:
        return None
    return (x > 0) - (x < 0)


@dataclass
class Weekend:
    key: str
    fri_close_ts: datetime | None
    fri_close: float | None
    pre_open_ts: datetime | None
    pre_open: float | None
    mon_open_ts: datetime | None
    mon_open: float | None

    @property
    def drift(self) -> float | None:
        """Friday close -> last price before the open."""
        if not self.fri_close or self.pre_open is None:
            return None
        return self.pre_open / self.fri_close - 1

    @property
    def gap(self) -> float | None:
        """Friday close -> first price after the open."""
        if not self.fri_close or self.mon_open is None:
            return None
        return self.mon_open / self.fri_close - 1

    @property
    def stuck(self) -> bool | None:
        """True if the open kept the weekend's direction; None when not scorable."""
        d, g = sign(self.drift), sign(self.gap)
        if not d or not g:
            return None
        return d == g


@dataclass(frozen=True)
class StickRate:
    scored: int
    stuck: int

    @property
    def rate(self) -> float | None:
        return self.stuck / self.scored if self.scored else None


def stick_rate(weekends) -> StickRate:
    marks = [w.stuck for w in weekends if w.stuck is not None]
    return StickRate(scored=len(marks), stuck=sum(marks))


def weekend_from_samples(key, samples, *, close: datetime, open_: datetime,
                         post_open_delay: timedelta = POST_OPEN_DELAY) -> Weekend:
    """samples: iterable of (ts, price, stale). Stale samples are never used."""
    good = sorted((ts, p) for ts, p, stale in samples if not stale and p is not None)
    before_close = [s for s in good if s[0] <= close]
    before_open = [s for s in good if close < s[0] < open_]
    after_open = [s for s in good if s[0] >= open_ + post_open_delay]
    fc = before_close[-1] if before_close else (None, None)
    po = before_open[-1] if before_open else (None, None)
    mo = after_open[0] if after_open else (None, None)
    return Weekend(key, fc[0], fc[1], po[0], po[1], mo[0], mo[1])


@dataclass(frozen=True)
class Header:
    count: int
    total: int
    excluded_stale: int
    excluded_no_ref: int

    @property
    def text(self) -> str:
        return f"{self.count} tokenized securities trading >1% away from Friday's close right now"


def live_header(rows, threshold: float = 0.01) -> Header:
    """rows: dicts with price, fri_close, stale. Stale rows and rows without a reference are excluded."""
    count = total = stale = no_ref = 0
    for r in rows:
        if r.get("stale"):
            stale += 1
            continue
        if not r.get("fri_close") or r.get("price") is None:
            no_ref += 1
            continue
        total += 1
        if abs(r["price"] / r["fri_close"] - 1) > threshold:
            count += 1
    return Header(count, total, stale, no_ref)
