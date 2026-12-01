

def test_token_history_reads_one_and_many_id_bodies(tmp_path):
    """v2 /cryptocurrency/quotes/historical: data is the token for one id, {id: token} for several."""
    import gzip, json
    from ohl import backfill
    from ohl.client import TOKEN_HISTORICAL
    data = tmp_path / "data"
    (data / "raw").mkdir(parents=True)
    (data / "receipts").mkdir()
    q = lambda ts, p: {"timestamp": ts, "quote": {"USD": {"price": p}}}
    bodies = {"one": {"data": {"id": 7, "quotes": [q("2026-11-27T20:00:00.000Z", 10.5)]}},
              "many": {"data": {"7": {"id": 7, "quotes": [q("2026-11-27T20:00:00.000Z", 99), q("2026-11-27T21:00:00.000Z", 11)]},
                                "8": {"id": 8, "quotes": [q("2026-11-27T20:00:00.000Z", 3)]}}}}
    lines = []
    for name, body in bodies.items():
        (data / "raw" / f"{name}.json.gz").write_bytes(gzip.compress(json.dumps(body).encode()))
        lines.append(json.dumps({"endpoint": TOKEN_HISTORICAL, "http_status": 200, "error_code": 0, "credit_count": 1,
                                 "raw_path": f"data/raw/{name}.json.gz", "receipt_id": name}))
    (data / "receipts" / "t.jsonl").write_text("\n".join(lines) + "\n")
    pts = backfill.token_history(data)
    assert sorted(pts) == [7, 8] and len(pts[7]) == 2
    first = min(pts[7])
    assert pts[7][first] == (10.5, "one")  # an earlier call is never overwritten
    assert pts[8][first] == (3.0, "many")
