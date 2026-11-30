"""Call evidence: one JSONL line per HTTP attempt plus the gzipped raw body."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def receipt_id(raw_path: str) -> str:
    """Stable id of a call: hash of the repo path of its raw body."""
    return hashlib.sha256(raw_path.encode()).hexdigest()[:12]


class Receipts:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    def _day_file(self, ts: datetime) -> Path:
        return self.data_dir / "receipts" / ts.strftime("%Y/%m") / f"{ts:%d}.jsonl"

    def write(self, ts: datetime, endpoint: str, params: dict, http_status: int,
              error_code: int | None, credit_count: int, body: bytes, extra: dict | None = None) -> dict:
        ts = ts.astimezone(timezone.utc)
        slug = re.sub(r"[^a-z0-9]+", "-", endpoint.lower()).strip("-")
        raw_dir = self.data_dir / "raw" / ts.strftime("%Y/%m/%d")
        raw_dir.mkdir(parents=True, exist_ok=True)
        n = 0
        while (raw := raw_dir / f"{ts:%H%M%S}-{slug}-{n}.json.gz").exists():
            n += 1
        raw.write_bytes(gzip.compress(body, mtime=0))
        rec = {
            "ts": iso(ts),
            "endpoint": endpoint,
            "params": params,
            "http_status": http_status,
            "error_code": error_code,
            "credit_count": credit_count,
            "raw_path": raw.relative_to(self.data_dir.parent).as_posix(),
            **(extra or {}),
        }
        rec["receipt_id"] = receipt_id(rec["raw_path"])
        f = self._day_file(ts)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        return rec

    def credits_on(self, ts: datetime) -> int:
        f = self._day_file(ts.astimezone(timezone.utc))
        if not f.exists():
            return 0
        return sum(json.loads(line).get("credit_count") or 0 for line in f.read_text().splitlines() if line)
