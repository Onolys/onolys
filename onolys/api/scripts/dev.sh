#!/usr/bin/env bash
# Run the API locally in combined mode with local Firestore and Auth emulators.
# Local blobs, in-process queue and stub providers need no cloud credentials.
# Usage: onolys/api/scripts/dev.sh [--check]
#   (none)        serve on $PORT (default 8000) until Ctrl-C
#   --check       preflight only (tools and free port), then exit
# Sign in through the Auth emulator to obtain a bearer token.
# Env overrides: ADAPTERS (default stub), SESSION_BUCKET (default unset),
#   RELOAD=1 (restart uvicorn on api, engine and infra source changes).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PORT="${PORT:-8000}"
FIREBASE_CONFIG="${FIREBASE_CONFIG:-$ROOT/onolys/firebase/firebase.json}"
MODE=serve

for arg in "$@"; do
  case "$arg" in
    --check) MODE=check ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown flag: $arg (use --check)" >&2; exit 2 ;;
  esac
done

need=(uv curl java firebase)
failed=0
if [ ! -f "$FIREBASE_CONFIG" ]; then
  echo "preflight: Firebase config not found: $FIREBASE_CONFIG" >&2
  failed=1
fi
for tool in "${need[@]}"; do
  command -v "$tool" >/dev/null 2>&1 || { echo "preflight: '$tool' not found on PATH" >&2; failed=1; }
done
if command -v ss >/dev/null 2>&1 && [ -n "$(ss -ltnH "sport = :$PORT" 2>/dev/null)" ]; then
  echo "preflight: port $PORT is in use (set PORT=<free port>)" >&2
  failed=1
fi
[ "$failed" = 0 ] || exit 1
[ "$MODE" = check ] && { echo "preflight ok (port $PORT)"; exit 0; }

WORK="$(mktemp -d)"
EMULATOR_PID=""
cleanup() {
  [ -n "$EMULATOR_PID" ] && kill "$EMULATOR_PID" 2>/dev/null && wait "$EMULATOR_PID" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

export ENV=local SERVICE_MODE=combined ADAPTERS="${ADAPTERS:-stub}" GIT_SHA="${GIT_SHA:-dev}"
[ -z "${SESSION_BUCKET:-}" ] || export SESSION_BUCKET
export ROUTES_FILE="${ROUTES_FILE:-$ROOT/onolys/infra/staging/routes.yaml}"
export APP_BASE_URL="${APP_BASE_URL:-http://localhost:5173}"
export CORS_ORIGINS="${CORS_ORIGINS-$APP_BASE_URL}"
export VOICE_URL="${VOICE_URL:-ws://127.0.0.1:$PORT}"
export FAKE_BLOB_DIR="$WORK/blobs" FAKE_BLOB_BASE_URL="http://127.0.0.1:$PORT"
export GCP_PROJECT="${GCP_PROJECT:-demo-onolys}"
export AUTH_PROJECT="$GCP_PROJECT"
export FIRESTORE_EMULATOR_HOST="${FIRESTORE_EMULATOR_HOST:-127.0.0.1:8080}"
export FIREBASE_AUTH_EMULATOR_HOST="${FIREBASE_AUTH_EMULATOR_HOST:-127.0.0.1:9099}"
if ! curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null || ! curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null; then
  firebase emulators:start --config "$FIREBASE_CONFIG" --only firestore,auth --project "$GCP_PROJECT" >"$WORK/emulators.log" 2>&1 &
  EMULATOR_PID=$!
  for _ in $(seq 1 100); do
    curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null && curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null && break
    kill -0 "$EMULATOR_PID" 2>/dev/null || { cat "$WORK/emulators.log" >&2; exit 1; }
    sleep 0.3
  done
  if ! curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null || ! curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null; then
    cat "$WORK/emulators.log" >&2
    exit 1
  fi
fi

# Every flag is off unless its doc says otherwise, so switch all three on for everyone (idempotent).
for flag in app_access coding_miti ai_interview; do
  curl -sf -X PATCH -H "Content-Type: application/json" -H "Authorization: Bearer owner" \
    -d '{"fields":{"enabled":{"booleanValue":true}}}' \
    "http://$FIRESTORE_EMULATOR_HOST/v1/projects/$GCP_PROJECT/databases/(default)/documents/feature_flags/$flag" >/dev/null \
    || { echo "could not seed feature flag '$flag' in the Firestore emulator" >&2; exit 1; }
done

cd "$ROOT"
echo "onolys-api combined mode on http://127.0.0.1:$PORT/v1 (docs: /v1/docs)"
echo "Auth emulator: http://$FIREBASE_AUTH_EMULATOR_HOST"
serve=(uv run --package onolys-api uvicorn --factory onolys_api.app:create_app --host 127.0.0.1 --port "$PORT")
if [ "${RELOAD:-}" = 1 ]; then
  serve+=(--reload --reload-dir "$ROOT/onolys/api/src" --reload-dir "$ROOT/onolys/engine/src" --reload-dir "$ROOT/onolys/infra"
    --reload-include '*.yaml' --reload-include '*.md')
fi
"${serve[@]}"
