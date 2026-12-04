#!/usr/bin/env bash
# Run the app and the eval site on local code with real keys (see docs/local-run.md).
# Usage: scripts/local-dev.sh [all|app-only|eval-only] [--check] [--dry-run]
#   all (default)  app API + app web + eval backend + eval web
#   app-only       app API (Firebase emulators, reload) + app web
#   eval-only      eval backend + eval web; no Java, no emulators
#   --check        preflight only (tools, ports, ADC, quota project, keys, buckets), then exit
#   --dry-run      preflight, then print each process (label, dir, command, env set/unset) and key names with redacted values
# Keys: repo-root .env.local if it defines the LLM keys, else Secret Manager (project onolys-eval) into the process env
#   only. ALLOWED_EMAILS and UID_HMAC_KEY (eval only): .env.local if set, else Secret Manager. Values are never printed.
# Env overrides: API_PORT (8000), WEB_PORT (5173), EVAL_PORT (8001), EVAL_WEB_PORT (5174), SESSION_BUCKET,
#   DATASETS_BUCKET, BLOB_SIGNER_EMAIL, ENV_LOCAL_FILE, ADC_FILE.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-5173}"
EVAL_PORT="${EVAL_PORT:-8001}"
EVAL_WEB_PORT="${EVAL_WEB_PORT:-5174}"
EVAL_PROJECT=onolys-eval
QUOTA_PROJECT=onolys-staging
SESSION_BUCKET="${SESSION_BUCKET:-onolys-staging-sessions}"
# The staging API runtime service account (api-${env} in onolys/infra/modules/runtime-core/main.tf, project onolys-staging):
# GcsBlobStore signs upload URLs through IAM signBlob as this account, because user ADC cannot sign.
BLOB_SIGNER_EMAIL="${BLOB_SIGNER_EMAIL:-api-staging@onolys-staging.iam.gserviceaccount.com}"
DATASETS_BUCKET="${DATASETS_BUCKET:-onolys-eval-datasets}"
ENV_LOCAL_FILE="${ENV_LOCAL_FILE:-$ROOT/.env.local}"
ADC_FILE="${ADC_FILE:-${CLOUDSDK_CONFIG:-$HOME/.config/gcloud}/application_default_credentials.json}"
LLM_KEYS=(ANTHROPIC_API_KEY GEMINI_API_KEY OPENAI_API_KEY TYPESAFE_API_KEY)
EVAL_KEYS=(ALLOWED_EMAILS UID_HMAC_KEY)

MODE=all CHECK_ONLY=0 DRY_RUN=0 RUN_APP=1 RUN_EVAL=1
FAILED=0 ADC_OK=0 ADC_TOKEN="" SM_USED=0
declare -A ENV_LOCAL=() KEY_SOURCE=()

fail() { echo "preflight: $*" >&2; FAILED=1; }

# Secret Manager secret ids in $EVAL_PROJECT: `<base>-eval` from eval/infra/variables.tf (llm_secrets),
# uid-hmac-key-eval from onolys/infra/modules/runtime-secrets, eval-allowed-emails-eval from eval/infra/modules/environment/secrets.tf.
secret_id() {
  case "$1" in
    ALLOWED_EMAILS) echo eval-allowed-emails-eval ;;
    UID_HMAC_KEY) echo uid-hmac-key-eval ;;
    *) local id="${1,,}"; echo "${id//_/-}-eval" ;;
  esac
}

# Parse KEY=VALUE lines of .env.local into ENV_LOCAL; the file is data, never sourced.
load_env_local() {
  [ -f "$ENV_LOCAL_FILE" ] || return 0
  local line name value line_re='^(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*=(.*)$'
  local dq_re='^"(.*)"$' sq_re="^'(.*)'\$"
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    [[ "${line#"${line%%[![:space:]]*}"}" =~ $line_re ]] || continue
    name="${BASH_REMATCH[2]}" value="${BASH_REMATCH[3]}"
    if [[ "$value" =~ $dq_re || "$value" =~ $sq_re ]]; then value="${BASH_REMATCH[1]}"; fi
    ENV_LOCAL[$name]="$value"
  done <"$ENV_LOCAL_FILE"
}

