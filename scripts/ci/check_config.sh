#!/usr/bin/env bash
# Guard: the config files a deployable image bakes in from onolys/infra/ must exist and be non-empty.
#   check_config.sh [--profile prod|eval]            # check the source tree (ROOT, default: repo root)
#   check_config.sh [--profile prod|eval] --image <ref>   # also check inside a built image (/app/config/...)
# prod (default): models, the shared route base, STT and voice providers, and routes for staging and prod. eval: the
# files the eval image bakes in (eval owns no config copies). Image mode runs `docker run --rm --entrypoint test <ref> -s /app/<path>`.
set -uo pipefail
ROOT="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
profile=prod
image=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) profile="${2:?--profile needs prod or eval}"; shift 2 ;;
    --image) image="${2:?--image needs an image reference}"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
# Source path (under ROOT) : path under /app/config in the image.
# models.yaml sits next to the env dirs (<ROUTES_FILE dir>/../models.yaml); LLM_PROVIDER/LLM_MODEL need it.
case "$profile" in
  prod)
    files=(
      onolys/infra/models.yaml:models.yaml
      onolys/infra/routes-base.yaml:routes-base.yaml
      onolys/infra/stt_providers.yaml:stt_providers.yaml
      onolys/infra/voice_providers.yaml:voice_providers.yaml
    )
    for env in staging prod; do files+=("onolys/infra/$env/routes.yaml:$env/routes.yaml"); done
    # Check this file only for images that declare it so older release digests remain valid rollbacks.
    if grep -Fq 'onolys/infra/clinician_detection.yaml' "$ROOT/onolys/api/Dockerfile"; then
      files+=(onolys/infra/clinician_detection.yaml:clinician_detection.yaml)
    fi ;;
  eval)
    # PRICES_FILE points at prices.yaml.
    files=(
      onolys/infra/models.yaml:models.yaml
      onolys/infra/routes-base.yaml:routes-base.yaml
      onolys/infra/staging/routes.yaml:staging/routes.yaml
      onolys/infra/prod/routes.yaml:prod/routes.yaml
      onolys/infra/stt_providers.yaml:stt_providers.yaml
      onolys/infra/prices.yaml:prices.yaml
    ) ;;
  *) echo "unknown profile: $profile (want prod or eval)" >&2; exit 2 ;;
esac
rc=0
for pair in "${files[@]}"; do
  rel="${pair%%:*}"; image_rel="config/${pair#*:}"
  if [[ ! -s "$ROOT/$rel" ]]; then echo "MISSING or empty in repo: $rel" >&2; rc=1; fi
  if [[ -n "$image" ]] && ! docker run --rm --entrypoint test "$image" -s "/app/$image_rel"; then
    echo "MISSING or empty in image $image: /app/$image_rel" >&2; rc=1
  fi
done
[[ $rc -eq 0 ]] && echo "config guard: ok"
exit $rc
