#!/usr/bin/env bash
set -euo pipefail

infra_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
case "${1:-}" in
  prod|staging) environment="$1" ;;
  *) echo 'Usage: infra/tf.sh <prod|staging> <terraform command> [arguments...]' >&2; exit 2 ;;
esac
shift
command="${1:-}"
[ -n "$command" ] || { echo 'A Terraform command is required.' >&2; exit 2; }
shift
env_dir="$infra_dir/$environment"
export TF_DATA_DIR="$env_dir/.terraform"
terraform=(terraform "-chdir=$infra_dir")

case "$command" in
  fmt|version|help) exec "${terraform[@]}" "$command" "$@" ;;
  validate|test) "${terraform[@]}" init -input=false -backend=false -lockfile=readonly ;;
  init) exec "${terraform[@]}" init -input=false "$@" -reconfigure "-backend-config=$env_dir/backend.hcl" ;;
  *) "${terraform[@]}" init -input=false -reconfigure "-backend-config=$env_dir/backend.hcl" ;;
esac

case "$command" in
  apply)
    # A saved plan is the final existing file; variable options mean an ordinary apply.
    saved_plan=true
    for arg in "$@"; do
      case "$arg" in -var|-var=*|-var-file|-var-file=*) saved_plan=false ;; esac
    done
    if [ "$#" -gt 0 ] && [ "$saved_plan" = true ] && { [ -f "${!#}" ] || [ -f "$infra_dir/${!#}" ]; }; then
      exec "${terraform[@]}" apply "$@"
    fi
    ;;
esac
case "$command" in
  plan|apply|destroy|refresh|console|test)
    variables=("-var-file=$env_dir/terraform.tfvars")
    if [ -f "$env_dir/live.tfvars" ]; then variables+=("-var-file=$env_dir/live.tfvars"); fi
    exec "${terraform[@]}" "$command" "${variables[@]}" "$@" "-var=environment=$environment"
    ;;
  *) exec "${terraform[@]}" "$command" "$@" ;;
esac
