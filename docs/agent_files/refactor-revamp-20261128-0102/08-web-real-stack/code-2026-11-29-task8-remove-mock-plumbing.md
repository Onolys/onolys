# Code Run — 2026-11-29 — 08 / Task 8

Branch: `refactor/revamp`; existing linked worktree. Parent authorized source/port ownership after Task 6 full104 and smoke11; shared tracking was updated only after Task 6 commit `53a2c195`. Native repository tools only; no Kane CLI, new worktree/branch, dependency/schema/UI/cloud/deploy/push/PR change.

## Changes

Deleted production API mock state/handlers/fixtures, browser worker and its env/script/settings/hosting ignores, fake voice relay and its obsolete ten-case suite, and the nine legacy unit journeys already covered by real-stack browser tests. The app installs the real Firestore status listener directly and starts real Firebase Auth. Firestore uses the default database and the existing memory cache/emulator connection. The relay factory constructs a native WebSocket with ArrayBuffer audio; the existing controller injection type remains beside it.

The memory status emitter moved unchanged into the existing test helper, with all consumers updated. Every unit suite now shares the strict empty MSW server: only the exact Auth-emulator origin bypasses interception, status/handlers reset after every test, and all temporary per-file switches are removed. No fallback or newly declared ambient HTTP handler was needed. The unused mock UID decoder was removed while preserving the real Auth account-isolation helpers. Config/Firestore tests retain remaining behavior and counts; the existing vendor WebSocket helper test now covers the native relay factory and binary type. Minimal README/env corrections remove obsolete deleted commands and env references; the wider Tasks 9–10 sweep remains separate.

## Test-first and verification

Before production changes, `npx vitest run tests/config.test.ts tests/api/firestoreListener.test.ts tests/helpers/network.test.ts` failed exactly once: the default Firestore initialization still supplied the removed database argument. The other 30 cases passed. After implementation, from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
WEB_TEST_COVERAGE=1 npm test
```

**60 files / 891 cases PASS**, no failed/skipped cases, start **03:02:08 UTC**, Vitest **54.95 s**, exit 0. The native package script owned one real Auth-emulator lifecycle and shut it down cleanly. No unexpected MSW request, test stderr, unhandled exception/rejection, React act or listener warning occurred. Existing Vite native-config extension notice remains. Coverage: statements **95.30% (2356/2472)**, branches **88.32% (1627/1842)**, functions **93.99% (626/666)**, lines **97.16% (2053/2113)**.

After the full run, a test-only MessageEvent type annotation and removal of blank lines left by migration flags were finalized. `npx vitest run tests/helpers/network.test.ts tests/config.test.ts tests/api/firestoreListener.test.ts tests/helpers/renderApp.test.ts`: **4 files / 34 cases PASS**, **2.72 s**, exit 0. No Auth restart was needed for these network/config/helper cases.

| Final command/check | Actual result |
|---|---|
| `npm run typecheck` | exit 0 |
| `npm run lint` | exit 0 |
| `npm run build -- --outDir /tmp/onolys-task8/dist` | exit 0; existing Vite config/classic-script/chunk-size notices only |
| `npm run check:api` | exit 0; generated schema.d.ts/report.d.ts unchanged |
| PRD mock-plumbing grep in web/.github/scripts, lockfile excluded | 0 matches |
| `git grep VITE_FIRESTORE_DATABASE web` | 0 matches |
| Deleted source/test paths absent; no memory emitter in production; migration switches absent | pass |
| `.env.example` inspected | no mock/database variable or hardcoded emulator host; optional emulator fields blank |
| `git diff --check`; no className diff | pass |

First plain `npm test` found no `firebase` on this shell's PATH and ran no tests; the successful native run above used the existing established CLI path. One typecheck exposed the narrow RelaySocket event-listener type in the adjusted helper assertion; final MessageEvent annotation fixes it, and final typecheck/targeted tests pass. No product behavior or assertion was weakened. Logs: `/tmp/onolys-task8/{red,unit,final-touched,typecheck,lint,build,check-api}.log` (ephemeral).

## Coverage accounting and remaining work

All **582 / 582** original T0 rows are now checked, including the 23 rows owned by this task. Unit count: **910 − ten fake-relay tests − nine browser-migrated journeys = 891**. The config ten and render helper three cases remain. Each removed fake case retains its reason/API owner in the ledger; those API owner tests were inspected, not newly executed. The native relay binary assertion remains in the existing network helper case. No new test case was added.

Tasks 9–11, the integrated browser gate on the final tree, hosted CI/job timing and owner glance at visual screenshots remain with the orchestrator. This task claims no new browser pass after deleting the mocks and no full 08 acceptance. Stack/Auth ports are free after orderly native shutdown; no optional restart.
