---
status: done
summary: Real-stack session browser cases and cross-page journeys, including isolated rating-on, real retries, quota holds, deletion, and sample isolation.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 session and reporting batch

Branch `refactor/revamp`, continued in the existing worktree from `e23efd43`. TASKS.md, the T0 ledger, and the old `web/tests/flows/flows.test.tsx` remain parent-owned; the old unit journeys stay until Task 8. No product source, adapter, schema, dependency, cloud, push, or deployment change.

## Coverage mapping

Paths below are relative to `web/tests/e2e/`. All original browser test names and tags are retained exactly; the obsolete describe label `browser behaviours (mock backend)` becomes `browser behaviours (real stack)`.

| T0 case | New location and behavior |
|---|---|
| T0-E015 | `session-flow.stack.cjs:17` — original non-audio/short-audio/required-goal precheck |
| T0-E016 | `session-flow.stack.cjs:38` — original double Start smoke case; actual upload/transcription reaches the clinician gate with no failed HTTP responses during upload |
| T0-E017 | `session-flow.stack.cjs:46` — original missing-session recovery |
| T0-E018 | `session-flow.stack.cjs:52` — original Settings smoke case with usage/account regions and no retired API controls |
| T0-E019 | `session-flow.stack.cjs:62` — original interview picker URL/page-error/console assertions |
| T0-329 | `journeys.stack.cjs:8` — default signup/OOB verification, audio/goal, real transcription, clinician, one report without comparison or rerun controls; persisted final rating flag and one run |
| T0-330 | `journeys.stack.cjs:25` — genuine Engine failure, transient fixture, actual Retry POST 202, two persisted runs |
| T0-331 | `rating.stack.cjs:22` — signup/verification including unverified refresh, final rating before clinician, no early run, actual final report/regions, one version/run, rating_id association, backend refusal to mutate final rating, report reopened from sessions |
| T0-332 | `rating.stack.cjs:58` — actual No rating card action, Onolys-only report, persisted no_rating, one run, no edit/rerun controls |
| T0-333 | `rating.stack.cjs:70` — genuine failed rated run, transient reference/busy card, actual Retry POST 202, two runs sharing rating_id and n_runs, successful report |
| T0-334 | `rating.stack.cjs:78` — fresh user's real cap override, API-generated held auto-start/reset copy and zero runs, lifted cap, manual Start POST /runs 202 and one successful report |
| T0-335 | `journeys.stack.cjs:32` — upload/report, list/report, confirmed actual DELETE, empty sessions after reload and API 404 |
| T0-336 | `journeys.stack.cjs:49` — account Settings, actual usage remaining/cap, account removal, no API tools, return to sessions |
| T0-337 | `journeys.stack.cjs:63` — login footer popup, sample report and opened transcript, no API requests across either tab |
| Additional R4 failure | `journeys.stack.cjs:82` — actual `[fail:no_speech]` user-file failure, failed detail, no retry, no evaluation runs |

The old unit journey's exact `20 of 20 left today` was a fake-backend default. The real API defines `eval_cap_day=10` (`api/src/onolys_api/config.py`). The migrated Settings journey checks zero used and displayed remaining/cap against real `GET /usage`; it does not change product limits. The original upload/picker error collectors now begin after real signup/OOB verification: the Auth SDK's action-code flow produces a `400 POST ...accounts:resetPassword` probe in the emulator; upload and picker assertions retain an empty error collection for their actual interaction scope.

The original unit journeys manually advanced the pipeline through intermediate copy. Per parent direction, these browser workflows preserve actual final and error semantics without forcing the fast Engine's coding banner into every journey. Intermediate text maps to existing `web/tests/features/session/SessionPage.test.tsx` cases: **attaches to the status doc and follows it while loading session metadata** (checking/transcribing), **shows run sub-labels, the stay-or-leave copy and elapsed time, then links the report** (coding/tips and final routing), **does not poll GET /sessions/{id} while a session runs** (coding/tips stability), and **renders no card and no #rating-globals-* with the flag off** (default card absence). Task 6's upcoming R4 visual processing proof supplies the browser visibility evidence. The default migrated journey additionally observes the real transcribing window.

## Real-stack seams and fixtures

`stack-helpers.cjs` adds reusable actual upload, clinician confirmation, report assertions, authenticated API observation and local Firestore REST access. Credentials are taken only from this page's real API request, held in a WeakMap, and never printed or written. Firebase accounts and verification still use the existing actual signup/API-issued OOB action/app UI helper.

`E2E_RATING=1` adds only `rating.stack.cjs` to a dedicated native Playwright project and `dev:local` server at localhost:5174 with the existing `VITE_RATING_ENABLED=true` build switch. It adds that origin to local API CORS. Ordinary dev and CSP stack builds retain rating off. The e2e project explicitly excludes rating specs; CSP uses its exact existing matcher. This remains under Task 5's temporary `E2E_STACK=1` migration selection until the final Task 6 consolidation.

There is no existing transient provider marker. `session-fixtures.cjs` first obtains a real failed session and failed run through actual upload/transcription/clinician/rating and `[fail:code]` Engine failure. Official local Firestore REST patches only that observed test session's error to upstream_unavailable/transient, its status error mirror/retries, the failed run's error, and its marker-bearing title to a normal title. Original transcript, run snapshot, rating record, accounting, state, pipeline steps, and timestamps stay real. The app then drives its genuine countdown/Retry. Source routes confirm Retry posts **`/sessions/{id}/retry`**, not `/runs`; the test asserts that actual 202 and reads actual `/runs` to prove the new run uses the prior rating and n_runs. No retry interception or manual backend state machine.

