"""ohl sample | rebuild | header | weekends"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import derive, sampler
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
