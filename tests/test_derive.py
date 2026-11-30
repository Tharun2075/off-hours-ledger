"""Derived header and weekends read only stored rows, and skip stale ones."""
from datetime import datetime, timezone

from ohl import derive
from ohl.store import Store


def row(price, lu, stale=False):
    return {"fetched_at": lu, "rwa_id": 101, "crypto_id": 9001, "symbol": "TSLAx", "rwa_symbol": "TSLA",
            "asset_type": "stock", "issuer_id": "a" * 24, "issuer_name": "Backed", "price": price,
            "last_updated": lu, "stale": stale, "stale_minutes": 0.0}


def test_header_and_weekend(tmp_path):
    s = Store(tmp_path / "data")
    s.ingest([row(100.0, "2025-12-05T20:58:00Z"), row(103.0, "2025-12-08T14:15:00Z"),
              row(102.0, "2025-12-08T14:45:00Z")])
    h = derive.header(s, datetime(2025, 12, 8, 15, 0, tzinfo=timezone.utc))
    assert h["count"] == 1 and h["rows"][0]["fri_close"] == 100.0
    wk = [w for w in derive.weekends(s, datetime(2025, 12, 8, 15, 0, tzinfo=timezone.utc), n=1)]
    assert len(wk) == 1 and wk[0]["stuck"] is True and wk[0]["label"] == "TSLAx (Backed)"


def test_cli_sample_without_key_is_a_noop(tmp_path, monkeypatch, capsys):
    from ohl import cli
    monkeypatch.delenv("CMC_API_KEY", raising=False)
    assert cli.main(["--data", str(tmp_path / "d"), "sample"]) == 0
    assert "CMC_API_KEY is empty" in capsys.readouterr().out
    assert not (tmp_path / "d").exists()
