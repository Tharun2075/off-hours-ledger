"""F3: the docs type status.error_code as integer|string. Print the JSON type it really has on a v5 RWA
call, a v3 crypto call and an error. Costs 1 credit."""
from _call import call

call("/v5/real-world-assets/map", {"asset_type": "etf", "limit": 1})
call("/v3/cryptocurrency/quotes/latest", {"id": 1})
call("/v5/real-world-assets/map", {"limit": 251})
