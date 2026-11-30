"""Count scheduled samples in a month and the credits they cost.

    uv run python scripts/budget.py 2026-12                # 1 credit per sample
    uv run python scripts/budget.py 2026-12 912 25         # 912 tokenized ids (ceil(912/250) = 4 credits), total to day 25
"""
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from ohl import calendar

y, m = map(int, sys.argv[1].split("-"))
per = math.ceil(int(sys.argv[2]) / 250) if len(sys.argv) > 2 else 1
upto = int(sys.argv[3]) if len(sys.argv) > 3 else None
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
print(f"credits/month at {per} credit(s) per sample: {total * per} ({total * per / 15000:.0%} of Basic 15,000),"
      f" worst day {max(days.values()) * per}")
if upto:
    n = sum(v for d, v in days.items() if d.day <= upto)
    print(f"through day {upto}: {n} samples = {n * per} credits; with every call retried {2 * n * per}")