# Fetch one secret into the process env (never to disk); records why on failure.
fetch_secret() {
  local name="$1" id value
  id="$(secret_id "$name")"
  SM_USED=1
  if ! value="$(gcloud secrets versions access latest --secret="$id" --project="$EVAL_PROJECT" 2>/dev/null)"; then
    fail "no access to Secret Manager secret $id in $EVAL_PROJECT (for $name)"
    return 0
  fi
  if [ -z "$value" ]; then
    fail "no key source for $name: not in $ENV_LOCAL_FILE and secret $id is empty"
    return 0
  fi
  export "$name=$value"
  KEY_SOURCE[$name]=secret-manager
}

# Take NAME from .env.local when set there, else from Secret Manager (only when ADC works).
resolve_one() {
  local name="$1"
  if [ -n "${ENV_LOCAL[$name]:-}" ]; then
    export "$name=${ENV_LOCAL[$name]}"
    KEY_SOURCE[$name]=.env.local
  elif [ "$ADC_OK" = 1 ]; then
    fetch_secret "$name"
  fi
}

# LLM keys come from one source: .env.local when it defines any of them (a partial set is an error, not merged), else Secret Manager.
resolve_llm_keys() {
  local name missing=() defined=0
  for name in "${LLM_KEYS[@]}"; do [ -z "${ENV_LOCAL[$name]:-}" ] || defined=1; done
  for name in "${LLM_KEYS[@]}"; do
    if [ "$defined" = 0 ]; then
      resolve_one "$name"
    elif [ -z "${ENV_LOCAL[$name]:-}" ]; then
      missing+=("$name")
    else
      resolve_one "$name"
    fi
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    fail "no key source for ${missing[*]}: missing from $ENV_LOCAL_FILE (a partial set is not merged with Secret Manager)"
  fi
}

resolve_keys() {
  local name
  load_env_local
  resolve_llm_keys
  if [ "$RUN_EVAL" = 1 ]; then
    for name in "${EVAL_KEYS[@]}"; do resolve_one "$name"; done
  fi
}

port_busy() { command -v ss >/dev/null 2>&1 && [ -n "$(ss -ltnH "sport = :$1" 2>/dev/null)" ]; }

# $1 is the name of the override variable, so the error can name it.
check_port() {
  if port_busy "${!1}"; then fail "port ${!1} is in use (set $1=<free port>)"; fi
}

check_tools() {
  local tool
  for tool in uv node npm gcloud curl; do
    command -v "$tool" >/dev/null 2>&1 || fail "'$tool' not found on PATH"
  done
}

# java, firebase, the Firebase config and the API port: reuse the app's own preflight (its messages go to stderr).
check_app() {
  check_port API_PORT
  check_port WEB_PORT
  if ! port_busy "$API_PORT"; then
    PORT="$API_PORT" "$ROOT/onolys/api/scripts/dev.sh" --check >/dev/null || FAILED=1
  fi
}

check_adc() {
  local quota
  command -v gcloud >/dev/null 2>&1 || return 0
  if ! ADC_TOKEN="$(gcloud auth application-default print-access-token 2>/dev/null)" || [ -z "$ADC_TOKEN" ]; then
    fail "no valid ADC (run: gcloud auth application-default login)"
    return 0
  fi
  ADC_OK=1
  quota="$(sed -n 's/.*"quota_project_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$ADC_FILE" 2>/dev/null | head -n1)"
  if [ "$quota" != "$QUOTA_PROJECT" ]; then
    fail "ADC quota project is '${quota:-unset}', need $QUOTA_PROJECT (run: gcloud auth application-default set-quota-project $QUOTA_PROJECT)"
  fi
}

# adc_curl [CURL_ARG...] URL: request with the ADC token; the token goes to curl on stdin, never argv.
adc_curl() {
  printf 'header = "Authorization: Bearer %s"\nheader = "x-goog-user-project: %s"\n' "$ADC_TOKEN" "$QUOTA_PROJECT" |
    curl -sf --max-time 20 -K - "$@"
}

# bucket_allows BUCKET PERMISSION: Cloud Storage testIamPermissions with the ADC token (writes nothing).
bucket_allows() {
  local response
  response="$(adc_curl "https://storage.googleapis.com/storage/v1/b/$1/iam/testPermissions?permissions=$2")" || return 1
  [[ "$response" == *"\"$2\""* ]]
}

# signer_allows PERMISSION: IAM testIamPermissions on $BLOB_SIGNER_EMAIL with the ADC token (signs nothing).
signer_allows() {
  local response
  response="$(adc_curl -X POST -H 'Content-Type: application/json' -d "{\"permissions\": [\"$1\"]}" \
    "https://iam.googleapis.com/v1/projects/-/serviceAccounts/$BLOB_SIGNER_EMAIL:testIamPermissions")" || return 1
  [[ "$response" == *"\"$1\""* ]]
}

