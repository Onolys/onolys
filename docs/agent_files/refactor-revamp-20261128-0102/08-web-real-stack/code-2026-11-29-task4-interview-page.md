---
status: done
summary: Interview page suite uses exact typed HTTP responses and official MSW WebSocket interception; all 36 original cases retained. Task 4 remains in progress.
date: 2026-11-29
---
# 08 Task 4 — Interview page

Branch `refactor/revamp`; dispatched at `9687892a`, with independent SessionPage `6317e61c` and controller work committed during execution. Scope: `web/tests/features/interview/Interview.test.tsx`, T0-110–145 and this evidence. Remaining tasks and subproject review stay with the orchestrator.

## Changes and preservation

All **36 expanded cases / 36 declarations** retain their exact original full names. Programmatic comparison against T0 ledger names and native Vitest JSON passes 36/36; no case was added, deleted, renamed or moved.

- Strict server opt-in and generated `components`/`operations` response types cover scenarios, usage, interview create/read/end, session create/detail, rating view/save, signed audio target/completion, session list and public errors. Exact configured URLs replace wildcard handlers. One-shot error replies replace mutable failure switches; there is no backend state machine or default handler in the shared server.
- The existing `tests/helpers/socket.ts` uses official MSW 3.0.7 `ws.link` on the same server. Tests exercise the actual WebSocket created by the application, capture real auth/PCM/end inputs, send ready/audio/interrupted/warn/time_up frames and close the vendor client explicitly. The reconnect case observes two connections to the identical URL while preserving one recorder, pause/resume counts and Listening. No fakeRelay, scripted socket implementation or socket factory mock remains in this suite.
- All landing quota/count/link/list tags, scenario/default/chosen voice, headphone and microphone UI, denied-device handling, warning/auto-End, clean end, retry and navigation semantics remain covered. Discard/leave prompts retain route decisions, account-menu/opener/heading focus restoration, Escape behavior, in-flight locking, tab-close prevention, double-start protection and microphone-start teardown.
- The local existing audio-device seam remains necessary for jsdom. The old FetchXhr shim is removed: real jsdom XHR performs the exact cross-origin OPTIONS/PUT. Signed transport asserts actual recording bytes and MIME header, completion is awaited, and a separate explicit validating document drives the destination processing hint. The exact registration body also proves recorder codec parameters are stripped before upload.
- Fake stored state is replaced by observable contracts: chosen voice and interview linkage in create bodies, discard/end requests, no session creation on discard, final no-rating goal PUT, cached post-reservation usage snapshot and actual transport completion. The first live page case remains a strong unit equivalent of the full practice flow. Durable link/goal/quota storage and complete report progression remain with 06 API tests and Task 6's real-stack interview journey; no e2e row is checked here.

Only **T0-110–145** change in the ledger. Cumulative state after this batch: **303 checked / 279 open**, 582 original unit/browser rows.

## Verification

The T0 ledger supplies the protected original full-suite baseline (all 36 Interview cases among 1042 passing cases / 64 files). A scoped original picker probe additionally passed **1 case / 35 skipped**, **3.02 s**, before strict opt-in (`/tmp/onolys-web-t4g/original-probe.log`).

Test-first strict opt-in on the original picker voice/microphone case failed **1 case / 35 skipped**, **3.70 s**, exit 1: missing explicit scenario/usage responses prevented the Voice field. Evidence: `/tmp/onolys-web-t4g/strict-red.log`.

Final fresh native command, from `web/`, using Node **22.23.4**, Java **21** and real Firebase Auth:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npx vitest run tests/features/interview/Interview.test.tsx --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4g/after.json'
```

- **36 passed / 1 file**, exit **0**, **15.52 s** Vitest duration; `/tmp/onolys-web-t4g/after.{json,log}`. Exact runtime names/statuses match all original T0 rows. Final log has zero stderr, unmatched MSW, unhandled errors or listener warnings.
- Intermediate runs exposed immediate interview GET refetch, destination upload-limit reads, and queued vendor message delivery. Exact responses cover the reads; the final destination processing hint is awaited after completion. A `time_up` frame is delivered and observed in UI before the vendor connection closes. Reusing one vendor `ws.link` per suite avoids accumulating its internal BroadcastChannel manager listeners; each test registers a fresh server handler. No vendor shim, suppression or production change was needed.
- An additional exact audio-registration assertion initially expected codec parameters; its red result confirmed `recordingFile` intentionally sends `audio/webm`. The fixture and signed transport now assert that real normalized type (`registration-probe.log`).
- `npm run typecheck`, `npm run lint`, `npm run check:api`, and `npm run build -- --outDir /tmp/onolys-web-t4g/dist` exit **0**. Logs: `/tmp/onolys-web-t4g/{typecheck,lint,check-api,build}.log`. Typecheck/lint refreshed after final MIME assertion and whitespace cleanup. Generated API/report schemas remain unchanged; `git diff --check` passes. Existing Vite native-loader/classic-script/external-output/chunk-size warnings remain non-failing.
- All Auth lifecycles finished normally. Firebase shutdown completed and `ss` confirmed **:9099/:4400/:4500 free**. Auth ownership was permanently released to the orchestrator before ledger/evidence edits; no restart followed release.

## Boundaries

No Kane CLI, delegation, new branch/worktree, PR, push, deploy, tag or cloud mutation. No production/schema/dependency/shared-helper/CI/e2e/task-status edit. Concurrent controller and fake-suite cleanup work remains outside this commit. No owner-only action or new design decision was required.
