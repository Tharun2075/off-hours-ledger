"""ohl sample | rebuild | header | weekends | derive | backfill | import-backfill | venues"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import backfill, derive, publish, sampler, venues
from .client import CMCClient
from .store import Store

DISCLAIMER = "Informational purposes only. Not financial advice."


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ohl", description="Off-Hours Ledger. " + DISCLAIMER)
    p.add_argument("--data", default=os.environ.get("OHL_DATA_DIR", "data"))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="take one sample if the schedule says so")
    s.add_argument("--force", action="store_true", help="sample even off-schedule")
    sub.add_parser("rebuild", help="rebuild the SQLite index from committed snapshots")
    sub.add_parser("header", help="print the live header as JSON")
    sub.add_parser("weekends", help="print per-weekend drift, gap and stick as JSON")
    sub.add_parser("derive", help="write data/derived/ (summary, assets, asset/, issuers, receipts/, coverage)")
    b = sub.add_parser("backfill", help="fetch hourly history for past weekends (budget-guarded)")
    b.add_argument("--friday", required=True, action="append", help="YYYY-MM-DD, repeatable")
    b.add_argument("--ids", required=True, help="comma list of rwa_id (crypto_id with --tokens)")
    b.add_argument("--tokens", action="store_true", help="per issuer token history by crypto_id")
    b.add_argument("--max-credits", type=int, default=10, help="stop before spending more (default 10)")
    b.add_argument("--chunk", type=int, default=backfill.CHUNK)
    i = sub.add_parser("import-backfill", help="copy a backfill dir (receipts.jsonl, raw/, map.json) into data/")
    i.add_argument("dir")
    v = sub.add_parser("venues", help="per-venue prices of the top-10 held tokens (off until --enable)")
    vg = v.add_mutually_exclusive_group()
    vg.add_argument("--enable", action="store_true", help="let the hourly sampler fetch venues when the plan check passes")
    vg.add_argument("--disable", action="store_true", help="switch venue fetching off")
    vg.add_argument("--probe", action="store_true", help="one market-pairs call that ignores the stored lock (<= 1 credit)")
    vg.add_argument("--run", action="store_true", help="fetch due tokens now (same guards as the sampler)")
    a = p.parse_args(argv)
    data = Path(a.data)
    now = datetime.now(timezone.utc).replace(microsecond=0)

    if a.cmd == "sample":
        key = os.environ.get("CMC_API_KEY", "")
        if not key:
            print("ohl: CMC_API_KEY is empty, nothing sampled")
            return 0
        rep = sampler.run(now, CMCClient(key, data_dir=data), Store(data), force=a.force)
        print(json.dumps(rep.__dict__, default=str))
        return rep.exit_code
    if a.cmd == "derive":
        print(json.dumps(publish.write(data, now)))
        return 0
    if a.cmd == "import-backfill":
        print(json.dumps(backfill.import_dir(Path(a.dir), data)))
        return 0
    if a.cmd == "venues":
        if a.enable or a.disable:
            venues.set_enabled(data, a.enable)
        out = {"enabled": venues.enabled(data), "state": str(data / "state" / venues.STATE)}
        if a.probe or a.run:
            key = os.environ.get("CMC_API_KEY", "")
            if not key:
                print("ohl: CMC_API_KEY is empty, nothing fetched")
                return 0
            client = CMCClient(key, data_dir=data)
            out["probe" if a.probe else "notes"] = (venues.probe(client, data) if a.probe
                                                     else venues.run(client, data, now, force=True))
        out["derived"] = {k: v for k, v in venues.derive(data, backfill.all_receipts(data)).items() if k != "tokens"}
        print(json.dumps(out, indent=1, default=str))
        return 0
    if a.cmd == "backfill":
        key = os.environ.get("CMC_API_KEY", "")
        if not key:
            print("ohl: CMC_API_KEY is empty, nothing fetched")
            return 0
        from datetime import date
        ids = [int(x) for x in a.ids.split(",") if x.strip()]
        client = CMCClient(key, data_dir=data, run_credit_cap=a.max_credits)
        total = {"calls": 0, "credits": 0, "stopped": None}
        for f in a.friday:
            start, end = backfill.weekend_span(date.fromisoformat(f))
            rep = (backfill.fetch_tokens if a.tokens else backfill.fetch)(client, ids, start, end, max_credits=a.max_credits - total["credits"],
                                 chunk=a.chunk)
            total = {"calls": total["calls"] + rep["calls"], "credits": total["credits"] + rep["credits"],
                     "stopped": rep["stopped"]}
            if rep["stopped"]:
                break
        print(json.dumps(total))
        return 0 if not total["stopped"] else 3
    store = Store(data)
    if a.cmd == "rebuild":
        print(f"indexed {store.count_rows()} rows")
    elif a.cmd == "header":
        print(json.dumps({**derive.header(store, now), "note": DISCLAIMER}, indent=1))
    elif a.cmd == "weekends":
        print(json.dumps({"weekends": derive.weekends(store, now), "note": DISCLAIMER}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