The cap fixture patches only `users/{uid}.limits.eval.day` on the current fresh user's observed uid, before completing the gates, then raises the cap and reloads to refresh actual usage before Start. The API reserves the run and creates its held/started states itself.

## Execution evidence

Test first: before migration, `E2E_STACK=1 npm run e2e -- --list 'session-flow.stack.cjs|journeys.stack.cjs|rating.stack.cjs'` exited 1 with **No tests found**. After implementation, listing selected all five original browser cases and all nine journey ports. A further no-speech case is additional coverage, not a replacement row.

Initial runtime evidence is preserved at `/tmp/onolys-web-task6-sessions-51mvfwma/`: 7 passed, 5 failed, 2 interrupted. It exposed stale fake quota copy, signup-scoped Auth probe noise, and a final-rating request-event wait that missed a final submission despite the real rating being stored. Corrected the first two assertion scopes and replaced the rating event wait with polling actual GET /rating for its persisted final rating_id. The last two rating cases were interrupted with SIGINT to the owned Playwright PID after identifying the shared waiting issue; native teardown released all six ports. This initial run is not claimed green.

Final browser command, from the worktree root:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 E2E_STACK=1 E2E_RATING=1 \
  bash -c 'TASK_EVIDENCE=/tmp/onolys-web-task6-sessions-uldra3q0; cd web;
    /usr/bin/time -o "$TASK_EVIDENCE/run.time" npm run e2e -- \
      --config "$TASK_EVIDENCE/playwright.config.cjs" --trace off \
      "session-flow.stack.cjs|journeys.stack.cjs|rating.stack.cjs|smoke.stack.cjs|csp.stack.cjs" \
      > "$TASK_EVIDENCE/run.log" 2>&1'
```

The temporary wrapper imports the repository's config and overrides only reporter/output destinations and the installed `/usr/bin/google-chrome` executable. Tests, helpers, Playwright native webServers, combined API/emulators, two CI workers, zero retries, and all timeouts come from the repository. No Kane CLI, provider call, copied spec, dependency/browser installation, new branch/worktree, or overwritten previous result.

| Check | Actual result |
|---|---|
| Final native Playwright: migrated sessions/journeys + existing smoke/CSP | **17 passed**, 0 failed/skipped/flaky; zero runner errors |
| Runtime | **143.287315 s** runner / **144.20 s** shell wall |
| Own migrated discovery | **15 cases / 3 files**: original 5 browser + 9 unit journey ports + 1 extra no-speech |
| Original five browser titles/tags | Exact equality; only obsolete describe wording mapped above |
| Real transcription | Default browser journey observed `Transcribing the recording.` before real speaker confirmation |
| Final rating and No rating | Actual stored final revision/run association, one report version/run, no edit/rerun UI; final mutation refused with actual 409 `rating_final` |
| Real retry | Both default/rating cases: actual Retry POST 202, two runs, same rating_id and n_runs, second run done |
| Actual quota | API-generated held/reset copy with zero runs; lifted fresh-user cap then manual POST /runs 202 and one report |
| User-file failure | Actual `[fail:no_speech]` failed transcription, user_file kind, no retry/run |
| Existing CSP proof | Zero unexpected violations through actual pipeline/sample; deliberate positive control detected |
| `npm run typecheck` | Exit 0 |
| `npm run lint` | Exit 0 |
| Targeted ESLint on the six changed/new config/helper/spec files | Exit 0 after final helper edits |
| `npm run build -- --outDir /tmp/onolys-web-task6-sessions-build --emptyOutDir` | Exit 0; default production build |
| `npm run check:api` | Exit 0 |
| `git diff --exit-code e23efd43 -- web/src/api/schema.d.ts web/src/api/report.d.ts` | Exit 0 |
| `git diff --check` | Exit 0 |
| Native teardown :8000/:8080/:9099/:5173/:4173/:5174 | No listeners; permanent release reported before any next worker starts |

Final evidence directory `/tmp/onolys-web-task6-sessions-uldra3q0/` contains `playwright.config.cjs`, `run.log`, `run.time`, `results.json`, `results/`, `list.txt`, `reconciliation.json`, and empty `ports-after.txt`. JSON start: `2026-11-29T02:37:08.735Z`; SHA-256: `5fc00e0fc5fef70de4912dcfcea9e422578bdb063fbd1d8f266e893de1c25804`. Known Vite loader/theme-init/chunk and Node color warnings remain. No broader unit rerun is warranted for this browser-only batch.

## Handoff

Done: the original five session browser cases, all nine cross-page unit journey ports, an additional actual user-file failure, shared helpers, isolated rating-on project, and smoke/CSP helper regressions. Parent may now reconcile T0-E015–E019 and T0-329–337 using this artifact. Voice/mobile/visual ports, the final single stack selection, Task 7 aggregate CI, and later Task 8 deletion of the retained unit journeys remain parent-owned. Enable `E2E_RATING=1` when listing/running this temporary rating project. No owner-only step, additional product change, or new design decision is required for this batch. Ports were released permanently; this worker starts no further browser/emulator process.
