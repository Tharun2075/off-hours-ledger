# shared helper: call <path> <query>; prints HTTP status and the status object
: "${CMC_API_KEY:?set CMC_API_KEY}"
call() {
  body=$(mktemp)
  code=$(curl -s -o "$body" -w '%{http_code}' -G "https://pro-api.coinmarketcap.com$1" \
    -H "X-CMC_PRO_API_KEY: $CMC_API_KEY" -H 'Accept: application/json' --data "$2")
  echo "GET $1?$2 -> HTTP $code"
  python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1])).get("status"), indent=1))' "$body"
  rm -f "$body"
}
