# API endpoints used

Every call this repo makes, what it costs and which fields we read. Costs and limits are quoted from the
provider's API reference (fetched 2026-11-30). `scripts/check_endpoints.py` fails if the code calls an
endpoint that is not listed here and in the README.

Base URL `https://pro-api.coinmarketcap.com`, header `X-CMC_PRO_API_KEY`.

## `GET /v5/real-world-assets/map`

| | |
|---|---|
| Purpose | list tokenized stocks and ETFs and their `rwa_id`; refreshed once per UTC day, cached in `data/state/rwa_ids.json` |
| Params we send | `asset_type` (`stock`, then `etf`), `start` (1-based), `limit=250`; next page while a page returns 250 rows (a bigger limit fails with 400/4001, F5) |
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

## `GET /v5/real-world-assets/quotes/historical`

| | |
|---|---|
| Purpose | hourly tokenized prices for past weekends, so the ledger starts with history (`ohl backfill`, `ohl import-backfill`) |
| Params we send | `rwa_id` = comma list (10 per request), `time_start`, `time_end` (ISO UTC), `interval=hourly`, `skip_invalid=true` |
| Credit cost | 1 credit per 100 data points returned (10 assets x 70 hours = 7 credits in our receipts); some small replies cost 0 |
| Plan tier | works on Basic for one month back; older windows are refused with 403/1014 (our receipts, 2026-11-30); the plan table on the page is missing (F1) |
| Fields used | `data.rwa_assets[]`: `rwa_id`, `symbol`, `name`, `asset_type`; `quotes[]`: `timestamp`, `average_tokenized_price`; `status.error_code`, `status.credit_count` |
| Budget guard | `ohl backfill --max-credits N` estimates each request as ceil(assets x hours / 100) and stops before the cap |

## `GET /v2/cryptocurrency/quotes/historical`

| | |
|---|---|
| Purpose | hourly prices per issuer token, so each wrapper in "Same stock, different wrapper" gets its own weekend drift, stick rate and Monday gap (`ohl backfill --tokens`) |
| Params we send | `id` = comma list of token `crypto_id` (10 per request), `time_start`, `time_end` (ISO UTC), `interval=hourly`, `skip_invalid=true` |
| Credit cost | 1 credit per 100 data points (10 tokens x 71 hours = 8 credits in our receipts) |
| Plan tier | works on Basic for one month back; on 2026-12-01 the 2026-10-30 weekend was refused (400, "choose a startDate that is newer than 2026-10-31T19:01:15Z", 0 credits) |
| Fields used | `data` (one id: the token; several: `{id: token}`): `id`, `quotes[].timestamp`, `quotes[].quote.USD.price`; `status.error_code`, `status.credit_count` |
| Why not v5 | `/v5/real-world-assets/quotes/historical` returns only the asset average; it ignores `crypto_id` and refuses `id` alone (400/4002) |
| Budget guard | same as above: ceil(tokens x hours / 100) per request, stops before `--max-credits` |

## `GET /v5/real-world-assets/info`

| | |
|---|---|
| Purpose | reference data on each security's page; refreshed once per UTC day by the sampler (`ohl.meta.refresh`) |
| Params we send | `rwa_id` = comma list (250 per request), `skip_invalid=true` |
| Credit cost | 2 credits for 362 ids in our receipt (2026-11-30), so we estimate 1 per 250 ids like quotes/latest |
| Plan tier | works on Basic (receipt 2026-11-30) |
| Fields used | `data.rwa_assets[]`: `rwa_id`, `industry`, `primary_exchange`, `website`, `founded` |
| Not available | no chain or platform field, here or in quotes/latest `tokens[]`, so the page cannot name the chain a token lives on (FEEDBACK-NOTES) |

## `GET /v5/real-world-assets/issuers/list`

| | |
|---|---|
| Purpose | issuer names and token counts for the "By issuer" table; once per UTC day |
| Params we send | `start`, `limit=100` (next page while `has_more`); `limit=500` is refused with 400/4001 "Invalid parameter." at 0 credits |
| Credit cost | 1 per call (receipt 2026-11-30) |
| Plan tier | works on Basic |
| Fields used | `data.issuers[]`: `issuer_id`, `name`, `website`, `num_tokens`; `data.has_more` |

