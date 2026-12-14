#!/bin/bash
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="${LEAK_URL:-http://localhost:5678/webhook/leak-check}"
run_one() {
  local key="$1"; local payload="$DIR/tests/test-${key}.json"; local out="$DIR/tests/test-${key}-response.json"
  echo "=== TEST $key $(TZ=America/Los_Angeles date '+%H:%M:%S PST') ==="
  local code start end elapsed
  start=$(date +%s)
  code=$(curl -s -o "$out" -w "%{http_code}" --max-time 240 -X POST "$URL" -H "Content-Type: application/json" --data @"$payload")
  end=$(date +%s); elapsed=$((end - start))
  echo "HTTP $code in ${elapsed}s"
  if [ "$code" = "200" ]; then python3 - "$out" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
print("ranking:", d.get("ranking"), "counts:", d.get("counts"), "at_stake/night:", d.get("at_stake_gal_per_night"), "30n gal:", d.get("at_stake_gal_30_nights"), "30n $:", d.get("at_stake_cost_30_nights"))
for p in d.get("premises", []):
    print(" ", p["name"], "total", p.get("closed_total_gal"), "base", p.get("baseline_gal"), "excess", p.get("excess_gal"), "run", p.get("longest_flowing_run"), "missing", p.get("missing_readings"), p.get("tier"), "rank", p.get("rank"), "| brief:", (p.get("owner_brief") or "-")[:200])
PYEOF
  else echo "FAILED - see $out"; head -c 500 "$out"; echo; fi
}
run_one T1; sleep 75; run_one T2; sleep 75; run_one T3; sleep 75; run_one T4; sleep 75; run_one T5
