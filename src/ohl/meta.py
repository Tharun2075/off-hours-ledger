"""Reference data next to the prices: asset info, the issuer list and token -> issuer links.

All parsers read raw API bodies, so the derived files can always be rebuilt from data/raw.
The sampler refreshes info and issuers/list once per UTC day (5 credits for ~900 ids).
"""
from __future__ import annotations

import gzip
import json
import math
from datetime import datetime
from pathlib import Path

from .backfill import all_receipts
from .client import ASSETS_LIST, INFO, ISSUER, ISSUERS_LIST, KEY_INFO, QUOTES_LATEST, CMCClient, credits_for

INFO_CHUNK = 250  # 1 credit per 250 ids, like quotes/latest
ISSUERS_PAGE = 100  # limit=500 is rejected with 4001 "Invalid parameter." (FEEDBACK-NOTES)
LIST_LIMIT = 250  # assets/list: 1 credit per 250 assets, sorted by rwa_rank
TOP_ISSUERS = 8  # single-issuer detail for the biggest issuers by token count, 1 credit each
ISSUER_TOKENS_SHOWN = 12


def parse_info(body: dict) -> dict[int, dict]:
    """{rwa_id: {industry, primary_exchange, website, founded}} from a /info body."""
    out = {}
    for a in (body.get("data") or {}).get("rwa_assets") or []:
        try:
            rid = int(a["rwa_id"])
        except (KeyError, TypeError, ValueError):
            continue
        out[rid] = {"industry": a.get("industry") or None, "primary_exchange": a.get("primary_exchange") or None,
                    "website": a.get("website") or None, "founded": a.get("founded") or None}
    return out


def parse_issuers(body: dict) -> dict[str, dict]:
    """{issuer_id: {name, website, num_tokens}} from an /issuers/list body."""
    rows = (body.get("data") or {}).get("issuers") or []
    return {r["issuer_id"]: {"name": r.get("name"), "website": r.get("website"), "num_tokens": r.get("num_tokens")}
            for r in rows if r.get("issuer_id")}


def token_issuers(body: dict) -> dict[int, dict[str, str]]:
    """{rwa_id: {issuer_id: issuer_name}} from a /quotes/latest body (tokens[].issuer_id)."""
    out: dict[int, dict[str, str]] = {}
    for a in (body.get("data") or {}).get("rwa_assets") or []:
        try:
            rid = int(a["rwa_id"])
        except (KeyError, TypeError, ValueError):
            continue
        for t in a.get("tokens") or []:
            if t.get("issuer_id"):
                out.setdefault(rid, {})[t["issuer_id"]] = t.get("issuer_name") or t["issuer_id"]
    return out


def parse_key_info(body: dict) -> dict:
    """Credits used/left this month from a /v1/key/info body ({} when refused)."""
    d = (body or {}).get("data") or {}
    plan, use = d.get("plan") or {}, d.get("usage") or {}
    month = use.get("current_month") or {}
    if month.get("credits_used") is None:
        return {}
    return {"month_used": month.get("credits_used"), "month_left": month.get("credits_left"),
            "month_limit": plan.get("credit_limit_monthly"),
            "reset": plan.get("credit_limit_monthly_reset_timestamp"),
            "day_used": (use.get("current_day") or {}).get("credits_used")}


def parse_assets_list(body: dict) -> dict[int, dict]:
    """{rwa_id: {rank, tokenized_market_cap, avg_price}} from an /assets/list body; rows with rwa_id null are skipped."""
    out = {}
    for a in (body.get("data") or {}).get("rwa_assets") or []:
        try:
            rid = int(a["rwa_id"])
        except (KeyError, TypeError, ValueError):
            continue
        out[rid] = {"rank": a.get("rwa_rank"), "tokenized_market_cap": a.get("tokenized_market_cap"),
                    "avg_price": a.get("average_tokenized_price")}
    return out


def parse_issuer(body: dict) -> dict | None:
    """{issuer_id, name, num_tokens, tokens: [{symbol, name, crypto_id, rwa_id}]} from a single /issuers body."""
    d = body.get("data") or {}
    if not isinstance(d, dict) or not d.get("issuer_id"):
        return None
    toks = [{"symbol": t.get("symbol"), "name": t.get("name"), "crypto_id": t.get("crypto_id"), "rwa_id": t.get("rwa_id")}
            for t in d.get("tokens") or []]
    return {"issuer_id": d["issuer_id"], "name": d.get("name"), "num_tokens": d.get("num_tokens"), "tokens": toks}


def _ok(r: dict) -> bool:
    return (r.get("http_status") or r.get("http")) == 200 and str(r.get("error_code")) in ("0", "None")


def latest_bodies(data_dir: Path, recs: list[dict], endpoint: str) -> list[tuple[dict, dict]]:
    """(receipt, body) for every OK call to endpoint on the newest UTC day that has one, oldest first."""
    ok = [r for r in recs if r.get("endpoint") == endpoint and _ok(r)]
    if not ok:
        return []
    day = max(r["ts"][:10] for r in ok)
    out = []
    for r in sorted((r for r in ok if r["ts"][:10] == day), key=lambda r: (r["ts"], r["raw_path"])):
        p = Path(data_dir).parent / r["raw_path"]
        if p.exists():
            out.append((r, json.loads(gzip.decompress(p.read_bytes()))))
    return out


