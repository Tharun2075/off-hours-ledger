"""Print the README table: the 10 most-held tokenized securities and the per-issuer stick rate.

"Most held" = largest tokenized_market_cap in the newest quotes/latest receipts (value held in tokens).
Weekend columns come from data/derived/asset/<rwa_id>.json; issuer rows from data/derived/issuers.json.
Reads committed files only (0 credits). Usage: uv run python scripts/top_held.py [N]
"""
import gzip
import json
import statistics
import sys
from pathlib import Path

from ohl import backfill, meta
from ohl.client import QUOTES_LATEST

DATA = Path(__file__).resolve().parent.parent / "data"


def main(n: int = 10) -> None:
    recs = backfill.all_receipts(DATA)
    ok = sorted((r for r in recs if r.get("endpoint") == QUOTES_LATEST and meta._ok(r)), key=lambda r: r["ts"])
    caps: dict[int, tuple[float, dict, str]] = {}
    for r in ok:  # newest receipt wins per asset
        p = DATA.parent / r["raw_path"]
        if p.exists():
            data = json.loads(gzip.decompress(p.read_bytes())).get("data")
            for a in (data or {}).get("rwa_assets") or []:
                caps[a["rwa_id"]] = (a.get("tokenized_market_cap") or 0, a, r["receipt_id"])
    top = sorted(caps.items(), key=lambda kv: -kv[1][0])
    print("| # | Symbol | Held in tokens (USD) | Top issuer (share of token cap) | Primary exchange | Weekends | "
          "Median weekend drift | Stuck | Receipt |")
    print("|---|---|---|---|---|---|---|---|---|")
    shown = 0
    for rid, (cap, a, receipt) in top:
        f = DATA / "derived" / "asset" / f"{rid}.json"
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        wk = d["weekends"]
        drift = [abs(w["drift_pct"]) for w in wk if w.get("drift_pct") is not None]
        scored = [w for w in wk if w.get("stuck") is not None]
        toks = [t for t in a.get("tokens") or [] if t.get("market_cap")]
        best = max(toks, key=lambda t: t["market_cap"]) if toks else None
        who = f"{best['issuer_name']} ({best['market_cap'] / cap:.0%})" if best and cap else "—"
        shown += 1
        print(f"| {shown} | {d['symbol']} | {cap:,.0f} | {who} | {(d.get('info') or {}).get('primary_exchange') or '—'} | "
              f"{len(wk)} | {statistics.median(drift):.2f}% | {sum(w['stuck'] for w in scored)}/{len(scored)} | "
              f"`{receipt}` |" if drift else f"| {shown} | {d['symbol']} | {cap:,.0f} | {who} | — | {len(wk)} | — | — | `{receipt}` |")
        if shown == n:
            break
    print()
    print("| Issuer | Securities | Asset-weekends scored | Stuck | Stick rate | Median weekend drift |")
    print("|---|---|---|---|---|---|")
    for i in sorted(json.loads((DATA / "derived" / "issuers.json").read_text()), key=lambda i: -i["n_scored"]):
        if i["n_scored"]:
            print(f"| {i['issuer_name']} | {i['n_assets']} | {i['n_scored']:,} | {i['n_stuck']:,} | "
                  f"{i['stick_rate']:.0%} | {i['median_abs_drift_pct']:.2f}% |")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
