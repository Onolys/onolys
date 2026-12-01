#!/usr/bin/env bash
# Guard: the four onolys/infra files eval bakes into its image must exist and be non-empty.
#   check_config.sh                  # check the source tree (ROOT, default: repo root)
#   check_config.sh --image <ref>    # also check inside a built image (/app/config/...)
# Image mode runs `docker run --rm --entrypoint test <ref> -s /app/config/<file>`.
set -uo pipefail
ROOT="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}"
image=""
if [[ "${1:-}" == "--image" ]]; then image="${2:?--image needs an image reference}"; fi
rc=0
# Eval owns no config copies. Source path (under ROOT) : path under /app/config in the image.
# models.yaml sits next to the env dir (<ROUTES_FILE dir>/../models.yaml); PRICES_FILE points at prices.yaml.
files=(
  onolys/infra/models.yaml:models.yaml
  onolys/infra/staging/routes.yaml:staging/routes.yaml
  onolys/infra/staging/stt_providers.yaml:staging/stt_providers.yaml
  onolys/infra/prices.yaml:prices.yaml
)
for pair in "${files[@]}"; do
  rel="${pair%%:*}"; image_rel="config/${pair#*:}"
  if [[ ! -s "$ROOT/$rel" ]]; then echo "MISSING or empty in repo: $rel" >&2; rc=1; fi
  if [[ -n "$image" ]] && ! docker run --rm --entrypoint test "$image" -s "/app/$image_rel"; then
    echo "MISSING or empty in image $image: /app/$image_rel" >&2; rc=1
  fi
done
[[ $rc -eq 0 ]] && echo "config guard: ok"
exit $rc
