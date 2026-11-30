#!/bin/sh
# F3: status.error_code is typed integer|string. Compare the JSON type across API versions.
. "$(dirname "$0")/_call.sh"
call /v5/real-world-assets/map "asset_type=etf&limit=1"
call /v3/cryptocurrency/quotes/latest "id=1"
echo "Look at error_code: a number on one, a string (\"0\") on the other is the inconsistency."
