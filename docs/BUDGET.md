# Credit budget

Target: stay under 400 credits/day and far under the Basic plan (15,000 credits/month, 50 requests/minute).

## Cost of one sample

| Call | Count | Credits |
|---|---|---|
| map (stock + etf, once per UTC day) | 2+ | 0 |
| quotes/latest, ceil(N/250) requests | 1 for N <= 250 | 1 |
| retry after a 1008 | at most 1 | +1 worst case |

So a sample is **1 credit** (2 in the worst case with one retry) while fewer than 250 tokenized securities are
listed. Above 250 it is ceil(N/250): 4 credits for the 912 listed on 2026-11-30.

## Samples per day (calendar.sample_mode)

| Period | Rule | Samples |
|---|---|---|
| Long closed window (weekend, holiday) | every 15 min | 96 / day |
| Friday last hour, Monday first hour | every 15 min | 4 + 4 |
| Overnight on weekdays | first quarter of each hour | ~17.5 |
| Regular session | first quarter of each even hour | ~3-4 |


## December 2026 on Basic (measured, not estimated)

The live map lists **912 tokenized stocks and ETFs** (786 + 126, 2026-11-30), so one sample asks
`quotes/latest` in ceil(912/250) = **4 requests of up to 250 ids = 4 credits**. Running `calendar.sample_mode`
over every 15-minute slot of December 2026 (Christmas closed) gives **1,589 samples**.
Reproduce with `uv run python scripts/budget.py 2026-12 912 25`.

| Item | Credits in December | Share of 15,000 |
|---|---|---|
| Sampler, 1,589 samples x 4 | 6,356 | 42% |
| Reference data once per UTC day: `info` ceil(912/250) = 4 + `issuers/list` 1 (25 issuers, one page of 100) = 5, x 31 days | 155 | 1% |
| `/v1/key/info` once per UTC day (credit check for the page chip; receipt `3f9b0e0b4cbe` shows `credit_count` 0) | 0 | 0% |
| **Planned total** (6,356 + 155) | **6,511** | **43%** |
| Venue prices (`ohl venues`): **off on Basic** (market-pairs is plan-locked); if switched on, at most 10 tokens x 4 a day + 1 exchange map = 41/day x 31 | 0 now; at most 1,271 | 8% |
| Total if venues are switched on (6,511 + 1,271) | 7,782 | 52% |
| `ohl derive` (reads committed files only) | 0 | 0% |
| Hard ceiling: daily cap 400 x 31 days, even if every call is retried | 12,400 | 83% |
| Reserve left under the ceiling (repros, one-off history patches) | 2,600 | 17% |

So with the sampler every 15 minutes all month, December needs 6,511 of 15,000 credits and leaves 8,489.
`market-pairs/list` is refused on our Basic key (403/1006, 0 credits; re-probed 2026-12-01, receipt `ac6af5525e81`),
so `ohl venues` stays off and costs nothing. Switched on after a plan upgrade it adds at most 1,271 credits
(7,782 of 15,000 in total, leaves 7,218); it also keeps 4 credits per remaining quote sample of the day in reserve,
so venues can never push the sampler over the 400/day cap. Tested in `tests/test_venues.py`.
Cross-check from the API itself: `/v1/key/info` on 2026-11-30T19:52Z reported 3,281 credits used in November and
11,719 left (receipt `3f9b0e0b4cbe`); the counter resets 2026-12-01T00:00Z, and the page shows the latest reading.

Survives to 25 December: through 2026-12-25 the schedule takes 1,253 samples = **5,012 credits** (10,024 if every
call were retried). The daily cap bounds it harder: 25 days x 400 = **10,000 credits at most** by the end of the
25th, leaving at least 5,000. The worst day is 96 samples x 4 + 5 reference = 389 credits, under the 400 cap, so a normal day
is never cut short; a day with many retries stops at 400 and resumes after 00:00 UTC.

Not in December: `/quotes/historical` backfill. Basic serves only one month back (see FEEDBACK-NOTES.md F2),
and live sampling covers the new weekends, so no history call is planned.

November 2025 for comparison: 1,766 samples (Thanksgiving), `uv run python scripts/budget.py 2025-11`.

The caps are enforced in code before each call:
`OHL_RUN_CREDIT_CAP` (default 12 per run: the first run of a UTC day takes 4 + 5 = 9) and `OHL_DAILY_CREDIT_CAP` (default 400, summed from receipts).
A capped call is not made and the run writes nothing.

Rate: 4 quotes requests per run; the first run of a UTC day also reads the map (about 32 pages of 250, 0 credits), so at most ~36 requests in one run, one run per 15 minutes; under the 50 requests/minute limit.

GitHub Actions: a public repo has free minutes; a run takes ~30 s.
