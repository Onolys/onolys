---
status: done
summary: Local 09 implementation and both independent review scopes pass; live-state, first-deploy ordering, hosted execution and migration follow-ups remain pending.
date: 2026-11-29
---
# Final local 09 checkpoint

Existing worktree `/root/projects/onolys/onolys/.worktrees/refactor/revamp`, branch `refactor/revamp`. Application evidence tip is `788164f5087a1ee5385c0c19d29163d116c129b5`; final reviewed implementation is `5078fa7332223ba5ee58ad9cc84ee86626836420`. Tasks 1–9 and 13 are done for implementation/local verification. Tasks 10–12 remain pending; no live state or resources have been observed for this checkpoint.

## Local evidence

- [Task 9 receipt](code-2026-11-29-task9.md): native Terraform 1.9.8, cached google/google-beta 6.50.0, backend-disabled init/validate, **13 passing native runs: 11 assertion plans and 2 provider-mocked child-module fixture setup applies**. The child module has no provisioner; root runs are plans. **57 passing Python cases in three retained files**. Exact cached-provider infra command wall time **17.41 s**, not hosted job time.
- Same receipt: actionlint/config checks pass; CI rules tests **27 Python / 6 JavaScript**; actual YAML/path matching **22 cases + 2 force-all cases** pass. CI has no ordinary Terraform apply step; its native tests include only the stated mocked fixture applies.
- [Application receipt](code-2026-11-29-0348-final-app.md), commit `788164f5`: engine **841 passed / 2 live deselected**, API **814 unit + 1214 emulator**, combined API coverage **96.9231%**, Firestore rules **16**, web **891**, native PR smoke **11** pass. Docker source/image guards and validator smoke pass. **7/7 YAML files** and **23/23 public contracts/declarations** retain byte parity. [Engine correction](code-2026-11-29-0344-engine-validation.md), `7cb72873`, updates four stale validation tests while retaining the canonical schema assertion; no engine implementation change.
- [08 full browser receipt](../08-web-real-stack/code-2026-11-29-task11-final-local-acceptance.md): **104 Chromium cases** passed before the config move. The full 104 were not repeated after that move; the 11-case native PR smoke was repeated. Firefox/WebKit remain pending.
- [Rollback receipt](code-2026-11-29-production-rollback.md), `5078fa73`: archived `78fc3371`, middle `00604d52` and current layout are exercised with exact guard/rules commands. Trusted source selection preserves strict current defaults and historical production rollback; historical Firestore uses `--only 'firestore:(default)'`. This is offline/local proof, not a production deployment.
- Final wrapper `35b5a6dd` supersedes Task 5's intermediate saved-plan receipt: environment/backend pairing remains pinned and **saved-plan apply is unsupported**. Follow [infra README](../../../../infra/README.md) and Task 11's plain interactive applies after gates.

## Reviews

The parent orchestrator supplied the independent persona outcomes and explicitly approved finalization. [09 review](review-2026-11-29-0350.md) and [whole-branch review](../review-2026-11-29-0350.md) both finish **PASS** at `5078fa73`. Initial Correctness NEEDS_CHANGES identified one P1 across the two historical config paths; the rollback fix passes independent re-review. Security and Architect pass both scopes. No new review delegation or application test run occurred in this documentation worker.

## Ordered operational gates

1. **Before merge**, perform read-only prod state and retired-domain dry-run checks in Task 10; inspect the relevant staging state/address history. Source fixtures cannot prove live absence. Record any required removal/PATCH separately, without performing it as a read-only check.
2. **Before merge**, establish a hold on the first automatic `deploy-staging`: main push CI success triggers it. Keep that hold until the staging `(default)` database and IAM changes are applied and verified. This checkpoint records the prerequisite; it does not enable a hold or change workflows/live settings.
3. **After merge**, obtain live SHA/LLM inputs, review actual staging then prod plans through the existing per-env wrapper. Account for address moves; staging database/index/session-status TTL replacement; **four retargeted staging database IAM conditions**; Cloud Run env removal; email TTL destruction; new staging/updated prod identity provisioner. Unexpected `google_*` changes stop execution for review. No live plan or no-op claim exists here.
4. Use plain interactive staging apply, review its proposed operations, and verify `(default)`/IAM readiness. Release/run staging deployment for the **exact accepted main candidate** and verify Firestore/image/application behavior. Continue the reviewed production plan/interactive apply sequence afterward. Re-plan both environments to prove the resulting states.
5. The named staging database uses **ABANDON**. Explicit deletion and an absence check are required once safely cut over; replacement alone does not delete it. Remove moved/removed/domain handover declarations only after their state/domain gates, then prove both follow-up plans empty. Complete Task 12 variables/readers/acceptance follow-ups.

No live state read/write, ADC, cloud call, domain PATCH, ordinary apply, deployment, PR, tag, merge, Kane CLI, new branch/worktree or main write occurs in this checkpoint. Hosted PR/main/nightly CI, full job/critical-path budgets/cache behavior, Firefox/WebKit and owner visual glance remain pending. `engine-v1` and eval Phase 4 follow after merge under their own authorization. Existing web-layout/eval branches and worktrees remain preserved.

## Documentation checkpoint verification

Scoped actionlint for CI/prod/staging/preview workflows, strict source guard, portable production rollback regression, recursive Terraform formatter and `git diff --check` pass. Generated tracking/review frontmatter, all 13 status rows, relative links and ignored handoff status pass explicit checks. The native-test diff removes exactly one final blank line: byte comparison proves `before == after + b"\n"`; `git diff -w --ignore-blank-lines --exit-code -- infra/tests/environment.tftest.hcl` is empty. Ordinary `git diff -w` still shows the blank-line removal because Git requires `--ignore-blank-lines` to suppress that difference. The PRD and older approved task evidence are unchanged. No full application or Terraform test rerun was needed for these documentation/EOF-only edits.
