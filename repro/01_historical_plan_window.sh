#!/bin/sh
# F1: the historical page says "Lower plans reach back less, as listed below" but lists no table.
# Ask for hourly points 60 days back (inside the 100-day maximum) and see whether this plan allows it.
. "$(dirname "$0")/_call.sh"
start=$(python3 -c 'import datetime as d; print((d.datetime.now(d.timezone.utc)-d.timedelta(days=60)).strftime("%Y-%m-%dT%H:00:00Z"))')
call /v5/real-world-assets/quotes/historical "symbol=TSLA&interval=hourly&count=1&time_start=$start"
echo "Expected: either data or 403/1014; the docs do not say which for this plan."
