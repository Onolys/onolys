---
status: done
summary: Local 08 Tasks 4–5 checkpoint; exact emulator coverage gate passes 910 cases in 62 files; 459 original migration rows complete and 123 explicitly deferred.
date: 2026-11-29
---
# 08 Tasks 4–5 — local checkpoint

Branch `refactor/revamp`, existing linked worktree `/root/projects/onolys/onolys/.worktrees/refactor/revamp`. Tested committed product/unit checkpoint `600e3cb49f66ac32958dbf52dd03e6b5c90f031e`; this task changes only TASKS, the T0 ledger and this evidence. Concurrent Task 6 browser `.cjs` edits remain with their owner and are excluded from this documentation commit and checkpoint push. The ignored branch `_next-context_.md` is refreshed separately.

## Scope and accounting

Task 4 is locally finished across its bounded page/controller batches and mock-suite retirement. The individual batch artifacts retain test-first evidence, original runtime-name comparisons and exact HTTP/status/vendor-WebSocket replacements. Controller `9853f85bbfcf6b6210b726a1b6763ee5598b3963` verifies all five T0-146–150 names through official MSW `ws.link`, 5/5 PASS without Auth; this checkpoint checks those five ledger rows. No hand-written socket or duplicate backend state machine was introduced. `600e3cb4` retires four duplicate fake suites (151 cases), preserves 15 canonical public sample/schema cases, and records each of the other 136 retirements with its actual owner or fake-only reason.

The original ledger contains 491 unit/supporting rows plus 91 browser rows = 582. It is now **459 checked / 123 open**. Open rows are T0-082–091 config (10), T0-151–160 fake relay (10), T0-329–337 journeys (9), T0-338–340 render helper (3), and T0-E001–E091 original browser (91): **32 Task 6/8 unit/supporting + 91 browser**. Task 4 local completion does not claim these later-owned cases complete. Grep for `email/rate-limited` has zero matches in tracked `web` or installed `web/node_modules/@onolys/common`; Firebase SDK and generic capacity error paths remain outside R6's removed application error.

Task 5 is locally finished at `5292bb3992fbbebdb0133d9d21e6f4b8fad6b60b`: real UI signup, real API-issued emulator verification codes consumed through the app, Settings, upload/clinician/report and sample; browser collector reports zero unexpected CSP violations before an intentional positive control. The retained raw JSON independently verifies 2 expected, 0 unexpected/skipped/flaky, no errors, 40.972363 s runner / 41.96 s shell. SHA-256 of `/tmp/onolys-web-task5-final-d1gfabuu/results.json`: `8bda25ab37aef1f1633bad1d58c51a0265530995fc49ff7583df63fb0cdcbd9b`. The run log verifies graceful API shutdown; the Task 5 artifact records all five stack ports free. The redundant policy-header assertion was removed after two passing browser proofs to meet the browser-violations-only decision; the attempted extra run was cancelled before cases completed due to Auth ownership reassignment and adds no pass evidence. This checkpoint does not repeat or inflate that browser evidence. Full 91-case migration, smoke and axe remain Task 6.

## Fresh exact web gate

From `web/`, using installed Node **22.23.4**, Java **21**, Firebase CLI `/tmp/fbt/node_modules/.bin/firebase` and the repository's native Vitest **5.1.1**:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
WEB_TEST_COVERAGE=1 npm test
```

No argument forwarding, alternate runner, test edit, retry or changed concurrency. This starts the package script's single Auth-emulator lifecycle and runs `vitest run`. Actual result: **62 files / 910 cases PASS**, no failed/skipped cases, start **02:26:37 UTC**, Vitest **72.44 s**, complete command **75.81 s wall / 183.16 s user / 13.63 s sys**, exit **0**. Reconciliation verified against the measured Task 3 count: **1046 − 151 + 15 = 910**, and **65 − 4 + 1 = 62 files**.

v8 coverage: statements **89.23% (3000/3362)**, branches **80.19% (2025/2525)**, functions **89.65% (771/860)**, lines **92% (2636/2865)**. These aggregate values include the staged production mocks still present until Task 8; retiring their duplicate suites changes aggregate coverage. This is local unit evidence, not hosted CI or full 08 coverage acceptance.

The log has zero unexpected MSW requests, stderr test failures, unhandled errors, React act warnings or listener warnings. The sole runner warning is the existing Vite native config-loader extension notice. The Auth emulator emits two expected local verification-action messages, demonstrating actual email action issuance. Normal Firebase Auth/hub/logging shutdown completed; `ss` confirmed :9099/:4400/:4500 free. Ownership was then permanently released to the orchestrator for Task 6; no further Auth run was started.

| Fresh static command | Result | Shell wall |
|---|---|---:|
| `npm run typecheck` | exit 0 | 15.40 s |
| `npm run lint` | exit 0 | 16.03 s |
| `npm run check:api` | exit 0, regenerated declarations unchanged | 3.11 s |
| `npm run build -- --outDir /tmp/onolys-web-t45-checkpoint/dist` | exit 0 | 14.36 s |

Static commands ran with the same Node path; independent commands overlapped the unit run, so their durations are not an additive serial lane or complete-job measurement. Build retains existing native-loader, classic theme-init, external-output and chunk-size warnings. `git diff --exit-code 9aaea469 -- web/src/api/schema.d.ts web/src/api/report.d.ts` passes against the pre-08 baseline; the remote checkpoint comparison also passes. Documentation whitespace checks pass. Logs/times are under `/tmp/onolys-web-t45-checkpoint/{test,typecheck,lint,check-api,build}.{log,time}`; files there may be ephemeral.

## Next scope and limits

Tasks 4 and 5 are marked done locally. Continue Task 6 journeys/mobile/visual on the existing branch/worktree, then Task 7 CI and actual job budgets, Task 8 deletion, Tasks 9–11 remaining wiring/docs/acceptance and the subproject review. No hosted CI run, full real-stack browser suite, cross-browser/axe sweep, complete-job under-five-minute claim, production-mock deletion, owner visual review or full 08 acceptance is claimed. No owner-only blocker for this checkpoint.

The user authorized only a fast-forward push of this immutable committed checkpoint to existing `refs/heads/refactor/revamp`, with remote ancestry and independent `ls-remote` verification. No Kane CLI, PR read/create/edit, new branch/worktree, tag, force push, deployment, cloud/provider operation, schema or code change is part of this task. No in-flight Task 6 change is staged or pushed by this checkpoint.
