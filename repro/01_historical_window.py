"""F1: the historical page says lower plans reach back less but gives no number for each plan.
Ask for one hour of one asset 30 days back and 32 days back. Observed on Basic: 30 days returns
points, 32 days is refused with 403/1014. So Basic reaches back about one month. Costs at most 1 credit."""
from datetime import datetime, timedelta, timezone

from _call import call

DAYS = (30, 32)
now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
for days in DAYS:
    start = now - timedelta(days=days)
    call("/v5/real-world-assets/quotes/historical",
         {"rwa_id": 14, "interval": "hourly", "time_start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
          "time_end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")})
