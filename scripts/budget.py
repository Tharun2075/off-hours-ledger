"""Count scheduled samples in a month: uv run python scripts/budget.py 2025-11"""
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from ohl import calendar

y, m = map(int, sys.argv[1].split("-"))
t = datetime(y, m, 1, tzinfo=timezone.utc)
end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=timezone.utc)
modes, days = Counter(), Counter()
while t < end:
    mode = calendar.sample_mode(t)
    if mode != "skip":
        modes[mode] += 1
        days[t.date()] += 1
    t += timedelta(minutes=15)
total = sum(modes.values())
print(f"samples={total} dense={modes['dense']} sparse={modes['sparse']} max_day={max(days.values())} min_day={min(days.values())}")
print(f"credits/month at 1 credit per sample: {total} ({total / 15000:.0%} of Basic 15,000)")
