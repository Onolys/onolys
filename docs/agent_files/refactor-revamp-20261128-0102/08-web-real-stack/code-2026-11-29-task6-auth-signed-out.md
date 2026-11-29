---
status: done
summary: First Task 6 batch preserves all 24 original login, signup, and signed-out browser cases on the real stack.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 auth and signed-out batch

Branch: `refactor/revamp`. Started at `600e3cb4`; independent Task 4/5 documentation checkpoint `ee516577` completed during this batch. Task 6 remains in progress overall; shared TASKS and T0 ledger are orchestrator-owned and unchanged by this batch.

## Scope and reconciliation

| Original | Real-stack home | Exact T0 runtime cases | Result |
|---|---|---|---|
| `web/tests/e2e/login.spec.cjs` | `web/tests/e2e/login.stack.cjs` | T0-E001–E006 | 6 passed |
| `web/tests/e2e/signed-out.spec.cjs` | `web/tests/e2e/signed-out.stack.cjs` | T0-E020–E031 | 12 passed |
| `web/tests/e2e/signup.spec.cjs` | `web/tests/e2e/signup.stack.cjs` | T0-E032–E037 | 6 passed |

All 24 original runtime case names and four original `@smoke` tags match the T0 ledger exactly; machine reconciliation is saved with the run evidence. Original assertions remain, including UI signup via double click/Enter, unique ordinary email addresses, account-safe links, Settings focus, logout/back navigation, external-navigation rejection, loading protection, public sample, and invalid-action/404 behavior. The two pre-existing 800 ms login waits now await the safe `/new` destination. No new sleep was added; the original auth-loading sampling remains.

Login setup now uses Task 5's real API-issued Auth emulator OOB action and app verification UI. For T0-E037 the action is consumed in a sibling tab in the same browser context, then returning focus to the original verification tab lets its real refresh follow the preserved `/sessions/new` destination. The helper accepts a separate action page and optional Continue click; its defaults still serve Task 5's smoke/CSP cases. No account-admin patch, dummy verification code, preverified account, or fake token is used for verification.

The historical T0-E037 name says “dashboard”; its original assertion is the **New session** heading. The migrated case retains that name/assertion and additionally proves `/sessions/new`, preserving the actual next target. Sign-out continues to assert plain `/login` without `next=/settings`; no product navigation behavior changed.

The temporary `E2E_STACK=1` project now selects every `*.stack.cjs` except `csp.stack.cjs`/`visual.stack.cjs`, which belong to the CSP project. Without the switch the four still-unported legacy files remain the default. Discovery is **26 stack cases / 5 files** (24 migrated + existing smoke/CSP) and **67 legacy cases / 4 files**: 24 + 67 = the original 91, plus the two Task 5 harness proofs. Remaining Task 6 batches must port those 67 cases and journeys, then remove the temporary selection/filenames and flip the default.

## Executed evidence

Test first: before implementation, `E2E_STACK=1 npm run e2e -- --list 'login.stack.cjs|signup.stack.cjs|signed-out.stack.cjs'` exited 1 with `No tests found`. After implementation, discovery listed all 24 cases with their original names/tags.

Final browser command from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 E2E_STACK=1 \
  /usr/bin/time -o /tmp/onolys-web-task6-auth-m9wmcts2/run.time \
  npm run e2e -- --config /tmp/onolys-web-task6-auth-m9wmcts2/playwright.config.cjs --trace off \
  > /tmp/onolys-web-task6-auth-m9wmcts2/run.log 2>&1
```

The task-owned temporary wrapper imports the repository Playwright config and changes only reporter/output destinations and the executable to installed `/usr/bin/google-chrome`. It uses repository specs/helpers, native Playwright servers running `api/scripts/dev.sh` and stack Vite, two CI workers, zero retries, and existing timeouts. No Kane CLI, browser download, cloud/provider access, dependency change, app-source change, schema change, push, deployment, or overwriting of earlier evidence.

| Check | Actual result |
|---|---|
| All three migrated specs + existing shared-helper smoke/CSP | **26 passed**, 0 failed/skipped/flaky, 0 runner errors |
| Runtime | **59.680872 s** runner / **60.47 s** shell wall |
| Original browser-error assertions | Passed; this run does not claim a new universal console collector |
| Existing stack CSP proof | Zero unexpected violations through signup/verification/upload/report/sample; deliberate positive control still detected |
| `npm run typecheck` | Exit 0 |
| `npm run lint` | Exit 0 |
| `npm run build -- --outDir /tmp/onolys-web-task6-auth-build --emptyOutDir` | Exit 0 |
| `npm run check:api` | Exit 0 |
| `git diff --exit-code 600e3cb4 -- web/src/api/schema.d.ts web/src/api/report.d.ts` | Exit 0 |
| Exact T0 title/tag reconciliation | 24 original = 24 migrated; IDs listed above |
| `git diff --check` | Exit 0 |
| Native teardown ports :8000/:8080/:9099/:5173/:4173 | No listeners |

Evidence directory: `/tmp/onolys-web-task6-auth-m9wmcts2/` contains `playwright.config.cjs`, `run.log`, `run.time`, `results.json`, `results/`, `reconciliation.json`, and empty `ports-after.txt`. JSON start: `2026-11-29T02:28:31.327Z`; SHA-256: `43c87de2af83ffe9967cfe6cf0e94aac88b555ac6cdf6cbc03a0e9563e4afab9`.

No emulator/browser was started until the orchestrator explicitly transferred exclusive port ownership after the 910-case unit checkpoint. Native graceful teardown released all five ports; the permanent release was reported immediately afterwards. No browser/emulator reruns occurred after release. Only known Vite loader/theme-init/chunk and Node color warnings occurred in the runner log. No extra full unit run or workflow/actionlint run was needed for this browser-only change.

## Handoff

Done: this 24-case auth/signed-out batch and shared-helper regression proof. Next: orchestrator updates T0-E001–E006 and T0-E020–E037 from the evidence; remaining Task 6 browser/journey/mobile/visual batches and final default flip stay pending. No owner-only step or new design decision for this batch. TASKS/T0/handoff indexes outside this scoped artifact remain parent-owned.