check_signer() {
  if [ "$RUN_APP" = 1 ] && ! signer_allows iam.serviceAccounts.signBlob; then
    fail "cannot sign as service account $BLOB_SIGNER_EMAIL (the app API signs audio upload URLs as it; grant roles/iam.serviceAccountTokenCreator on that service account to your user, or set BLOB_SIGNER_EMAIL to one you can sign as)"
  fi
}

check_buckets() {
  if [ "$RUN_APP" = 1 ] && ! bucket_allows "$SESSION_BUCKET" storage.objects.create; then
    fail "no write access to session bucket gs://$SESSION_BUCKET (real STT needs it; set SESSION_BUCKET to a bucket you can write)"
  fi
  if [ "$RUN_EVAL" = 1 ] && [ "$SM_USED" = 1 ] && ! bucket_allows "$DATASETS_BUCKET" storage.objects.get; then
    fail "no read access to datasets bucket gs://$DATASETS_BUCKET (set DATASETS_BUCKET to a bucket you can read)"
  fi
}

preflight() {
  check_tools
  if [ "$RUN_APP" = 1 ]; then check_app; fi
  if [ "$RUN_EVAL" = 1 ]; then check_port EVAL_PORT; check_port EVAL_WEB_PORT; fi
  check_adc
  resolve_keys
  if [ "$ADC_OK" = 1 ]; then check_buckets; check_signer; fi
  [ "$FAILED" = 0 ]
}

# Label, working dir, env and command of each piece, built by define_piece and used by both --dry-run and start.
# Vite (checked in vite 8.3.8 loadEnv): process.env VITE_* wins over every .env file, so exported VITE_* values beat
# eval/web/.env.local. uv (uv.lock): onolys-engine and onolys-eval resolve as `editable` workspace members, so the
# backend imports repo sources: restart picks up prompt and metric edits; the app API reloads on its own.
SECRET_KEYS=("${LLM_KEYS[@]}" "${EVAL_KEYS[@]}")
EMULATOR_VARS=(FIRESTORE_EMULATOR_HOST FIREBASE_AUTH_EMULATOR_HOST)
VITE_FIREBASE_VARS=(VITE_FIREBASE_API_KEY VITE_FIREBASE_AUTH_DOMAIN VITE_FIREBASE_PROJECT_ID VITE_FIREBASE_APP_ID)
BLOB_DIR=""
P_DIR="" P_UNSET=() P_SET=() P_KEYS=() P_CMD=() P_NOTE=""

define_piece() {
  local name
  P_UNSET=() P_SET=() P_KEYS=() P_NOTE=""
  case "$1" in
    app-api)
      P_DIR="$ROOT" P_KEYS=("${LLM_KEYS[@]}") P_UNSET=("${EVAL_KEYS[@]}")
      P_SET=(ADAPTERS=real RELOAD=1 "SESSION_BUCKET=$SESSION_BUCKET" "BLOB_SIGNER_EMAIL=$BLOB_SIGNER_EMAIL" "PORT=$API_PORT" "APP_BASE_URL=http://localhost:$WEB_PORT")
      P_CMD=(onolys/api/scripts/dev.sh)
      P_NOTE="Firebase emulators start inside dev.sh; uvicorn reloads on api, engine and infra changes" ;;
    app-web)
      P_DIR="$ROOT/onolys/web" P_UNSET=("${SECRET_KEYS[@]}" "${VITE_FIREBASE_VARS[@]}")
      P_SET=("VITE_API_BASE_URL=http://127.0.0.1:$API_PORT/v1")
      P_CMD=(npm run dev:local -- --port "$WEB_PORT" --strictPort) ;;
    eval-backend)
      P_DIR="$ROOT" P_KEYS=("${SECRET_KEYS[@]}") P_UNSET=("${EMULATOR_VARS[@]}" SESSION_BUCKET GIT_SHA)
      P_SET=(ENV=local "GCP_PROJECT=$EVAL_PROJECT" "AUTH_PROJECT=$EVAL_PROJECT" REGION=us-central1
        "DATASETS_BUCKET=$DATASETS_BUCKET" MAX_PER_PROVIDER=2 DEFAULT_PRESET=default
        "ROUTES_FILE=$ROOT/onolys/infra/staging/routes.yaml" "PROD_ROUTES_FILE=$ROOT/onolys/infra/prod/routes.yaml"
        "PRICES_FILE=$ROOT/onolys/infra/prices.yaml"
        TASKS_QUEUE=local-unused TASKS_SA=local-unused@localhost.invalid
        "WORKER_URL=http://127.0.0.1:$EVAL_PORT" "TASKS_OIDC_AUDIENCE=http://127.0.0.1:$EVAL_PORT"
        "FAKE_BLOB_DIR=${BLOB_DIR:-<temp dir created at start>}" "FAKE_BLOB_BASE_URL=http://127.0.0.1:$EVAL_PORT"
        LITELLM_LOCAL_MODEL_COST_MAP=True "CORS_ORIGINS=http://localhost:$EVAL_WEB_PORT")
      P_CMD=(uv run --package onolys-eval-backend uvicorn --factory onolys_eval_backend.app:create_app
        --host 127.0.0.1 --port "$EVAL_PORT")
      P_NOTE="no reload: restart after code changes" ;;
    eval-web)
      P_DIR="$ROOT/eval/web" P_UNSET=("${SECRET_KEYS[@]}")
      P_SET=("VITE_EVAL_API_URL=http://127.0.0.1:$EVAL_PORT" "VITE_EVAL_LOG_PROJECT=$EVAL_PROJECT"
        VITE_EVAL_WORKER_SERVICE=onolys-worker-eval)
      for name in "${VITE_FIREBASE_VARS[@]}"; do P_SET+=("$name=${!name:-<fetched at start>}"); done
      P_CMD=(npm run dev -- --port "$EVAL_WEB_PORT" --strictPort) ;;
  esac
}

