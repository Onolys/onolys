#!/usr/bin/env bash
set -euo pipefail

infra_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
environment_args=()
case "${1:-}" in
  prod|staging) environment_args=("-var=environment=$1") ;;
  eval) infra_dir="$(cd -- "$infra_dir/../../eval/infra" && pwd)" ;;
  *) echo 'Usage: onolys/infra/tf.sh <prod|staging|eval> <terraform command> [arguments...]' >&2; exit 2 ;;
esac
env_dir="$infra_dir/$1"
shift
command="${1:-}"
[ -n "$command" ] || { echo 'A Terraform command is required.' >&2; exit 2; }
shift
export TF_DATA_DIR="$env_dir/.terraform"
terraform=(terraform "-chdir=$infra_dir")

case "$command" in
  fmt|version|help) exec "${terraform[@]}" "$command" "$@" ;;
  validate|test) "${terraform[@]}" init -input=false -backend=false -lockfile=readonly ;;
  init) exec "${terraform[@]}" init -input=false "$@" -reconfigure "-backend-config=$env_dir/backend.hcl" ;;
  *) "${terraform[@]}" init -input=false -reconfigure "-backend-config=$env_dir/backend.hcl" ;;
esac

case "$command" in
  plan|apply|destroy|refresh|console|test)
    variables=("-var-file=$env_dir/terraform.tfvars")
    exec "${terraform[@]}" "$command" "${variables[@]}" "$@" "${environment_args[@]}"
    ;;
  *) exec "${terraform[@]}" "$command" "$@" ;;
esac
