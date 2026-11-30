#!/bin/sh
# F5: max ids per quotes/latest and max `limit` on map are undocumented. Probe map with a large limit (0 credits).
. "$(dirname "$0")/_call.sh"
call /v5/real-world-assets/map "limit=5000"
echo "Compare data length with 5000 and look for a 400 that would reveal the real cap."
