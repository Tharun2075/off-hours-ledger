<img src="site/assets/logo-tile-512.png" alt="Off-Hours Ledger logo" width="128" height="128">

# Off-Hours Ledger

**Did the weekend move stick?**

Tokenized securities (tokenized stocks and ETFs) keep trading on chain while the US stock market is closed.
Off-Hours Ledger samples their prices from the CoinMarketCap API and keeps a public, dated ledger of what
happened between Friday's close and Monday's open, per asset, per issuer, per wrapper token and listing exchange:

- **Weekend drift**: Friday's close to the last price before the Monday open.
- **Monday gap**: Friday's close to the first price after the open.
- **Stick rate**: the share of past weekends where the Monday gap kept the drift's direction.

The live line reads: *"N tokenized securities trading >1% away from Friday's close right now"*.

These are historical statistics about past weekends. The project makes no predictions and gives no advice.

## Live page

https://tharun2075.github.io/off-hours-ledger/

Demo (2:26, 4K, captions): https://youtu.be/OjggZytkmfI

A static page (in `site/`) that reads the JSON in `data/derived/` straight from this repo: the live headline,
every tracked security with its weekend record, an hourly chart per weekend, and a receipt for every number
(endpoint, parameters, time, HTTP status, credit count, raw response). If the data cannot be fetched it falls back to
the bundled sample and says "sample data". No API key is ever sent to the browser.
Informational purposes only. Not financial advice.

## Running on the free key

