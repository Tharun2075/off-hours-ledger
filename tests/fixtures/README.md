# Fixtures

Response bodies shaped exactly like the documented schemas of the API pages
listed in `docs/ENDPOINTS.md` (fields, nesting, error codes). They were written
from the published response models because no live key was available when the
tests were first written; once `scripts/record_fixtures.py` runs with a key,
real recorded bodies replace them (same file names).

## Recorded on Basic, 2026-11-30 (trimmed real bodies)

| File | Endpoint | What it keeps |
|---|---|---|
| `info_ok.json` | `/v5/real-world-assets/info` | AAPL, TSLA and AAOI (AAOI has null `industry` / `primary_exchange`) |
| `issuers_list_ok.json` | `/v5/real-world-assets/issuers/list` | 4 of the 25 issuers, `has_more: false` |
| `quotes_latest_tokens.json` | `/v5/real-world-assets/quotes/latest` | AAPL and TSLA with 4 tokens each (`issuer_id`, `issuer_name`); `tradfi_markets` dropped |
| `market_pairs_403_1006.json` | `/v5/real-world-assets/market-pairs/list` | the 403/1006 plan-locked refusal |
| `exchange_map_ok.json` | `/v1/exchange/map` | 3 exchanges |
| `err_403_1014.json` | `/v5/real-world-assets/quotes/historical` | the real 403/1014 refusal for a window older than Basic's 1-month history (receipt `691de844c943`) |
| `key_info.json` | `/v1/key/info` | the real body from receipt `3f9b0e0b4cbe` (3,281 of 15,000 credits used in November) |
| `exchange_map_real.json` | `/v1/exchange/map` | real body from receipt `91ac3e96f413` (2026-11-30, `limit=500`), trimmed to the exchanges the venue tests join |

## Shaped from the docs (the endpoint is plan-locked for our key)

| File | Endpoint | Source |
|---|---|---|
| `market_pairs_ok.json` | `/v5/real-world-assets/market-pairs/list` | response model at https://coinmarketcap.com/api/documentation/pro-api-reference/real-world-assets#market-pairs ; prices and volumes are made up for the tests, never shown on the page. 6 pairs: two on one venue (busiest wins), one with empty `quotes` (left out), one venue id (424242) missing from the exchange map |
