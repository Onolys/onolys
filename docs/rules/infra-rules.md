# Infra rules

**Audience:** contributors and coding agents.

Apply to CI, workflows, infra, and running tests. Read before changing `.github/workflows/`, `onolys/infra/`, `eval/infra/`, or running any test suite. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: no CI check. The reviewer reads these rules against the diff. Task specs say "follow `docs/rules/infra-rules.md`".

## Rules

1. **Every parallel CI test job finishes in under 5 minutes.**
   - Do: keep each test or guard job that runs on PRs and main under 5 minutes wall clock: the `prod-*` jobs in `.github/workflows/prod-ci.yml` (including `prod-guards`), the `eval-*` jobs in `.github/workflows/eval-ci.yml` (including `eval-guards`), and the `repo-import-guard`, `repo-duplicates`, `repo-docs-links`, `repo-path-filters` and `repo-actionlint` jobs in `.github/workflows/repo-checks.yml`, plus any new category. When a category gets slower, split or shard it into parallel jobs.
   - Don't: raise `timeout-minutes` or let one job grow past 5 minutes. This does not apply to nightly jobs (`.github/workflows/prod-nightly.yml`) or to the deploy workflows (`prod-deploy-staging.yml`, `prod-deploy-prod.yml`, `eval-deploy.yml`): they may run longer and are not timed. Fix them if they break.

2. **Run tests in CI, not locally.**
   - Do: push the branch, let CI run the test suites, then read the CI results. Fast static checks (typecheck, lint) are fine locally.
   - Don't: run full or emulator-backed test suites locally.

3. **Every test lives in a `tests/` folder.**
   - This includes [CI script tests](../../scripts/ci/tests/), [infra script tests](../../onolys/infra/scripts/tests/) and [Firebase rule tests](../../onolys/firebase/tests/).
