---
status: done
summary: Task 4 third scoped batch ports dashboard sessions, session slots and speaker gate tests; all 47 original cases retained. Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — Sessions, slots and speaker gate

Branch `refactor/revamp`; dispatched at `5292bb39`, committed after independent batch `23a85a1a`. This three-file batch is complete; the orchestrator retains Task 4 status and later review ownership.

## Changes and preservation

| File under `web/tests/features/` | Cases before → after | Behavior preserved |
|---|---:|---|
| `dashboard/SessionsPage.test.tsx` | 11 → 11 | Every status chip, destination, date/title/report link, pagination, retry, headings, empty copy and rating flag. Typed exact list responses replace backend creation; one-shot page/error responses exercise only visible sequencing. The deliberate future-status payload stays outside the generated enum. |
| `session/slots.test.tsx` | 24 → 24 | All expanded gate visibility and rating locking/flag variants. Typed speaker/rating payloads and explicit status documents replace uploaded-session setup; the saved goal is awaited so fallback reads finish inside their case. |
| `speakers/SpeakerGate.test.tsx` | 12 → 12 | Two/three speaker cards, samples, labels, keyboard choice, error handling and final choice. Confirmation asserts exact POST path/body and explicit statusSource emission removes the gate. Accepted POST without a new document keeps controls locked. API errors use the generated public error envelope, with friendly copy and controls enabled for retry. Completed state uses the canonical sample report and typed transcript. |

All 47 expanded runtime names are identical between original and ported native Vitest JSON reports. No case was added, deleted, moved or renamed. Only T0-099–T0-109, T0-257–T0-280 and T0-284–T0-295 change in the ledger. The cumulative ledger now has **142 checked / 440 open** of the original 582 rows.

The old mock-storage speaker assertion becomes the chosen-speaker request contract plus the visible document-driven gate change. The three mock `listRuns(...).length === 1` assertions become explicit first-run terminal documents, the same report/retry/new-session UI outcomes, final clinician controls and zero session mutations. Durable speaker/run storage and run uniqueness remain with 06 API tests and Task 6 real-stack journeys; the ledger records these exact replacements. No backend state machine, wildcard route or shared-helper extension was added.

## Verification

All test commands used native Vitest, Node **22.23.4**, Java **21** and a real fresh Auth emulator through Firebase CLI:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npx vitest run tests/features/dashboard/SessionsPage.test.tsx tests/features/session/slots.test.tsx tests/features/speakers/SpeakerGate.test.tsx --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4c/after.json'
```

- Protected pre-edit baseline: **47 passed / 3 files**, exit 0, **3.94 s**. `/tmp/onolys-web-t4c/before.{json,log}`. The first attempted baseline collected no tests because the previous Auth lifecycle still owned :9099; it was retried only after release.
- Test-first strict opt-in on the original slot gate case: **1 failed / 23 skipped**, exit 1, **3.48 s**. `/tmp/onolys-web-t4c/strict-red.log` records the missing explicit `/speakers` response.
- Final fresh lifecycle: **47 passed / 3 files**, exit 0, **4.03 s**, no MSW unmatched requests, stderr test errors or unhandled errors. `/tmp/onolys-web-t4c/after.{json,log}`. JSON name/status comparison passes 47/47.
- An intermediate all-passing run still logged report/transcript requests crossing from the completed speaker case into the next case. The report heading existed during loading; waiting for rendered report ID plus idle queries fixes the case boundary. The final log is clean; no strict handling or logging was bypassed.
- `npm run typecheck`, `npm run lint`, `npm run check:api`, and `npm run build -- --outDir /tmp/onolys-web-t4c/dist` all exit **0**. Logs are `/tmp/onolys-web-t4c/{typecheck,lint,check-api,build}.log`. Typecheck/lint/build were refreshed after the final readiness change. `git diff --check` passes, and generated API/report schemas are unchanged. The existing Vite native-loader, classic-script, external-output and chunk warnings are non-failing. Static checks observe concurrent unrelated worktree edits; this commit owns only its three tests, ledger rows and artifact.
- Firebase shutdown completed. :9099, :4400 and :4500 were verified free and ownership released to the orchestrator; no restart is planned.

## Boundaries and next work

No production, schema, dependency, CI, task status, Auth helper or e2e edits. No Kane CLI, delegation, new worktree/branch, push, PR, deployment, tag or cloud action. No owner-only step or new design decision. Remaining Task 4 batches and the 08 acceptance/review gates stay with the orchestrator.
