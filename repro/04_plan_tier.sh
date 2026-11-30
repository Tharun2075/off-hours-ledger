#!/bin/sh
# F4: no RWA page states a plan tier. Call quotes/latest on your plan; 403/1006 means not included.
. "$(dirname "$0")/_call.sh"
call /v5/real-world-assets/quotes/latest "symbol=TSLA"
