# Eval runtime and repository cleanup

[D09](../docs-repo-merge-20261130-2045/06-audit/02-dead-compatibility/TASKS.md#d09--eval-repository-runtime-settings-and-indexes) closes F-074, F-075, F-144 and F-145 when its PR merges with passing CI.

- Keep the two eval history composites and the eval creation-time override. The deployment still checks configured index readiness before traffic can use the new release.
- The eval runtime reads the provider capacity supplied by Terraform. Eval code owns the fixed worker and router policy. The deployment preflight checks capacity and the existing worker URL. It no longer expects the unused backend URL in the service environment.
- New runs and reruns read the same configured revision that supplies structured logging. Source launches still resolve the checkout commit when the environment supplies no revision.
- The catalog returns a single default selection for both input types. The upload options path still checks UID ownership for an explicit upload ID.
- Repository fixtures read the emulator directly for unscoped assertions and use the production lease-fenced admission path to seed cells.

The [tests-first eval run](https://github.com/Onolys/onolys/actions/runs/46602017224) exercises the required capacity and shared defaults. Existing scheduler and privacy tests cover the retained behavior. The new revision cases cover persisted runs, reruns and structured logs.

The first candidate emulator run caught two revision stubs and one concrete Router test still using the old call signatures. The follow-up updates those fixtures and exercises the fixed retry policy through the real Router.
