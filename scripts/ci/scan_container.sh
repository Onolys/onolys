#!/usr/bin/env bash
set -Eeuo pipefail

image=$1
report=$2

scanner_failure() {
  echo "::error title=Image scanner failure::$*" >&2
  exit 2
}
trap 'scanner_failure "Setup or report processing failed at line $LINENO (exit $?)."' ERR

mkdir -p "$report"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

# Resolve the local candidate once. Saving its ID avoids tag changes and registry fallback.
image_id=$(docker image inspect --format '{{.Id}}' "$image")
[[ "$image_id" =~ ^sha256:[a-f0-9]{64}$ ]] || scanner_failure "Missing local image ID for $image."
echo "Scanning $image ($image_id)"
printf '%s\n' "$image_id" > "$report/image-id.txt"
docker image save --output "$scratch/image.tar" "$image_id"

# Keep the release and checksum aligned with the source lockfile check in repo-checks.yml.
scanner="$scratch/osv-scanner"
curl --fail --silent --show-error --location --proto '=https' --max-time 20 --output "$scanner" \
  https://github.com/google/osv-scanner/releases/download/v2.7.1/osv-scanner_linux_amd64
echo "fb7dab19a8bd9bbe5c3189f09d4b7ee1820c9553a23bac202648a56efd2f6ee8  $scanner" | sha256sum --check
chmod +x "$scanner"

# This scan needs both feeds. Download to a new cache and reject stale or missing snapshots.
export OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY="$scratch/db"
for ecosystem in Debian PyPI; do
  cache="$OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY/osv-scalibr/$ecosystem"
  mkdir -p "$cache"
  curl --fail --silent --show-error --location --proto '=https' --max-time 20 \
    --dump-header "$scratch/headers" --output "$cache/all.zip" \
    "https://storage.googleapis.com/osv-vulnerabilities/$ecosystem/all.zip"
  published=$(awk 'tolower($0) ~ /^last-modified:/ {sub(/^[^:]*: /, ""); sub(/\r$/, ""); value=$0} END {print value}' "$scratch/headers")
  [[ -n "$published" ]] || scanner_failure "OSV $ecosystem feed has no last-modified date."
  age=$(( $(date -u +%s) - $(date -ud "$published" +%s) ))
  (( age >= 0 && age <= 72 * 60 * 60 )) || scanner_failure "OSV $ecosystem feed is stale or future dated ($published)."
  printf '%s %s %s\n' "$ecosystem" "$published" "$(sha256sum < "$cache/all.zip")" >> "$report/databases.txt"
done

# An explicit empty config prevents unrelated source-scan exceptions affecting this image gate.
touch "$scratch/osv-scanner.toml"
scan_status=0
timeout 90s "$scanner" scan image --archive --offline --all-packages --all-vulns \
  --verbosity error --config "$scratch/osv-scanner.toml" --format json \
  --output-file "$report/osv.json" "$scratch/image.tar" 2>"$report/scanner-errors.txt" || scan_status=$?
if [[ -s "$report/scanner-errors.txt" ]]; then
  cat "$report/scanner-errors.txt" >&2
  scanner_failure "OSV-Scanner logged errors while analyzing $image_id (exit $scan_status)."
fi
case "$scan_status" in
  0|1) ;;
  *) scanner_failure "OSV-Scanner failed to analyze $image_id (exit $scan_status)." ;;
esac

policy_status=0
python3 scripts/ci/check_image_advisories.py "$report" || policy_status=$?
exit "$policy_status"
