# API feedback repros

One script per item in `docs/FEEDBACK-NOTES.md`. Each needs `CMC_API_KEY` in the environment, prints the
HTTP status and the `status` object only (never the key), and costs at most 1 credit.

    CMC_API_KEY=... sh repro/01_historical_plan_window.sh
