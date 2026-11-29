---
status: done
summary: Task 4 upload-form batch ports all 33 NewSessionPage cases to exact typed HTTP responses and explicit status documents. Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — NewSessionPage upload form

Branch `refactor/revamp`; dispatched at `517ef7aa`, with independent report/rating batch `ab790d0c` committed before this batch. Scope: `web/tests/features/upload/NewSessionPage.test.tsx`, its T0 ledger rows and this evidence. The orchestrator owns remaining Task 4 work and review.

## Changes and preservation

All **33 expanded cases / 27 declarations** remain in the same suite with identical original names. No case was added, deleted, renamed or moved. The historical `Transcript upload with the mock API` describe name remains solely to preserve the T0 runtime identity; it now uses explicit typed responses/status documents.

- Strict server opt-in replaces mock imports/configuration. Generated `components` and `operations` types cover upload limits, session creation/detail, rating saves/views, signed upload targets, completion, transcript acceptance, speakers and public errors. No shared helper changed.
- Audio type/size/duration validation, short warnings, latest-pick ordering, language/title fields, required change goal, textarea counter and rating flag behavior retain their original assertions.
- The real form and app-level uploader execute create → final goal PUT → audio registration → cross-origin XHR PUT → completion. Exact handlers match the configured API path and the single signed object URL, including its real jsdom CORS OPTIONS request. A held signed PUT proves navigation happens while the registered job is uploading; released transport asserts actual File bytes, required headers, completion and final job phase. This replaces inspection of fake backend lifecycle storage.
- Duplicate clicking additionally asserts one create and a nonempty UUID idempotency key. Final-goal ordering/body, 409 acceptance, 422 field copy, retry without a second create/goal save, terminal cleanup, fresh keys after cleanup, language forwarding and changed served limits remain covered. One-shot response sequences replace mutable failure switches.
- Raw TXT/JSON uploads retain exact bytes/content types and no-audio assertions; Authorization is compared directly to the real signed-in Auth service token, replacing the mock UID parser. Error cards retain friendly copy, request references and private-message suppression.
- Leaving the form during a held preparation retains the Settings route while the app-level transfer finishes; the test awaits actual completion. Query readiness and upload completion are awaited before case boundaries, including deletion cleanup.
- The two transcript-label UI cases receive explicit awaiting-input/running status documents and typed speaker responses. They retain Alex/Sam gate visibility and T/C coding/no-gate outcomes. Transcript inference, durable persistence and full report progression remain with the actual 06 API tests and Task 6 real-stack journeys; no backend state machine was ported.

Only **T0-296–T0-328** change in the ledger. Original names and assertion columns remain intact, with explicit replacements documented for fake-storage/token assertions and the two label journeys. Cumulative ledger: **199 checked / 383 open**, total **582** original unit/browser rows.

## Verification

Commands used native Vitest, Node **22.23.4**, Java **21**, installed Firebase CLI and a fresh real Auth emulator. From `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npx vitest run tests/features/upload/NewSessionPage.test.tsx --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4e/after.json'
```

- Protected original-file baseline: **33 passed / 1 file**, exit 0, **9.63 s**. `/tmp/onolys-web-t4e/before.{json,log}`.
- Test-first strict opt-in on the unchanged oversized-file case: **1 failed / 32 skipped**, exit 1, **3.75 s**. The missing explicit upload-limits response causes the expected absent validation alert, with strict MSW diagnostics. `/tmp/onolys-web-t4e/strict-red.log`.
- Final scoped run: **33 passed / 1 file**, exit 0, **10.57 s**; zero unmatched MSW requests, stderr or unhandled errors. `/tmp/onolys-web-t4e/after.{json,log}`. JSON comparison matches every exact original full name and passed status, 33/33.
- Intermediate verification exposed the signed URL's real cross-origin preflight and the registry's intended eviction of finished unobserved jobs. Exact CORS responses fix the former; holding the actual PUT and inspecting the registered job before release fixes the latter. No production behavior, strict handling or diagnostics changed. The final test source is unchanged after the successful run.
- `npm run typecheck`, `npm run lint`, `npm run check:api`, and `npm run build -- --outDir /tmp/onolys-web-t4e/dist` exit **0**. Logs: `/tmp/onolys-web-t4e/{typecheck,lint,check-api,build}.log`. Final typecheck/lint/build include concurrent SessionPage work after its temporary typing errors were corrected; this commit owns no SessionPage edits. Generated API/report schemas are unchanged and `git diff --check` passes. Existing Vite native-loader, classic-script, external-output and chunk warnings remain non-failing.
- Firebase shutdown completed. :9099, :4400 and :4500 were verified free, and Auth ownership was released permanently to the orchestrator. No emulator was restarted after release.

## Boundaries and next work

No production/schema/dependency, shared helper, task status, e2e, CI or configuration changes. No Kane CLI, delegation, new branch/worktree/tag, push, PR, deploy or cloud mutation. No owner-only step or new design decision. Remaining Task 4 ports, Task 6 durable journeys and the subproject acceptance/review gates remain with the orchestrator.
