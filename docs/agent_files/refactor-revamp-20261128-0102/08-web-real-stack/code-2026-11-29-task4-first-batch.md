---
status: done
summary: First Task 4 batch ports five files to strict network seams, preserving all 28 cases; Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — First five-file batch

Branch `refactor/revamp`; starting HEAD `fd366601`. This batch is done; Task 4 remains in progress. The parent orchestrator owns TASKS.md status tracking.

## Changes and preservation

| File under `web/tests/` | Cases before → after | Change |
|---|---:|---|
| `api/tokenRetry.test.tsx` | 3 → 3 | Strict server, typed usage response, one-shot unauthorized/success sequence and explicit paired barriers for concurrent unauthorized responses. Request counters only observe calls; they do not choose responses. |
| `app/createAuthService.test.ts` | 4 → 4 | Strict server; the real Auth emulator accepts the forwarded token through `accounts:lookup`, returns a nonempty UID, and the signed-in service returns the identical token. Removes the mock JWT-parser dependency. |
| `app/recovery.test.tsx` | 14 → 14 | Strict server, schema-typed list/error/transcript bodies, explicit missing status through `statusSource.remove`, and one-shot successful list response before background failures. The essential report failure explicitly supplies its parallel transcript response. |
| `features/settings/Settings.test.tsx` | 3 → 3 | Strict server, typed usage responses for each page state, two one-shot server failures for the query's initial attempt/retry, then success for the Retry button. Retains the negative API-key probe. |
| `features/report/SampleReportPage.test.tsx` | 4 → 4 | Strict server; all sample assertions, including zero network requests, unchanged. |

No case was deleted, renamed, moved or added. Exact expanded runtime names match between before/after JSON. Assertions remain, with the explicitly authorized equivalent real-Auth account-binding check replacing the legacy UID-parser comparison. No lifecycle backend or default handler was introduced. No shared-helper extension was needed.

Only T0-015–T0-021, T0-052–T0-065, T0-185–T0-188 and T0-281–T0-283 are newly checked in the ledger. Together with Task 2 this is **42 checked / 540 open** of the original 582 affected cases.

## Verification

All native Vitest runs below used a fresh actual Auth-emulator lifecycle, Node **22.23.4**, Java **21**, from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npx vitest run tests/api/tokenRetry.test.tsx tests/app/createAuthService.test.ts tests/app/recovery.test.tsx tests/features/settings/Settings.test.tsx tests/features/report/SampleReportPage.test.tsx --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4a/after.json'
```

- Before: **28 passed / 5 files**, exit 0, **5.39 s** Vitest duration. `/tmp/onolys-web-t4a/before.{log,json}`.
- Test-first strict opt-in before explicit response migration: **3 failed / 25 passed**, exit 1, **6.89 s**. All failures are Settings cases exposing their implicit legacy usage fallback; MSW reports unmatched usage requests. `/tmp/onolys-web-t4a/strict-red.log`.
- After: **28 passed / 5 files**, exit 0, **10.27 s**. `/tmp/onolys-web-t4a/after.{log,json}`. Auth emulator shutdown completed, and the port was released to the independent Task 5 validation.
- Runtime-name comparison of both JSON reports confirms the same 28 expanded cases, all passed afterward. No full suite rerun was needed for this batch.

With the same Node PATH, `npm run typecheck`, `npm run lint`, `npm run check:api`, and `npm run build -- --outDir /tmp/onolys-web-t4a/dist` each exit **0**. Logs are `/tmp/onolys-web-t4a/{typecheck,lint,check-api,build}.log`. `git diff --check` passes; generated `schema.d.ts` and `report.d.ts` are unchanged. Existing Vite native-loader/classic-script/chunk notices and the deliberate external-output warning remain non-failing. Static gates observed the shared worktree's concurrent Task 5 changes; this commit stages only this batch's files.

`git grep -n 'email/rate-limited' -- web` and the equivalent pinned `@onolys/common` source search return no matches. No email-remnant edit was needed; Firebase throttling and generic quota errors remain. None of the five ported files imports `mocks/`. The existing indirect `renderApp` UID helper stays for still-unported suites, as authorized; no replacement parser was added. Strict setup's sole real Auth-emulator exemption is unchanged.

## Boundaries and next work

No product/schema/dependency, task status, CI, e2e or local-dev configuration change belongs to this batch. No Kane CLI, new branch/worktree, push, PR, deployment, tag or cloud mutation was used. Remaining Task 4 files and Tasks 5–11 remain with the orchestrator. No owner-only step or design gap was found. Per-subproject review remains due when the complete subproject finishes.
