---
status: done
summary: Second Task 4 batch ports five suites to strict network seams, preserving all 53 cases; Task 4 remains open.
date: 2026-11-29
---
# 08 Task 4 — Second five-file batch

Branch `refactor/revamp`; starting HEAD `091afab5`, with the independent scoped Task 5 commit `5292bb39` advancing HEAD during this work. This batch is done; Task 4 remains open. TASKS.md tracking belongs to the parent orchestrator.

## Changes and preservation

| File under `web/tests/` | Cases before → after | Change |
|---|---:|---|
| `app/layout.test.tsx` | 22 → 22 | Strict server; real Auth and real SessionsPage with an explicitly installed schema-typed empty list per relevant case. Settings/new-page usage is supplied only where visited. Header, menu keyboard/pointer events, links, focus, sign-out success/failure, cache and upload cancellation assertions remain. Only the error-boundary case injects a throwing route through renderApp. |
| `app/legal.test.tsx` | 8 → 8 | Empty strict server. Legal content, signed-in/out access, footer links, attributes, order, copyright and styling assertions remain. |
| `app/routes.focus.test.tsx` | 1 → 1 | Empty strict server. Same login/signup navigation and heading-focus assertions. |
| `app/routes.test.tsx` | 15 → 15 | Explicit per-table-case usage, list and upload-limit responses; unknown abc123 has typed 404 detail/report/transcript responses and an explicitly missing status doc. Auth/public routes need no API handlers. Route, auth-phase, heading and landmark assertions remain. |
| `features/dashboard/NewSessionChooser.test.tsx` | 7 → 7 | Typed usage responses for each case. Independent eval/interview limits are direct API payloads, replacing backend cap configuration. Greeting fallbacks, counts, disabled interview action, reset-time copy and navigation assertions remain. |

No case was added, removed, moved or renamed. Before/after JSON has the identical 53 expanded runtime names, all passing after migration. Original assertion expressions remain. Network-using cases wait for their queries to settle before teardown: heading visibility alone can precede token retrieval and dispatch, allowing an earlier case's request to arrive after strict handlers reset. The completed passing run has zero MSW/unhandled-request diagnostics.

Only **T0-022–T0-051, T0-066–T0-081 and T0-092–T0-098** are newly checked in the ledger: **95 checked / 487 open**, out of the original 582 unit/browser cases. No global/default response, lifecycle backend, shared-helper extension or production change was introduced. The indirect legacy renderApp UID utility remains for later Task 6/8 cleanup.

## Verification

Native Vitest, Node **22.23.4**, Java **21**, fresh real Auth-emulator lifecycles. From `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npm exec vitest run -- tests/app/layout.test.tsx tests/app/legal.test.tsx tests/app/routes.focus.test.tsx tests/app/routes.test.tsx tests/features/dashboard/NewSessionChooser.test.tsx --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4b/after.json'
```

- Before: **53 passed / 5 files**, exit 0, **5.74 s** Vitest duration. `/tmp/onolys-web-t4b/before.{log,json}`.
- Test-first strict opt-in before response migration: **3 failed / 50 passed**, exit 1, **8.08 s**. Chooser quota/count cases expose missing usage responses; strict MSW diagnostics also expose implicit requests in other cases. `/tmp/onolys-web-t4b/strict-red.{log,json}`.
- Migrated and query-settled: **53 passed / 5 files**, exit 0, **6.73 s**. `/tmp/onolys-web-t4b/after.json`; exact runtime-name comparison passes. Completed run's console result and zero-diagnostic inspection were observed by the worker and reported to the orchestrator. Fresh Auth shutdown completed and :9099 was released.
- Typecheck then required an explicit `index: false` on the injected non-index route; lint removed an unused destructure in a no-network case. After those static-only cleanups, typecheck/lint pass. An optional repeat had already launched as port ownership transferred to Task 4c; it was stopped with SIGINT to its exact Firebase PID on the orchestrator's instruction, with graceful shutdown confirmed. That interrupted repeat is excluded from results; its log is `/tmp/onolys-web-t4b/after-interrupted.log` (it overwrote the prior console log, but did not overwrite the complete passing JSON). The parent will cover the final static-only edits in the later phase gate.

`npm run typecheck`, `npm run lint`, `npm run check:api` and `npm run build -- --outDir /tmp/onolys-web-t4b/dist` each exit **0**. Logs: `/tmp/onolys-web-t4b/{typecheck,lint,check-api,build}.log`. `git diff --check` passes; generated `schema.d.ts` and `report.d.ts` remain unchanged. Existing Vite native-loader, classic-script, chunk-size and intentional external-output notices remain non-failing.

## Boundaries

No Kane CLI, new branch/worktree, pull/switch, push, PR, deployment, tag, cloud/live mutation, dependency, production/schema, CI/e2e or local-dev configuration change. The interrupted optional repeat/port handoff above is recorded explicitly. Task 5's files and commit were preserved. No owner-only action or design gap was found. Remaining Task 4 batches and Tasks 6–11 remain with the orchestrator; subproject review is due when the complete subproject finishes.
