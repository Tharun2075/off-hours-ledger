"""Storage: committed JSON snapshots (source of truth) + a local SQLite index rebuilt from them.

Compare-and-set on last_updated: a row is written only if it is newer than what is stored.
An older row whose price differs by more than 0.5% is a conflict: it goes to review.jsonl
and is never resolved automatically.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

CONFLICT_PCT = 0.005
STALE_LOCK_SECONDS = 20 * 60

COLUMNS = ("rwa_id", "crypto_id", "last_updated", "fetched_at", "symbol", "rwa_symbol", "asset_type",
           "issuer_id", "issuer_name", "price", "stale", "stale_minutes")


@dataclass
class IngestResult:
    inserted: int = 0
    skipped: int = 0
    conflicts: int = 0


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.data_dir / ".ohl.lock"
        self.review_path = self.data_dir / "review.jsonl"
        db_path = self.data_dir / "ohl.db"
        fresh = not db_path.exists()
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS quotes (rwa_id INTEGER, crypto_id INTEGER, last_updated TEXT,"
            " fetched_at TEXT, symbol TEXT, rwa_symbol TEXT, asset_type TEXT, issuer_id TEXT,"
            " issuer_name TEXT, price REAL, stale INTEGER, stale_minutes REAL,"
            " PRIMARY KEY (rwa_id, crypto_id, last_updated))"
        )
        if fresh:
            self.rebuild()

    @contextmanager
    def lock(self):
        """Yields True if this process holds the lock, False if another run does."""
        got = self._acquire()
        try:
            yield got
        finally:
            if got:
                self.lock_path.unlink(missing_ok=True)

    def _acquire(self) -> bool:
        for _ in range(2):
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    age = time.time() - self.lock_path.stat().st_mtime
                except FileNotFoundError:
                    continue
                if age < STALE_LOCK_SECONDS:
                    return False
                self.lock_path.unlink(missing_ok=True)  # a crashed run left it behind
                continue
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        return False

    def latest(self, rwa_id: int, crypto_id: int) -> dict | None:
        r = self.db.execute("SELECT * FROM quotes WHERE rwa_id=? AND crypto_id=? ORDER BY last_updated DESC LIMIT 1",
                            (rwa_id, crypto_id)).fetchone()
        return dict(r) if r else None

    def count_rows(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]

    def ingest(self, rows, *, review: bool = True) -> IngestResult:
        out = IngestResult()
        for row in rows:
            cur = self.latest(row["rwa_id"], row["crypto_id"])
            if cur is None or row["last_updated"] > cur["last_updated"]:
                self.db.execute(f"INSERT OR IGNORE INTO quotes ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                                [row.get(c) for c in COLUMNS])
                out.inserted += 1
            elif cur["price"] and row["price"] is not None and abs(row["price"] / cur["price"] - 1) > CONFLICT_PCT:
                out.conflicts += 1
                if review:
                    with self.review_path.open("a") as fh:
                        fh.write(json.dumps({"key": [row["rwa_id"], row["crypto_id"]], "stored": cur,
                                             "incoming": row, "resolved": False}, sort_keys=True) + "\n")
            else:
                out.skipped += 1
        self.db.commit()
        return out

    def snapshot_path(self, fetched_at: str) -> Path:
        t = datetime.strptime(fetched_at, "%Y-%m-%dT%H:%M:%SZ")
        return self.data_dir / "snapshots" / t.strftime("%Y/%m/%d") / f"{t:%H%M}.json"

    def write_snapshot(self, fetched_at: str, rows, meta: dict) -> Path:
        p = self.snapshot_path(fetched_at)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"fetched_at": fetched_at, **meta, "rows": rows}, indent=1, sort_keys=True) + "\n")
        return p

    def rebuild(self) -> int:
        """Re-index every committed snapshot. Never writes review entries."""
        n = 0
        for p in sorted((self.data_dir / "snapshots").rglob("*.json")):
            n += self.ingest(json.loads(p.read_text()).get("rows", []), review=False).inserted
        return n