Issuer stats join `issuers/list` to quotes/latest `tokens[].issuer_id`; each issuer row is the weekend record
of the securities it tokenizes (asset-level average price, not the issuer's own token price).

## `GET /v5/real-world-assets/assets/list`

| | |
|---|---|
| Purpose | CMC rank and tokenized market cap per security; orders the "Same stock, different wrapper" view; once per UTC day (`meta.refresh_extra`) |
| Params we send | `start=1`, `limit=250` |
| Credit cost | 1 per 250 assets (probe 2026-12-01, `limit=100`, receipt `b02196621d3f`, 1 credit) |
| Plan tier | works on Basic |
| Fields used | `data.rwa_assets[]`: `rwa_id` (rows with `rwa_id` null are skipped), `rwa_rank`, `tokenized_market_cap`, `average_tokenized_price` |

## `GET /v5/real-world-assets/issuers`

| | |
|---|---|
| Purpose | one issuer with its linked tokens: the drill-down under each row of the "By issuer" table; once per UTC day for the 8 biggest issuers |
| Params we send | `issuer_id` (24-hex id from `issuers/list`), `limit=250` |
| Credit cost | 1 per call (probe 2026-12-01, Backed Assets, receipt `a2e1541357b6`) |
| Plan tier | works on Basic |
| Fields used | `data.name`, `data.num_tokens`, `data.tokens[]`: `symbol`, `name`, `crypto_id`, `rwa_id` |

## `GET /v5/real-world-assets/market-pairs/list`

| | |
|---|---|
| Purpose | per-venue prices and spread for the 10 most-held tokens (`src/ohl/venues.py`, page block "Where it trades") |
| Result on Basic | 403 / 1006 "Your API Key subscription plan doesn't support this endpoint.", 0 credits (2026-11-30, `symbol=AAPL`; re-probed 2026-12-01 with `rwa_id=2`, receipt `ac6af5525e81`, while `/v1/key/info` receipt `3a7aff83e705` still showed the 15,000-credit plan); stored in `data/state/plan_locked.json` |
| Docs vs key | the docs page lists this endpoint for Basic, our Basic key gets 1006 |
| Wiring | off until `uv run ohl venues --enable`; the sampler then calls it only when the plan check passes (lock absent, or `/v1/key/info` shows a plan above Basic). One try per new key/info reading, never a retry loop. `uv run ohl venues --probe` makes one call (at most 1 credit) and clears the lock on 200 |
| Call | `rwa_id=<id>&limit=250&convert=USD`, 1 credit per token, each token at most every 6 h |

## `GET /v1/key/info`

| | |
|---|---|
| Purpose | the "CMC credits this month" chip under the headline; once per UTC day, after the reference data (`ohl.meta.refresh`) |
| Params we send | none |
| Credit cost | 0 (receipt `3f9b0e0b4cbe`, 2026-11-30T19:52:19Z, HTTP 200, `credit_count` 0) |
| Plan tier | works on Basic |
| Fields used | `data.plan.credit_limit_monthly`, `data.plan.credit_limit_monthly_reset_timestamp`, `data.usage.current_month.credits_used` / `credits_left`, `data.usage.current_day.credits_used` |
| Seen live | 3,281 of 15,000 used in November, 11,719 left, reset 2026-12-01T00:00:00Z, 50 requests/minute |
| On refusal | the chip is simply not shown; the day's reference data still counts (`key/info: <kind> <code>` note in the sample log) |

## `GET /v1/exchange/map`

| | |
|---|---|
| Purpose | turns market-pair venue ids into names (a venue missing from the map shows as "venue #id", never a guessed name) |
| Result on Basic | works, 1 credit, 500 exchanges (`limit=500`, 2026-11-30, receipt `91ac3e96f413`) |
| Wiring | `ohl venues` fetches it once per UTC day (`limit=5000`), only while venues are switched on |
| Fields seen | `data[]`: `id`, `name`, `slug`, `is_active`, `first_historical_data`, `last_historical_data` |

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