pieces() {
  if [ "$RUN_APP" = 1 ]; then echo app-api app-web; fi
  if [ "$RUN_EVAL" = 1 ]; then echo eval-backend eval-web; fi
}

# redact NAME: shows whether NAME is set, never its value.
redact() { if [ -n "${!1:-}" ]; then echo "$1=<redacted>"; else echo "$1=<unset>"; fi; }

# Names and redacted values only: keys never print.
describe_piece() {
  local name
  define_piece "$1"
  echo "[$1]"
  echo "  dir: $P_DIR"
  echo "  cmd: ${P_CMD[*]}"
  if [ "${#P_UNSET[@]}" -gt 0 ]; then echo "  unset: ${P_UNSET[*]}"; fi
  for name in "${P_SET[@]}"; do echo "  set: $name"; done
  for name in "${P_KEYS[@]}"; do echo "  inherit: $(redact "$name")"; done
  if [ -n "$P_NOTE" ]; then echo "  note: $P_NOTE"; fi
}

print_dry_run() {
  local name
  echo "mode: $MODE"
  echo "ports: API_PORT=$API_PORT WEB_PORT=$WEB_PORT EVAL_PORT=$EVAL_PORT EVAL_WEB_PORT=$EVAL_WEB_PORT"
  for name in "${LLM_KEYS[@]}"; do echo "$(redact "$name") (${KEY_SOURCE[$name]:-none})"; done
  if [ "$RUN_EVAL" = 1 ]; then
    for name in "${EVAL_KEYS[@]}"; do echo "$(redact "$name") (${KEY_SOURCE[$name]:-none})"; done
  fi
  for name in $(pieces); do describe_piece "$name"; done
}