Under the credits chip the page prints one line: "Running on the CoinMarketCap Basic plan since <date> · last sample
<time> UTC · <n> samples in the last 24 h". The plan name comes from the monthly credit limit that `/v1/key/info`
reports (15,000 is Basic); the date is the first sample made on that plan; the sample time opens its receipt, and
the line turns "stale" if the newest sample is older than 45 minutes. Samples are triggered every 15 minutes; the
count is what actually landed. Check it yourself in the live
[summary.json](https://raw.githubusercontent.com/Tharun2075/off-hours-ledger/main/data/derived/summary.json)
(`header.plan`) or the [run list](https://github.com/Tharun2075/off-hours-ledger/actions/workflows/sample.yml).

<!-- refresh at submit: header.plan.last_sample_at, samples_last_24h, newest "data: sample" commit -->
Built and run on the free Basic plan: running on the CoinMarketCap Basic plan since 2026-11-30 · last sample
2026-12-01 16:14 UTC · 18 samples in the last 24 h. Newest sample commit:
[a46a809](https://github.com/Tharun2075/off-hours-ledger/commit/a46a809a10218247657447445613405e27042c9a).

## Who it is for

- People who hold or track tokenized securities and want to know how often weekend prices carried into Monday.
- Researchers and journalists who need a dated, reproducible record of off-hours pricing.
- Issuers comparing how their wrapper tokens tracked the same underlying stock across closed markets.

## How it works

1. `src/ohl/calendar.py` reads the NYSE calendar (`exchange_calendars`, XNYS), including holidays and early closes.
   It samples every 15 minutes around the Friday close, the Monday open and through weekends, and sparsely otherwise.
2. `src/ohl/client.py` calls the API. Every call writes a receipt. Rate limits back off, and plan-locked endpoints are skipped.
   Per-run and per-day credit caps are checked before any call is made.
3. `src/ohl/store.py` keeps SQLite plus a JSON snapshot per run. Rows are compare-and-set on `last_updated`.
   A run lock makes a second run exit cleanly. Conflicting prices go to `data/review.jsonl` and are never auto-resolved.
4. `src/ohl/derive.py` and `src/ohl/stats.py` compute the drift, gap, stick rate and header.
   Every number carries its fetch timestamp and a stale flag; a price older than 30 minutes is stale and never scored.

## The 10 most-held tokenized securities

"Most held" = the largest `tokenized_market_cap` (USD value held in tokens, all issuers) in the newest
`quotes/latest` receipt. Weekend columns are the 5 recorded weekends (30 Oct to 30 Nov) from
`data/derived/asset/<rwa_id>.json`; "Stuck" counts scored weekends where Monday's open kept the weekend move.
The API gives no chain field (see API feedback), so the venue column is the primary listing exchange from `info`.
Regenerate with `uv run python scripts/top_held.py` (reads committed files, 0 credits).

| # | Symbol | Held in tokens (USD) | Top issuer (share of token cap) | Primary exchange | Weekends | Median weekend drift | Stuck | Receipt |
|---|---|---|---|---|---|---|---|---|
| 1 | NVDA | 432,200,076 | bStocks (49%) | Nasdaq | 5 | 3.54% | 5/5 | `61fae2e91b22` |
| 2 | SPCX | 327,046,889 | bStocks (36%) | — | 5 | 2.01% | 4/5 | `61fae2e91b22` |
| 3 | CRCL | 290,796,525 | bStocks (39%) | New York Stock Exchange | 5 | 2.27% | 4/5 | `61fae2e91b22` |
| 4 | QQQ | 250,697,404 | bStocks (40%) | Nasdaq | 5 | 0.94% | 5/5 | `61fae2e91b22` |
| 5 | GOOGL | 223,867,225 | bStocks (41%) | Nasdaq | 5 | 2.05% | 5/5 | `61fae2e91b22` |
| 6 | MSTR | 189,755,115 | Backed Assets (46%) | Nasdaq | 5 | 2.96% | 5/5 | `61fae2e91b22` |
| 7 | SPY | 183,401,911 | Backed Assets (44%) | NYSE Arca, Inc. | 5 | 0.70% | 5/5 | `61fae2e91b22` |
| 8 | SOXL | 163,322,414 | bStocks (84%) | — | 5 | 8.08% | 5/5 | `61fae2e91b22` |
| 9 | MU | 147,017,380 | bStocks (55%) | Nasdaq | 5 | 4.47% | 4/5 | `61fae2e91b22` |
| 10 | TSLA | 124,977,610 | Backed Assets (57%) | Nasdaq | 5 | 1.64% | 5/5 | `61fae2e91b22` |

Per issuer (all tracked securities, from `data/derived/issuers.json`, receipts `61fae2e91b22` + `553c4f4772c6`):

| Issuer | Securities | Asset-weekends scored | Stuck | Stick rate | Median weekend drift |
|---|---|---|---|---|---|
| Backed Assets | 233 | 1,087 | 912 | 84% | 1.42% |
| Ondo Assets | 217 | 956 | 813 | 85% | 0.90% |
| NA (Derivatives) | 172 | 817 | 685 | 84% | 1.69% |
| Coinbase | 143 | 693 | 563 | 81% | 1.52% |
| bStocks | 111 | 535 | 453 | 85% | 2.31% |
| Robinhood | 105 | 507 | 415 | 82% | 1.90% |
| Reality | 71 | 351 | 308 | 88% | 2.56% |
| Dinari Assets | 24 | 113 | 94 | 83% | 1.15% |
| Backpack | 14 | 70 | 57 | 81% | 1.98% |
| Hyperliquid Assets | 11 | 55 | 50 | 91% | 1.20% |
| PreStocks Assets | 2 | 10 | 8 | 80% | 2.04% |
| Republic | 1 | 5 | 4 | 80% | 2.01% |
| Superstate Assets | 1 | 5 | 3 | 60% | 1.30% |
| Tessera Assets | 1 | 5 | 4 | 80% | 2.01% |

## API endpoints used

| Endpoint | Used for | Credits |
|---|---|---|
| `/v5/real-world-assets/map` | list tokenized stocks and ETFs, refreshed once a day | 0 |
| `/v5/real-world-assets/quotes/latest` | price, per-token quotes and `last_updated` for every asset | 1 per 250 assets |
| `/v5/real-world-assets/quotes/historical` | hourly prices for past weekends (`ohl backfill`); Basic serves one month back, so 5 weekends (2026-10-30 to 11-27); 10-23 and older were refused (403/1014, 0 credits) | 1 per 100 data points |
| `/v2/cryptocurrency/quotes/historical` | hourly prices per issuer token (by `crypto_id`) for the weekend columns of "Same stock, different wrapper" (`ohl backfill --tokens`): 86 shown tokens x 4 weekends (2026-11-06 to 11-27) = 252 credits on 2026-12-01; 10-30 was already past Basic's one-month window (400, 0 credits) | 1 per 100 data points |
| `/v5/real-world-assets/info` | industry and primary exchange on each security's page; refreshed once a day | 1 per 250 assets |
| `/v5/real-world-assets/issuers/list` | issuer names, websites and token counts for the issuer table; once a day (`limit=100`; 500 is refused with 4001) | 1 |
| `/v5/real-world-assets/assets/list` | CMC rank and tokenized market cap; picks the top 10 securities for "Same stock, different wrapper"; once a day | 1 per 250 |
| `/v5/real-world-assets/issuers` | one issuer's linked tokens: the drill-down under each issuer row; once a day for the 8 biggest issuers | 1 |
| `/v5/real-world-assets/market-pairs/list` | per-venue prices: built and tested (`src/ohl/venues.py`, 13 tests), off by default and switched on by `ohl venues --enable` when the plan allows; Basic refuses it (403/1006, re-probed 2026-12-01T17:46Z, receipt `ac6af5525e81`), so the page shows one line only | 0 |
| `/v1/key/info` | credits used and left this month, shown as a chip under the headline with its receipt; once a day | 0 |
| `/v1/exchange/map` | venue names, loaded daily and shown on the venue line (receipt `91ac3e96f413`); later joined to market pairs. Listing exchanges (Nasdaq, NYSE) are not in this crypto map | 1 |

Details, parameters and error handling: [docs/ENDPOINTS.md](docs/ENDPOINTS.md).
`uv run python scripts/check_endpoints.py` fails if this list and the code disagree.

## Call evidence

Every API call, including failed and rate-limited ones, leaves a receipt:

- `data/receipts/YYYY/MM/DD.jsonl`: one line per call, with time, endpoint, parameters, HTTP status, `error_code`,
  `credit_count` and the path of the raw body.
- `data/raw/YYYY/MM/DD/*.json.gz`: the raw response body, exactly as received.
- `data/snapshots/YYYY/MM/DD/HHMM.json`: the rows each run stored, with the receipts it used and its credit total.

The API key is sent only as a request header and is never written to receipts or raw files.

The history backfill keeps the same receipts in `data/receipts/backfill.jsonl` and `data/raw/backfill/`.
`ohl derive` (0 credits) turns all of it into `data/derived/`, the files the page reads:

- `summary.json`, `assets.json`, `asset/<id>.json`: per weekend Friday close, pre-open, post-open, drift and gap,
  each value linked to the receipt it came from (`receipts/<id>.json`).
- `coverage.json`: per weekend the ids asked, refused by the plan (`status`, `n_refused`), with 2 or more points, and
  with a price change inside the closed band.
- `issuers.json`: token issuers, taken only from the live `tokens[]` list in `quotes/latest`. The history endpoint
  has no `tokens[]`, so until the live sampler has stored some, this file is `[]`.

## Failure handling

When CMC refuses a call, the page keeps the last good numbers and says why; it never goes blank or crashes.
The sampler writes nothing on a refused run, `ohl derive` keeps the last weekend that has data, and the header
gets a `last_fault` label (code, reason, receipt). The page shows it as a chip, "last call refused: daily cap reached
(1009), showing last good data", that opens the refused call's receipt. The tests feed the error bodies CMC
really sent us (`tests/fixtures/err_*.json`: 1006 plan-locked, 1008 rate limit, 1009 daily cap, 1014 history
window) and check the derived page data: header source, receipt, asset list and the label.

Output of `uv run pytest -q -k "fault or error or 100"` (1 Dec 2026):

```
............                                                             [100%]
12 passed, 82 deselected in 0.40s
```

The same run with `-v`:

```
tests/test_fault_page.py::test_fault_keeps_last_weekend_labelled[403-err_403_1006.json-1006-plan_locked] PASSED
tests/test_fault_page.py::test_fault_keeps_last_weekend_labelled[429-err_429_1008.json-1008-rate_limited] PASSED
tests/test_fault_page.py::test_fault_keeps_last_weekend_labelled[429-err_429_1009.json-1009-daily_cap] PASSED
tests/test_fault_page.py::test_fault_1014_history_window_refused_is_labelled PASSED
tests/test_fault_page.py::test_fault_cleared_by_next_good_sample PASSED
tests/test_sampler.py::test_429_1008_backs_off_then_succeeds PASSED
tests/test_sampler.py::test_429_1008_twice_writes_nothing PASSED
tests/test_sampler.py::test_1009_daily_cap_stops_run PASSED
tests/test_sampler.py::test_403_1006_marks_plan_locked_and_skips_next_run PASSED
tests/test_sampler.py::test_string_error_code_is_success PASSED
tests/test_venues.py::test_off_by_default_makes_no_call PASSED
tests/test_venues.py::test_1006_is_recorded_once_and_never_retried PASSED
```

The full suite: `uv run pytest -q` gives `103 passed in 0.82s` (1 Dec 2026).

## Budget

December 2026 on Basic (15,000 credits): 912 tokenized assets cost 4 credits per sample, and the schedule takes
1,589 samples = 6,356 credits (42%). The daily cap of 400 bounds the month at 12,400 even if every call is retried,
so the key still has at least 5,000 credits left on 25 December. `ohl derive` costs 0.
See [docs/BUDGET.md](docs/BUDGET.md); reproduce with `uv run python scripts/budget.py 2026-12 912 25`.

## API feedback

Gaps we hit in the API documentation, each with a script you can run (`python repro/<n>.py`, needs
`CMC_API_KEY`, at most 1 credit) and the output of our live run in `repro/out/`. Full table:
[docs/FEEDBACK-NOTES.md](docs/FEEDBACK-NOTES.md).

1. **`map` caps `limit` at 250, and the docs do not say so.** `limit=500` and `limit=251` return 400/4001
   "Invalid parameter."; the real cap is only in `status.error_detail`. Our sampler failed every run until we
   paged at 250. `python repro/05_map_limit.py`, output `repro/out/05_map_limit.txt`.
2. **Basic reaches back one month in `quotes/historical`, and the plan table is missing.** The page says
   "as listed below" with no list. 30 days back works; 32 days back is 403/1014 "Your plan allows 1 months of
   historical access." `python repro/01_historical_window.py`, output `repro/out/01_historical_window.txt`.
3. **Error 1014 is not on the error-code list, and its message hides the reason.** `error_message` always
   says the range exceeds the plan; only `error_detail` tells the plan month from the 100-day hourly cap.
   `python repro/02_error_1014.py`, output `repro/out/02_error_1014.txt`.
4. **`status.error_code` is documented as integer or string; it was always a string.** `python
   repro/03_error_code_type.py`, output `repro/out/03_error_code_type.txt`.
5. **No RWA page states its plan tier.** `quotes/latest` works on Basic for 1 credit. `python
   repro/04_plan_tier.py`, output `repro/out/04_plan_tier.txt`.

## Run it

```sh
uv sync
uv run pytest -q                 # tests, no key and no network needed
cp .env.example .env             # put your key in CMC_API_KEY
uv run ohl sample                # one sampling run (does nothing when the key is empty)
uv run ohl header                # the live line, with fetch times and stale flags
uv run ohl weekends              # drift, gap and stick rate per asset
```

A GitHub Actions workflow runs `ohl sample` every 15 minutes and commits the new data once per run.
When the `CMC_API_KEY` secret is empty, it logs a skip line and does nothing.

## Licence

MIT (see [LICENSE](LICENSE)).

## Third-party licences

Runtime dependencies, installed by `uv sync`, not copied into this repo:

| Package | Licence | Pulled in by |
|---|---|---|
| exchange_calendars | Apache-2.0 | direct (NYSE calendar) |
| httpx, httpcore | BSD-3-Clause | direct (HTTP) |
| pandas, numpy, toolz, python-dateutil, idna | BSD-3-Clause (numpy also MIT/Zlib/0BSD/CC0 parts) | exchange_calendars, httpx |
| anyio, h11, pyluach, korean_lunar_calendar | MIT | httpx, exchange_calendars |
| tzdata | Apache-2.0 | exchange_calendars |
| certifi | MPL-2.0 (unmodified) | httpx |
| typing_extensions | PSF-2.0 | anyio (transitive) |

Test only: pytest, pluggy, iniconfig (MIT), packaging (Apache-2.0 or BSD-2-Clause), Pygments (BSD-2-Clause).

---

Informational purposes only. Not financial advice.
