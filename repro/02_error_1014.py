"""F2: error_code 1014 is not on the documented error list (1001-1011, 4001...). Ask for a date far
before any RWA data exists. Costs 0 credits."""
from _call import call

call("/v5/real-world-assets/quotes/historical",
     {"rwa_id": 14, "interval": "hourly", "time_start": "2020-01-02T00:00:00Z", "time_end": "2020-01-02T01:00:00Z"})
