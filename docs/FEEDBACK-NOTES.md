# API feedback notes

Things in the API reference that were unclear or missing while building this. Each has a repro in `repro/`.

| ID | Page | What is unclear | Effect on us | Repro |
|---|---|---|---|---|
| F1 | quotes/historical | "Lower plans reach back less, as listed below" but no table follows | cannot budget a backfill on Basic, so we do not call it | `repro/01_historical_plan_window.sh` |
| F2 | errors | code 1014 (historical window beyond plan) is only on the historical page, not on the errors page | generic error handlers miss it; we map it by hand | `repro/02_error_1014.sh` |
| F3 | all (status object) | `error_code` is typed `integer \| string`; which endpoints send a string is not said | `"0" == 0` is false in strict clients; we coerce to int | `repro/03_error_code_type.sh` |
| F4 | RWA endpoints | no plan tier on any RWA page (other sections list one) | we learn it from a 403/1006 at runtime | `repro/04_plan_tier.sh` |
| F5 | quotes/latest, map | max ids per `rwa_id` list and max `limit` on map are not stated in the param description; we learned the map cap only from a 400 | a sampler paging map at 500 failed every run with 400/4001 `"limit: '500' is not valid. Must be an integer between 1 and 250."` (`error_message` is only "Invalid parameter."; the cap is in `error_detail`); we now page at 250 | `repro/05_limits.sh`; receipt `data/receipts/2026/11/30.jsonl` 18:33:20Z, body `data/raw/2026/11/30/183320-v5-real-world-assets-map-0.json.gz` |
| F6 | quotes/latest | `tradfi_markets` has no last session close, so "Friday close" needs our own sample at 21:00 UTC | the reference price depends on sampling right at the close | n/a (design note) |
