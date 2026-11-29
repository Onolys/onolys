# Infra rules

Apply to CI, workflows, infra, and running tests. Read before changing `.github/workflows/`, `infra/`, or running any test suite. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: no CI check. The reviewer reads these rules against the diff. Task specs say "follow `docs/rules/infra-rules.md`".

## Rules

1. **Every parallel CI test job finishes in under 5 minutes.**
   - Do: keep each job in `.github/workflows/ci.yml` that runs on PRs and main (`engine`, `api-unit`, `api-emulator`, `api-coverage`, `api-rules`, `web`, `infra`, and any new category) under 5 minutes wall clock. When a category gets slower, split or shard it into parallel jobs.
   - Don't: raise `timeout-minutes` or let one job grow past 5 minutes. This does not apply to nightly jobs (`.github/workflows/nightly.yml`): they may run longer and are not timed. Fix them if they break.

2. **Run tests in CI, not locally.**
   - Do: push the branch, let CI run the test suites, then read the CI results. Fast static checks (typecheck, lint) are fine locally.
   - Don't: run full or emulator-backed test suites locally.
