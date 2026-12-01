# API feedback notes

Things in the API reference that were unclear or missing while building this. Each has a repro script in
`repro/` (run `python repro/<n>.py` with `CMC_API_KEY` set) and its saved output in `repro/out/`, captured
live on the Basic plan on 2026-11-30.

| ID | Page | What is unclear | What we observed | Effect on us | Repro |
|---|---|---|---|---|---|
| F1 | quotes/historical | "Lower plans reach back less, as listed below", but no table follows | Basic: 30 days back returns points; 32 days back is 403/1014 with `error_detail` "Your plan allows 1 months of historical access." | our backfill of 14 weekends got only the newest ~5; the older ones were refused (0 credits) | `repro/01_historical_window.py`, `repro/out/01_historical_window.txt` |
| F2 | errors | code 1014 is not on the errors page; `error_message` always says "time range exceeds your plan", only `error_detail` says which limit (plan month vs the 100-day hourly cap) | 2020-01-02 gives 1014 with detail "interval: 'hourly' only supports lookback of 100 days." | generic error handlers miss it; we map it by hand and log `error_detail` | `repro/02_error_1014.py`, `repro/out/02_error_1014.txt` |
| F3 | all (status object) | `error_code` is typed `integer \| string` | it was a string (`'0'`, `'4001'`, `'1014'`) on every v5 RWA and v3 crypto call we made, success or error | `"0" == 0` is false in strict clients; we compare as strings | `repro/03_error_code_type.py`, `repro/out/03_error_code_type.txt` |
| F4 | RWA endpoints | no plan tier on any RWA page (other sections list one) | `quotes/latest` answers on Basic for 1 credit | we only learn it at runtime (403/1006 would mean not included) | `repro/04_plan_tier.py`, `repro/out/04_plan_tier.txt` |
| F5 | map | the maximum `limit` is not in the parameter description | 250 works; 251 and 500 give 400/4001 "Invalid parameter."; the cap is only in `error_detail`: "Must be an integer between 1 and 250." | a sampler paging map at 500 failed every run; we now page at 250 | `repro/05_map_limit.py`, `repro/out/05_map_limit.txt`; first receipt `data/receipts/2026/11/30.jsonl` 18:33:20Z |
| F6 | quotes/latest | `tradfi_markets` has no last session close, so "Friday close" needs our own sample at the close | n/a (design note) | the reference price depends on sampling right at the close | n/a |
| F7 | market-pairs/list | no plan tier on the page | 403/1006 "Your API Key subscription plan doesn't support this endpoint." on Basic, 0 credits (`symbol=AAPL`) | no per-venue spread on the page; recorded in `data/state/plan_locked.json`, never called again | receipt `data/receipts/2026/11/30.jsonl` 19:21:55Z; re-probed 2026-12-01T17:46Z, still 403/1006, receipt `ac6af5525e81` |
| F8 | issuers/list | the maximum `limit` is not documented (same gap as F5) | `limit=500` gives 400/4001 "Invalid parameter."; `limit=100` works (25 issuers, 1 credit) | we page at 100 | receipts `data/receipts/2026/11/30.jsonl` 19:21:55Z and 19:22:02Z |
| F9 | info, quotes/latest `tokens[]` | no chain or platform field for a token | `info` has industry, primary exchange, website, founded; tokens have issuer only | the page names issuers but cannot say which chain a token lives on | receipt `data/receipts/2026/11/30.jsonl` 19:21:54Z |
