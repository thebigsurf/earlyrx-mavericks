#!/usr/bin/env bash
# Checks everything the deploy needs, before any cloud step. Run from anywhere:  bash infra/preflight.sh
# 1. backend tests (offline), including the demo rehearsal   2. frontend type check and build
# 3. if GEMINI_API_KEY is set in .env: which configured Gemini models the key can use (the key is never printed)
# 4. if gcloud is installed: signed-in account and billing on the project (read-only)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-$(command -v python3 || command -v python)}"
fail=0
step() { printf '\n== %s\n' "$1"; }

step "Backend tests (offline)"
(cd "$ROOT/backend" && DEMO_OFFLINE=1 "$PY" -m pytest -q -p no:logging) || fail=1

step "Frontend type check and build"
(cd "$ROOT/frontend" && npx tsc -b && npm run -s build >/dev/null && echo "frontend build OK") || fail=1

step "Gemini key"
KEY="$(grep -E '^GEMINI_API_KEY=' "$ROOT/.env" 2>/dev/null | head -n1 | cut -d= -f2- | tr -d '\r"'"'")"
if [ -z "$KEY" ]; then
  echo "No GEMINI_API_KEY in .env yet. Copy .env.example to .env and set it."
  fail=1
else
  (cd "$ROOT/backend" && GEMINI_API_KEY="$KEY" "$PY" -m app.keycheck) || fail=1
fi
unset KEY

step "Google Cloud"
if command -v gcloud >/dev/null 2>&1; then
  PROJECT="${GOOGLE_CLOUD_PROJECT:-}"
  [ -n "$PROJECT" ] || { echo "Set GOOGLE_CLOUD_PROJECT to your Google Cloud project id."; fail=1; }
  ACCOUNT="$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null)"
  [ -n "$ACCOUNT" ] && echo "Signed in." || { echo "Not signed in: run gcloud auth login"; fail=1; }
  BILLING="$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)' 2>/dev/null)"
  [ "$BILLING" = "True" ] && echo "Billing is on for $PROJECT." || { echo "Billing is not on for $PROJECT (or the project doesn't exist yet)."; fail=1; }
else
  echo "gcloud is not installed (needed only for the deploy itself)."
  fail=1
fi

echo
if [ "$fail" = 0 ]; then echo "Preflight passed. Next: bash infra/deploy.sh"; else echo "Preflight found something to fix (see above)."; fi
exit "$fail"
