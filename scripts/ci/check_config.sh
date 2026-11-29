#!/usr/bin/env bash
# Guard: infra/models.yaml and infra/{staging,prod}/{routes,stt_providers,voice_providers}.yaml must be non-empty.
#   check_config.sh                  # check the source tree (ROOT, default: repo root)
#   check_config.sh --image <ref>    # also check inside a built image (/app/config/...)
# CONFIG_SOURCE_DIR=config is reserved for trusted production rollback resolution.
# Image mode runs `docker run --rm --entrypoint test <ref> -s /app/config/<env>/<file>`.
set -uo pipefail
ROOT="${ROOT:-$(cd "$(dirname "$0")/../.." && pwd)}"
# Default stays strict: staging, CI and preview must use the current source layout.
source_dir="${CONFIG_SOURCE_DIR-infra}"
case "$source_dir" in
  infra|config) ;;
  *) echo "CONFIG_SOURCE_DIR must be infra or config" >&2; exit 1 ;;
esac
image=""
if [[ "${1:-}" == "--image" ]]; then image="${2:?--image needs an image reference}"; fi
rc=0
# models.yaml sits next to the env dirs (<ROUTES_FILE dir>/../models.yaml); LLM_PROVIDER/LLM_MODEL need it.
rel="$source_dir/models.yaml"
image_rel="config/models.yaml"
if [[ ! -s "$ROOT/$rel" ]]; then echo "MISSING or empty in repo: $rel" >&2; rc=1; fi
if [[ -n "$image" ]] && ! docker run --rm --entrypoint test "$image" -s "/app/$image_rel"; then
  echo "MISSING or empty in image $image: /app/$image_rel" >&2; rc=1
fi
for env in staging prod; do
  for f in routes stt_providers voice_providers; do
    rel="$source_dir/$env/$f.yaml"
    image_rel="config/$env/$f.yaml"
    if [[ ! -s "$ROOT/$rel" ]]; then echo "MISSING or empty in repo: $rel" >&2; rc=1; fi
    if [[ -n "$image" ]] && ! docker run --rm --entrypoint test "$image" -s "/app/$image_rel"; then
      echo "MISSING or empty in image $image: /app/$image_rel" >&2; rc=1
    fi
  done
done
[[ $rc -eq 0 ]] && echo "config guard: ok"
exit $rc
