#!/usr/bin/env bash
# Smoke test: build and start EarlyRx with docker compose (no .env, no keys), check it, then stop it.
#   bash scripts/smoke.sh   (KEEP_UP=1 leaves it running afterwards; SKIP_BUILD=1 reuses the last image)
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${EARLYRX_PORT:-8080}"
BASE="http://localhost:${PORT}"
fail() { echo "FAIL: $*" >&2; docker compose logs --tail 60 earlyrx >&2 || true; exit 1; }
cleanup() { if [ "${KEEP_UP:-0}" != "1" ]; then docker compose down >/dev/null 2>&1 || true; fi; }
trap cleanup EXIT

if [ -f .env ]; then echo "Note: a .env file exists and will be used. Move it away to test the keyless start."; fi

echo "1/5 Building and starting..."
if [ "${SKIP_BUILD:-0}" = "1" ]; then docker compose up -d; else docker compose up -d --build; fi

echo "2/5 Waiting for /api/health..."
for i in $(seq 1 60); do
  if curl -fsS "$BASE/api/health" >/dev/null 2>&1; then break; fi
  [ "$i" = 60 ] && fail "health check did not pass within 120 s"
  sleep 2
done
curl -fsS "$BASE/api/health"; echo

echo "3/5 Main screen..."
curl -fsS "$BASE/" | grep -qi "<title>[^<]*EarlyRx" || fail "/ did not return the EarlyRx page"
echo "OK: / serves the EarlyRx app"

echo "4/5 Reader and voice in use..."
STATUS="$(curl -fsS "$BASE/api/health")" || fail "/api/health failed"
echo "$STATUS" | grep -q '"speech"' || fail "/api/health does not say which voice speaks"
echo "OK: health reports the reader mode and the speech engine"

echo "5/5 One spoken-style order, read offline..."
CID="$(curl -fsS "$BASE/api/chemists" | grep -o '"chemist_id":"[^"]*"' | head -1 | cut -d'"' -f4)"
[ -n "$CID" ] || fail "no demo chemist found"
PARSED="$(curl -fsS -X POST "$BASE/api/voice/preview" -H 'Content-Type: application/json' \
  -d "{\"chemist_id\":\"$CID\",\"text\":\"Dolo 650 das patta, ORS bees packet, Azithral 500 paanch strip\"}")" \
  || fail "order read-back failed"
echo "$PARSED" | head -c 600; echo
echo "$PARSED" | grep -q '"lines"' || fail "order parse returned no lines"

echo "Logs (errors only):"
if docker compose logs earlyrx 2>&1 | grep -E '"level": "(ERROR|CRITICAL)"|Traceback'; then fail "errors in logs"; fi
echo "none"
echo "SMOKE TEST PASSED"
