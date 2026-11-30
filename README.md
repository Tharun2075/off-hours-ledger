# Off-Hours Ledger

**Did the weekend move stick?**

Tokenized securities (tokenized stocks and ETFs) keep trading on chain while the US stock market is closed.
Off-Hours Ledger samples their prices from the CoinMarketCap API and keeps a public, dated ledger of what
happened between Friday's close and Monday's open, per asset, per issuer and per venue token:

- **Weekend drift**: Friday's close to the last price before the Monday open.
- **Monday gap**: Friday's close to the first price after the open.
- **Stick rate**: the share of past weekends where the Monday gap kept the drift's direction.

The live line reads: *"N tokenized securities trading >1% away from Friday's close right now"*.

These are historical statistics about past weekends. The project makes no predictions and gives no advice.

## Who it is for

- People who hold or track tokenized securities and want to know how often weekend prices carried into Monday.
- Researchers and journalists who need a dated, reproducible record of off-hours pricing.
- Issuers and venues comparing how their tokens tracked the underlying across closed markets.

## How it works

1. `src/ohl/calendar.py` reads the NYSE calendar (`exchange_calendars`, XNYS), including holidays and early closes.
   It samples every 15 minutes around the Friday close, the Monday open and through weekends, and sparsely otherwise.
2. `src/ohl/client.py` calls the API. Every call writes a receipt. Rate limits back off, and plan-locked endpoints are skipped.
   Per-run and per-day credit caps are checked before any call is made.
3. `src/ohl/store.py` keeps SQLite plus a JSON snapshot per run. Rows are compare-and-set on `last_updated`.
   A run lock makes a second run exit cleanly. Conflicting prices go to `data/review.jsonl` and are never auto-resolved.
4. `src/ohl/derive.py` and `src/ohl/stats.py` compute the drift, gap, stick rate and header.
   Every number carries its fetch timestamp and a stale flag; a price older than 30 minutes is stale and never scored.

## API endpoints used

| Endpoint | Used for | Credits |
|---|---|---|
| `/v5/real-world-assets/map` | list tokenized stocks and ETFs, refreshed once a day | 0 |
| `/v5/real-world-assets/quotes/latest` | price, per-token quotes and `last_updated` for every asset | 1 per 250 assets |
| `/v5/real-world-assets/quotes/historical` | hourly prices for past weekends (`ohl backfill`), 14 weekends back to 2026-08-28 | 1 per 100 data points |

Details, parameters and error handling: [docs/ENDPOINTS.md](docs/ENDPOINTS.md).
`uv run python scripts/check_endpoints.py` fails if this list and the code disagree.

## Call evidence

Every API call, including failed and rate-limited ones, leaves a receipt:

- `data/receipts/YYYY/MM/DD.jsonl`: one line per call, with time, endpoint, parameters, HTTP status, `error_code`,
  `credit_count` and the path of the raw body.
- `data/raw/YYYY/MM/DD/*.json.gz`: the raw response body, exactly as received.
- `data/snapshots/YYYY/MM/DD/HHMM.json`: the rows each run stored, with the receipts it used and its credit total.

The API key is sent only as a request header and is never written to receipts or raw files.

## Budget

On the Basic plan (15,000 credits a month), the schedule measured over November 2025 takes 1,766 samples.
That is 12% of the monthly credits, and no day goes over 96. See [docs/BUDGET.md](docs/BUDGET.md).

## API feedback

Gaps we hit in the API documentation are written up in [docs/FEEDBACK-NOTES.md](docs/FEEDBACK-NOTES.md).
Each one has a small script in [repro/](repro/) that shows it:

- the historical quotes page promises a plan table that is not there;
- error `1014` is returned but missing from the error-code list;
- `status.error_code` is typed as integer or string;
- no RWA page states which plan includes it;
- the maximum `limit` and number of ids per call are not documented.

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

MIT. Market calendar from `exchange_calendars` (Apache-2.0), HTTP via `httpx` (BSD-3-Clause).

---

Informational purposes only. Not financial advice.
