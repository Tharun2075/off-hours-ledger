# API endpoints used

Every call this repo makes, what it costs and which fields we read. Costs and limits are quoted from the
provider's API reference (fetched 2026-11-30). `scripts/check_endpoints.py` fails if the code calls an
endpoint that is not listed here and in the README.

Base URL `https://pro-api.coinmarketcap.com`, header `X-CMC_PRO_API_KEY`.

## `GET /v5/real-world-assets/map`

| | |
|---|---|
| Purpose | list tokenized stocks and ETFs and their `rwa_id`; refreshed once per UTC day, cached in `data/state/rwa_ids.json` |
| Params we send | `asset_type` (`stock`, then `etf`), `start` (1-based), `limit=500` |
| Credit cost | 0 ("No credit is needed when querying this endpoint") |
| Plan tier | not stated on the page (see FEEDBACK-NOTES F4); treated as available on Basic |
| Fields used | `data.rwa_assets[].rwa_id`, `.has_tokens`; `status.error_code`, `status.credit_count` |

## `GET /v5/real-world-assets/quotes/latest`

| | |
|---|---|
| Purpose | one sample: the price of every tokenized security and of each issuer's token |
| Params we send | `rwa_id` = comma list, at most 250 per request (one credit block) |
| Credit cost | 1 credit per 250 assets returned, rounded up; +1 per extra `convert` (we send none) |
| Cache | every 60 seconds on the provider side |
| Plan tier | not stated on the page (F4); a 403/1006 reply marks it plan-locked in `data/state/plan_locked.json` and later runs skip it |
| Fields used | `data.rwa_assets[]`: `rwa_id`, `symbol`, `asset_type`, `average_tokenized_price`, `last_updated`; `tokens[]`: `crypto_id`, `symbol`, `issuer_id`, `issuer_name`, `price`; `status`: `timestamp`, `error_code`, `error_message`, `credit_count` |

## Read but not called yet

`/v5/real-world-assets/quotes/historical` (hourly back 100 days, 1 credit per 100 points) would let us
backfill weekends before the first live sample. It is not called: its plan table is missing (F1), so we
cannot budget it on Basic. `info`, `market-pairs/list`, `issuers/list` are not needed for the numbers.

## Error handling (client.py)

| HTTP / code | Meaning (errors page) | What we do |
|---|---|---|
| 429 / 1008 | minute rate limit | wait 60 s, retry once; still limited -> stop, write no snapshot |
| 429 / 1009 | daily limit | stop, no retry |
| 429 / 1010 | monthly limit | stop, no retry |
| 429 / 1011 | IP rate limit | stop, no retry |
| 403 / 1006 | plan does not cover the endpoint | persist plan-lock, skip endpoint from then on |
| 403 / 1014 | historical window beyond plan | stop (only documented on the historical page, F2) |
| 401 / 1001-1002 | bad or missing key | exit 1 |

Every attempt, failed or not, writes a receipt (`data/receipts/YYYY/MM/DD.jsonl`) and the raw body
(`data/raw/...json.gz`). The key is never written.
