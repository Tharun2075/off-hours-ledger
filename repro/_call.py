"""Shared helper: call(path, params) prints the request, HTTP status, the `status` object and the
size of `data`. Never prints the key. Needs CMC_API_KEY in the environment."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://pro-api.coinmarketcap.com"


def call(path, params):
    key = os.environ.get("CMC_API_KEY")
    if not key:
        sys.exit("set CMC_API_KEY")
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{BASE}{path}?{q}", headers={"X-CMC_PRO_API_KEY": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, body = r.status, json.load(r)
    except urllib.error.HTTPError as e:
        code, body = e.code, json.load(e)
    status, data = body.get("status") or {}, body.get("data")
    print(f"GET {path}?{q} -> HTTP {code}")
    for k in ("error_code", "error_message", "error_detail", "credit_count"):
        if k not in status:
            continue
        v = status.get(k)
        print(f"  status.{k} = {v!r} ({type(v).__name__})")
    if isinstance(data, dict) and "rwa_assets" in data:
        data = data["rwa_assets"]
    print("  data items:", len(data) if isinstance(data, (list, dict)) else data)
    return code, body