# json_field NAME: first string value of "NAME" in a pretty-printed JSON document on stdin.
json_field() { sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p" | head -n1; }

# Eval web Firebase settings from the Management API (public values) with the ADC token. Kept in shell variables and
# passed only to eval web (the app web must keep its own .env.stack values); never written to disk.
fetch_firebase_config() {
  local base="https://firebase.googleapis.com/v1beta1/projects/$EVAL_PROJECT/webApps" app_id config pair value
  if ! app_id="$(adc_curl "$base" | json_field appId)" || [ -z "$app_id" ] || ! config="$(adc_curl "$base/$app_id/config")"; then
    echo "local-dev: cannot read the Firebase web app config of $EVAL_PROJECT (Firebase Management API, ADC quota project $QUOTA_PROJECT)" >&2
    return 1
  fi
  for pair in apiKey:VITE_FIREBASE_API_KEY authDomain:VITE_FIREBASE_AUTH_DOMAIN projectId:VITE_FIREBASE_PROJECT_ID appId:VITE_FIREBASE_APP_ID; do
    value="$(json_field "${pair%%:*}" <<<"$config")"
    if [ -z "$value" ]; then echo "local-dev: Firebase web config of $EVAL_PROJECT has no ${pair%%:*}" >&2; return 1; fi
    printf -v "${pair#*:}" %s "$value"
  done
  echo "local-dev: fetched the Firebase web config of $EVAL_PROJECT (app $app_id)"
}

# prefix_logs LABEL: stdin to stdout with "[LABEL] " in front of each line. Ignores INT so the last lines survive Ctrl-C.
prefix_logs() {
  local line
  trap '' INT
  while IFS= read -r line || [ -n "$line" ]; do printf '[%s] %s\n' "$1" "$line"; done
}

PIDS=() PIECE_LABELS=()

# unset_args NAME...: sets UNSET_ARGS to the `env` arguments that remove each NAME.
unset_args() {
  local name
  UNSET_ARGS=()
  for name in "$@"; do UNSET_ARGS+=(-u "$name"); done
}

# start_piece LABEL: its own session and process group (pgid == pid) so one group kill reaches vite, uvicorn, firebase and java.
start_piece() {
  define_piece "$1"
  unset_args "${P_UNSET[@]}"
  (cd "$P_DIR" && exec setsid env "${UNSET_ARGS[@]}" "${P_SET[@]}" "${P_CMD[@]}") </dev/null > >(prefix_logs "$1") 2>&1 &
  PIDS+=("$!") PIECE_LABELS+=("$1")
}

group_alive() { kill -0 -- "-$1" 2>/dev/null; }

# TERM every group, wait up to 10 s, then KILL survivors.
stop_all() {
  local pid alive
  trap - INT TERM EXIT
  for pid in "${PIDS[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || true; done
  for _ in $(seq 1 50); do
    alive=0
    for pid in "${PIDS[@]}"; do if group_alive "$pid"; then alive=1; fi; done
    if [ "$alive" = 0 ]; then break; fi
    sleep 0.2
  done
  for pid in "${PIDS[@]}"; do kill -KILL -- "-$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
  if [ -n "$BLOB_DIR" ]; then rm -rf "$BLOB_DIR"; fi
}

# Install web dependencies once when node_modules is missing (a fresh worktree). Install scripts of dependencies run
# with the same secrets removed as the web pieces.
ensure_web_deps() {
  local dir
  unset_args "${SECRET_KEYS[@]}"
  for dir in "$@"; do
    if [ ! -d "$dir/node_modules" ]; then (cd "$dir" && env "${UNSET_ARGS[@]}" npm ci); fi
  done
}

start_all() {
  local i status=0
  BLOB_DIR="$(mktemp -d)"
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap stop_all EXIT
  if [ "$RUN_APP" = 1 ]; then ensure_web_deps "$ROOT/onolys/web"; fi
  if [ "$RUN_EVAL" = 1 ]; then ensure_web_deps "$ROOT/eval/web"; fetch_firebase_config; fi
  if [ "$RUN_EVAL" = 1 ]; then echo "local-dev: the eval backend does not reload: restart after code changes (the app API reloads)"; fi
  for i in $(pieces); do start_piece "$i"; done
  echo "local-dev: running ${PIECE_LABELS[*]} (Ctrl-C stops all)"
  wait -n "${PIDS[@]}" || true
  for i in "${!PIDS[@]}"; do
    if ! kill -0 "${PIDS[$i]}" 2>/dev/null; then echo "local-dev: ${PIECE_LABELS[$i]} exited; stopping the rest" >&2; status=1; fi
  done
  return "$status"
}

parse_args() {
  local arg
  for arg in "$@"; do
    case "$arg" in
      all|app-only|eval-only) MODE="$arg" ;;
      --check) CHECK_ONLY=1 ;;
      --dry-run) DRY_RUN=1 ;;
      -h|--help) sed -n '2,12p' "${BASH_SOURCE[0]}"; exit 0 ;;
      *) echo "unknown argument: $arg (use all|app-only|eval-only, --check, --dry-run)" >&2; exit 2 ;;
    esac
  done
  [ "$MODE" != app-only ] || RUN_EVAL=0
  [ "$MODE" != eval-only ] || RUN_APP=0
}

main() {
  parse_args "$@"
  preflight || exit 1
  if [ "$CHECK_ONLY" = 1 ]; then echo "preflight ok ($MODE)"; exit 0; fi
  if [ "$DRY_RUN" = 1 ]; then print_dry_run; exit 0; fi
  start_all
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