def load(data_dir: Path, recs: list[dict]) -> dict:
    """Merged reference data with the receipt ids that back each part."""
    info, info_rids = {}, []
    for r, body in latest_bodies(data_dir, recs, INFO):
        info.update(parse_info(body))
        info_rids.append(r["receipt_id"])
    iss, iss_rids = {}, []
    for r, body in latest_bodies(data_dir, recs, ISSUERS_LIST):
        iss.update(parse_issuers(body))
        iss_rids.append(r["receipt_id"])
    links: dict[int, dict[str, str]] = {}
    link_rid: dict[int, str] = {}
    # every quotes/latest body (newest wins), so an asset keeps its issuers if a later chunk misses it
    for r in sorted((r for r in recs if r.get("endpoint") == QUOTES_LATEST and _ok(r)), key=lambda r: r["ts"]):
        p = Path(data_dir).parent / r["raw_path"]
        if not p.exists():
            continue
        for rid, m in token_issuers(json.loads(gzip.decompress(p.read_bytes()))).items():
            links[rid] = m
            link_rid[rid] = r["receipt_id"]
    ranks, rank_rid = {}, None
    for r, body in latest_bodies(data_dir, recs, ASSETS_LIST):
        ranks.update(parse_assets_list(body))
        rank_rid = r["receipt_id"]
    detail = {}
    for r, body in latest_bodies(data_dir, recs, ISSUER):
        if (d := parse_issuer(body)):
            detail[d["issuer_id"]] = {**d, "receipt_id": r["receipt_id"]}
    usage = {}
    for r, body in latest_bodies(data_dir, recs, KEY_INFO):  # newest call of the newest day wins
        if parse_key_info(body):
            usage = {**parse_key_info(body), "ts": r["ts"], "receipt_id": r["receipt_id"]}
    return {"info": info, "info_rids": info_rids, "issuers": iss, "issuer_rids": iss_rids,
            "links": links, "link_rid": link_rid, "key_usage": usage or None,
            "ranks": ranks, "rank_rid": rank_rid, "issuer_detail": detail}


def refresh(client: CMCClient, data_dir: Path, ids: list[int], now: datetime) -> list[str]:
    """Once per UTC day: /info for the tracked ids, /issuers/list and /v1/key/info (0 credits). Returns notes; never raises on API errors."""
    state = Path(data_dir) / "state" / "meta_day.json"
    day = now.strftime("%Y-%m-%d")
    if state.exists() and json.loads(state.read_text()).get("day") == day:
        return []
    notes = []
    for i in range(0, len(ids), INFO_CHUNK):
        chunk = ids[i:i + INFO_CHUNK]
        res = client.get(INFO, {"rwa_id": ",".join(map(str, chunk)), "skip_invalid": "true"},
                         credits_for(INFO, len(chunk)))
        if not res.ok:
            return notes + [f"info: {res.kind} {res.error_code}"]
    start = 1
    for _ in range(math.ceil(500 / ISSUERS_PAGE)):
        res = client.get(ISSUERS_LIST, {"start": start, "limit": ISSUERS_PAGE}, 1)
        if not res.ok:
            return notes + [f"issuers/list: {res.kind} {res.error_code}"]
        if not ((res.data or {}).get("has_more")):
            break
        start += ISSUERS_PAGE
    res = client.get(KEY_INFO, {}, 0)
    if not res.ok:  # budget panel only; the reference data above is still good for today
        notes.append(f"key/info: {res.kind} {res.error_code}")
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"day": day}) + "\n")
    return notes


def refresh_extra(client: CMCClient, data_dir: Path, now: datetime) -> list[str]:
    """Once per UTC day, after refresh(): /assets/list (rank, tokenized market cap) and the single-issuer
    detail of the TOP_ISSUERS biggest issuers. Each call runs only while the run's credit cap has room;
    what is left waits for the next run of the same day. Returns notes; never raises on API errors."""
    state = Path(data_dir) / "state" / "meta_extra_day.json"
    day = now.strftime("%Y-%m-%d")
    st = json.loads(state.read_text()) if state.exists() else {}
    done = set(st.get("done", [])) if st.get("day") == day else set()
    recs = [r for r in all_receipts(data_dir) if r.get("endpoint") == ISSUERS_LIST]
    iss = {}
    for _, body in latest_bodies(data_dir, recs, ISSUERS_LIST):
        iss.update(parse_issuers(body))
    todo = ["list"] + [i for i, _ in sorted(iss.items(), key=lambda kv: -(kv[1].get("num_tokens") or 0))[:TOP_ISSUERS]]
    notes = []
    for item in todo:
        if item in done:
            continue
        if client.spent + 1 > client.run_credit_cap:
            break
        if item == "list":
            res = client.get(ASSETS_LIST, {"start": 1, "limit": LIST_LIMIT}, credits_for(ASSETS_LIST, LIST_LIMIT))
        else:
            res = client.get(ISSUER, {"issuer_id": item, "limit": 250}, 1)
        if not res.ok:
            notes.append(f"{'assets/list' if item == 'list' else 'issuer'}: {res.kind} {res.error_code}")
            if res.kind == "plan_locked" or str(res.error_code) == "1006":
                done.add(item)
            continue
        done.add(item)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"day": day, "done": sorted(done)}) + "\n")
    return notes
