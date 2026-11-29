#!/usr/bin/env bash
# The workflow-ref guard must support historical source layouts only when selected explicitly.
set -euo pipefail
repo="$(cd "$(dirname "$0")/../.." && pwd)"
fixture="$(mktemp -d)"
trap 'rm -rf "$fixture"' EXIT
for layout in infra config; do
  mkdir -p "$fixture/$layout"/{staging,prod}
  printf 'fixture\n' > "$fixture/$layout/models.yaml"
  for environment in staging prod; do
    for file in routes stt_providers voice_providers; do
      printf 'fixture\n' > "$fixture/$layout/$environment/$file.yaml"
    done
  done
done
guard() {
  env -i PATH=/usr/bin:/bin HOME="$fixture" ROOT="$fixture" "$@" bash "$repo/scripts/ci/check_config.sh"
}
expect_failure() {
  if "$@" > "$fixture/output" 2>&1; then
    echo "expected guard failure: $*" >&2
    exit 1
  fi
}
guard
rm -rf "$fixture/infra"
expect_failure guard
# Poisoned target scripts must never run: only the trusted guard reads the fixture.
mkdir -p "$fixture/scripts/ci"
printf 'exit 99\n' > "$fixture/scripts/ci/check_config.sh"
guard CONFIG_SOURCE_DIR=config
expect_failure guard CONFIG_SOURCE_DIR=../config
expect_failure guard CONFIG_SOURCE_DIR=
: > "$fixture/config/prod/routes.yaml"
expect_failure guard CONFIG_SOURCE_DIR=config
grep -q 'config/prod/routes.yaml' "$fixture/output"
printf 'fixture\n' > "$fixture/config/prod/routes.yaml"
mkdir -p "$fixture/infra/prod"
printf 'fixture\n' > "$fixture/infra/models.yaml"
# A damaged current tree must not silently fall back to complete historical files.
expect_failure guard
grep -q 'infra/prod/routes.yaml' "$fixture/output"
echo 'production rollback config guard: ok'
