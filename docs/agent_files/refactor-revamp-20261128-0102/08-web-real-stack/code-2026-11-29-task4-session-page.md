---
status: done
summary: Task 4 scoped SessionPage batch replaces stateful backend actions with typed strict HTTP fixtures and explicit status documents; all 68 original runtime cases remain. Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — Session page

Branch `refactor/revamp`, dispatched at `ab790d0c`, committed after independent upload batch `9687892a`. This one-file batch is complete; the orchestrator owns remaining Task 4 work and its eventual review.

## Changes and preservation

`web/tests/features/session/SessionPage.test.tsx` now uses the strict no-default-handler server, generated-schema-typed detail/rating/speakers/report/upload responses, and explicit `statusSource` documents. A small file-local fixture registers literal read responses and initial documents; it does not simulate API mutations or advance a lifecycle. Every mutation has an exact endpoint and expected body, including empty bodies for cancel/retry/delete/completion. Report data comes from the existing frontend sample. Missing-document cases reuse `createMemoryStatusEmitter({ reportMissing: true })`; the listener-error case waits for its subscription before emitting an error.

All **61 original declarations / 68 expanded runtime cases** are retained with exactly the same names. Compared programmatically against all **T0-189–T0-256** rows: **68/68 names equal, 68/68 passed**, no additions, deletions, renames or moves. Preserved behavior includes:

- Named, change-goal and Unicode headings; both completed-session redirects and replacement navigation.
- Upload/validation/transcription and coding/tips/report rendering; no detail polling while the listener works, listener recovery, lookup errors and unsubscribe on navigation.
- Upload, speaker and rating slots; final/draft/blank goal behavior; rating flag and input locks.
- Incomplete-upload file selection and resumption through signed PUT and completion; failure kind/code copy, countdown and retries, cap/concurrent/free-run gates, upload-failed stubs and not-found links.
- Cancel confirmation variants, pending spinner, counted/not-counted/omitted messages, reload rendering, delete confirmation/navigation, errors and live completion.
- Progress bar/name/value, elapsed text, phase hints, step styling/spinners/reduced motion, unchanged live-region text and cancel placement.

Mock storage checks become observable client contracts. Final goal saving asserts the exact final no-rating PUT plus the submitted-status UI. Blank goals assert no outgoing PUT. Resumed uploads assert the registration payload, signed content type and ten raw bytes, completion POST, registered job and validating copy. Deletion asserts the bodyless DELETE and list navigation. A cancelled reload supplies an independent counted-cancelled snapshot; this tests rendering after reload, while **06 API tests and Task 6 real-stack journeys own actual durable persistence and lifecycle correctness**. T0-197 stays as a component status/rendering test; no Task 6 or existing browser row is marked complete here.

## Verification

Native Vitest only, Node **22.23.4**, Java **21**, real Auth emulator; no Kane CLI.

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:/usr/lib/jvm/java-21-openjdk-amd64/bin:$PATH \
firebase emulators:exec --only auth --config ../api/firebase.json --project demo-onolys \
  'npx vitest run tests/features/session/SessionPage.test.tsx --reporter=default --reporter=json --outputFile=/tmp/t4session-after.json'
```

- Test-first strict negative: replace only the named-session fixture title with `Wrong strict probe`; run the existing `uses the session name in the heading` case. **1 failed / 67 skipped**, **6.48 s**, exit **1**, because the expected heading is absent. The fixture is restored immediately. `/tmp/t4session-negative.log`.
- Initial full strict run: **67 passed / 1 failed**. Navigating to Settings in the unsubscribe case also requests `/usage`; the test now declares that exact read and awaits the rendered Settings heading and settled queries. No production change.
- Final focused run: **1 file / 68 passed**, **11.60 s**, exit **0**. `/tmp/t4session-after.{json,log}`. No stderr, unexpected MSW request, unhandled error or React act diagnostic. JSON SHA-256: `554c0add7cc4824c61041b13d7dce92538d63ba7b94e9753ff948dca664ee655`.
- `npm run typecheck`, `npm run lint`, `npm run check:api`, `npm run build`: exit **0**. Logs `/tmp/t4session-{lint,api,build}.log`; the build includes its own TypeScript check. Build has only existing Vite native-loader, classic-script and chunk-size warnings. Generated `schema.d.ts` and `report.d.ts` are unchanged after regeneration. `git diff --check` passes.
- Asynchronous cases await actual request/render completion, including the resumed upload and destination views. The no-poll case advances the application clock explicitly; no arbitrary sleep was added.
- Auth ownership was transferred explicitly from the upload worker before launching. All verification is complete; Firebase shut down and `ss` confirmed **:9099/:4400/:4500 free**. Ownership was permanently released to the orchestrator before the ledger/artifact edits; no further emulator launches.

## Boundaries and next work

Only this test, **68 exact SessionPage ledger rows** plus their evidence, and this artifact are included. The cumulative ledger is **267 checked / 315 open**, 582 original migration cases. **Task 4 remains in progress.** No production source, generated contract, shared helper, task status, dependency, CI or e2e changes. No branch/worktree creation, delegation, push, PR, cloud, deploy or tag action. Review and remaining batches stay with the orchestrator. No owner-only blocker or open design decision.
