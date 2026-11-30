# API feedback repros

One script per item in `docs/FEEDBACK-NOTES.md`. Each needs `CMC_API_KEY` in the environment, uses only the
Python standard library, prints the request, the HTTP status and the `status` fields (never the key), and
costs at most 1 credit.

    CMC_API_KEY=... python repro/05_map_limit.py

`out/` holds the output of one live run of each script on the Basic plan (2026-11-30).
