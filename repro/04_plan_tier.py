"""F4: no RWA page states which plan includes it. quotes/latest answers on Basic (403/1006 would mean
not included). Costs 1 credit."""
from _call import call

call("/v5/real-world-assets/quotes/latest", {"rwa_id": 14})
