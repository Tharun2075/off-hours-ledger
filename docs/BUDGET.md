# Credit budget

Target: stay under 400 credits/day and far under the Basic plan (15,000 credits/month, 50 requests/minute).

## Cost of one sample

| Call | Count | Credits |
|---|---|---|
| map (stock + etf, once per UTC day) | 2+ | 0 |
| quotes/latest, ceil(N/250) requests | 1 for N <= 250 | 1 |
| retry after a 1008 | at most 1 | +1 worst case |

So a sample is **1 credit** (2 in the worst case with one retry) while fewer than 250 tokenized securities are
listed. Above 250 it is ceil(N/250).

## Samples per day (calendar.sample_mode)

| Period | Rule | Samples |
|---|---|---|
| Long closed window (weekend, holiday) | every 15 min | 96 / day |
| Friday last hour, Monday first hour | every 15 min | 4 + 4 |
| Overnight on weekdays | first quarter of each hour | ~17.5 |
| Regular session | first quarter of each even hour | ~3-4 |


## Month (measured, not estimated)

Running `calendar.sample_mode` over every 15-minute slot of November 2025 (with Thanksgiving) gives
**1,766 samples** (1,463 dense, 303 sparse), at most 96 on one day and at least 21. Reproduce with
`uv run python scripts/budget.py 2025-11`.

| Case | Credits/month | Share of Basic 15,000 | Worst day |
|---|---|---|---|
| N <= 250, no retries | 1,766 | 12% | 96 |
| N <= 250, every call retried | 3,532 | 24% | 192 |
| N <= 500 (2 chunks), every call retried | 7,064 | 47% | 384 |

All cases stay under the 400/day cap. The caps are enforced in code before each call:
`OHL_RUN_CREDIT_CAP` (default 8 per run) and `OHL_DAILY_CREDIT_CAP` (default 400, summed from receipts).
A capped call is not made and the run writes nothing.

Rate: at most 3 requests per run (2 map + 1 quotes), one run per 15 minutes, far below 50/minute.

GitHub Actions: a public repo has free minutes; a run takes ~30 s.
