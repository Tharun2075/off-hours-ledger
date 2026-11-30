"""F5: the map page gives no maximum for `limit`. 250 works, 251 and 500 fail with 400/4001
"Invalid parameter." that does not name the parameter. Costs 0 credits."""
from _call import call

for n in (250, 251, 500):
    call("/v5/real-world-assets/map", {"asset_type": "stock", "limit": n})
