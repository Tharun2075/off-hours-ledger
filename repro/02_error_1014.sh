#!/bin/sh
# F2: error 1014 is returned by quotes/historical but is missing from the errors page.
. "$(dirname "$0")/_call.sh"
call /v5/real-world-assets/quotes/historical "symbol=TSLA&interval=hourly&count=1&time_start=2020-01-02T00:00:00Z"
echo "Expected: 403 with error_code 1014, a code the errors page does not list."
