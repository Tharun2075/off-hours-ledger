"""store.py: compare-and-set on last_updated, conflicts to review.jsonl, lock file."""
import json

from ohl.store import Store


def row(price, last_updated, fetched_at="2025-12-06T12:00:05Z", crypto_id=9001):
    return {
        "fetched_at": fetched_at, "rwa_id": 101, "crypto_id": crypto_id, "symbol": "TSLAx",
        "rwa_symbol": "TSLA", "asset_type": "stock", "issuer_id": "backed",
        "issuer_name": "Backed Finance", "price": price, "last_updated": last_updated,
        "stale": False, "stale_minutes": 2,
    }


def test_newer_last_updated_is_written(data_dir):
    s = Store(data_dir)
    assert s.ingest([row(100.0, "2025-12-06T11:00:00Z")]).inserted == 1
    assert s.ingest([row(101.0, "2025-12-06T11:15:00Z")]).inserted == 1
    assert s.count_rows() == 2


def test_same_last_updated_same_price_is_skipped(data_dir):
    s = Store(data_dir)
    s.ingest([row(100.0, "2025-12-06T11:00:00Z")])
    r = s.ingest([row(100.2, "2025-12-06T11:00:00Z")])
    assert (r.inserted, r.skipped, r.conflicts) == (0, 1, 0)


def test_older_row_with_big_price_difference_goes_to_review(data_dir):
    s = Store(data_dir)
    s.ingest([row(100.0, "2025-12-06T11:15:00Z")])
    r = s.ingest([row(101.0, "2025-12-06T11:00:00Z")])  # stored is newer, +1% price
    assert (r.inserted, r.conflicts) == (0, 1)
    lines = (data_dir / "review.jsonl").read_text().splitlines()
    assert len(lines) == 1
    c = json.loads(lines[0])
    assert c["stored"]["price"] == 100.0 and c["incoming"]["price"] == 101.0
    assert c["resolved"] is False
    # never auto-resolved: stored value unchanged
    assert s.latest(101, 9001)["price"] == 100.0


def test_older_row_with_small_difference_is_skipped(data_dir):
    s = Store(data_dir)
    s.ingest([row(100.0, "2025-12-06T11:15:00Z")])
    r = s.ingest([row(100.4, "2025-12-06T11:00:00Z")])
    assert (r.inserted, r.skipped, r.conflicts) == (0, 1, 0)
    assert not (data_dir / "review.jsonl").exists()


def test_lock_blocks_second_holder(data_dir):
    a, b = Store(data_dir), Store(data_dir)
    with a.lock() as got_a:
        assert got_a
        with b.lock() as got_b:
            assert not got_b
    with b.lock() as again:
        assert again


def test_rebuild_from_snapshots(data_dir):
    s = Store(data_dir)
    s.write_snapshot("2025-12-06T12:00:05Z", [row(100.0, "2025-12-06T11:58:00Z")], meta={})
    (data_dir / "ohl.db").unlink()
    s2 = Store(data_dir)
    assert s2.count_rows() == 1
