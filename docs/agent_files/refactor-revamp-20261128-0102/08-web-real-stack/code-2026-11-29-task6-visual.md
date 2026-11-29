---
status: done
summary: All 50 original light/dark visual and accessibility cases ported to the real stack, with task-owned screenshots, axe outputs and native signed-upload holds.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 visual and accessibility batch

Branch: `refactor/revamp`. Started at `255ff418`; independent mobile/CSP and emulator-action work committed during this batch. Only the visual spec rename/content and this artifact belong to this commit. Shared config, helpers, TASKS and T0 ledger remain orchestrator-owned.

## Coverage and behavior

`web/tests/e2e/visual.spec.cjs` becomes `visual.stack.cjs`. All **50 original expanded runtime names** match T0 exactly: **T0-E042–T0-E091**, 25 cases per light/dark scheme. The final effective result is **50 passed**, with zero skipped/flaky cases: the first complete 50-case run and a final focused rerun of the ten cases affected by readiness improvements are reconciled below. This is not a claim that one complete final run passed; the orchestrator owns the integrated final-default run.

UI signup, actual API-issued verification actions, the Auth emulator and the app's verification screen come from `stack-helpers.cjs`. Sessions upload to the real local blob handler and traverse the real combined pipeline, Firestore status listener and report API. The failure title is the actual `[fail:no_speech]` hook. Screens retain the public routes, transcript dialog, unverified account, chooser, empty/populated sessions list with status badge, upload, interview picker/voice, session progress/no early deletion, speaker gate, actual user-file failure, final report, delete confirmation, Settings and open account menu.

The mock XHR patch and `window.__releaseUpload` are gone. Native `page.route` holds only a **PUT** to signed `http://127.0.0.1:8000/v1/_fake_blob/*`, checks its signature parameter, then continues the original request and verifies its real successful response. No server response is fabricated. This stabilizes the upload screenshot and the reduced-motion spinner control; the processing case then explicitly awaits actual `Transcribing the recording.` and the real speaker-choice gate. Upload/background/waiting hints, current-step status/spinner, overall progress, percent and elapsed controls all remain asserted. The ordinary 15-second STT poll supplies the background window; no provider setting or timer changed.

All original color-scheme, color-contrast/critical axe and zero-unexpected-CSP gates remain. The existing waiver map stays empty. The phone screenshots retain their 390px layout checks and transcript-dialog axe gate, and now also verify dialog Escape/focus return, dialog layout, scheme and CSP. Every screenshot and filtered axe result is attached to its native test output; this avoids writing to or overwriting the user's shared screenshot/results directories. Screenshots are evidence only, without a pixel baseline.

## Executed evidence

Test first: `CI=1 E2E_STACK=1 npm run e2e -- --list visual.stack.cjs` initially exited 1 (`No tests found`); after the port native discovery lists **50 cases / 1 file** with unchanged original names. No browser/emulator was started until the orchestrator explicitly transferred all six reserved ports after mobile/CSP teardown.

The first native run exposed two readiness failures: Radix hides background landmarks from the accessibility tree while its delete dialog is open, so `getByRole("main")` did not resolve. Checking the actual `main` DOM element's visibility fixes that wait while retaining the dialog assertions. Screenshot inspection also found the invalid-reset-action shot could show `Checking your link…`; it now awaits `Reset link expired`. The empty sessions list explicitly awaits its settled call to action. Held PUT releases now await actual success, and the background screenshot explicitly awaits transcription. These affect exactly ten cases across the two schemes; the orchestrator requested that focused rerun rather than another complete visual sweep.

Both runs used the repository-native Playwright config, real servers (`api/scripts/dev.sh`, stack Vite and stack build/preview), **two CI workers**, zero retries and existing timeouts. Task-owned temporary wrappers change only output/report destinations and the executable to installed `/usr/bin/google-chrome`. No Kane CLI, dependency/browser installation, fake backend, new axe waiver, app-source/API/schema change, cloud/provider access, push, PR, tag or deployment.

First command from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 E2E_STACK=1 \
  /usr/bin/time -o /tmp/onolys-web-task6-visual-ehcp48jf/run.time \
  npm run e2e -- --config /tmp/onolys-web-task6-visual-ehcp48jf/playwright.config.cjs \
  --project=csp visual.stack.cjs --trace off \
  > /tmp/onolys-web-task6-visual-ehcp48jf/run.log 2>&1
```

Final affected-case command uses the same environment and wrapper settings, with destinations under `/tmp/onolys-web-task6-visual-final-ak_hij1a/`:

```sh
npm run e2e -- --config /tmp/onolys-web-task6-visual-final-ak_hij1a/playwright.config.cjs \
  --project=csp visual.stack.cjs \
  --grep 'auth-action:|sessions-list:|session-delete-dialog:|processing screen:' --trace off
```

| Check | Actual result |
|---|---|
| First complete visual run | 48 passed, 2 readiness failures; 0 skipped/flaky; **171.640129 s runner / 172.48 s wall** |
| Final ten affected cases | **10 passed**, 0 failed/skipped/flaky; **65.714939 s runner / 66.68 s wall** |
| Effective original-case reconciliation | Exact T0 names; **50/50 passed**, 56 effective screenshots and **56 axe scans with zero gated violations** |
| CSP | Every effective case asserts zero unexpected violations, including newly covered motion/mobile contexts |
| Upload/processing | Real signed PUT succeeds after release; actual transcription and waiting state; all progress controls pass in both schemes |
| Reduced motion | The held real upload's same spinner changes from computed animation `none` to `spin` |
| `npm run typecheck` and `npm run lint` | Exit 0 before readiness refinements; final targeted ESLint on `visual.stack.cjs` also exit 0 |
| Generated contracts | `git diff --exit-code 255ff418 -- web/src/api/schema.d.ts web/src/api/report.d.ts` exits 0 |
| `git diff --check` | Exit 0 |
| Native teardown :8000/:8080/:9099/:5173/:4173/:5174 | No listeners; permanently released to orchestrator immediately after final verification |

First evidence: `/tmp/onolys-web-task6-visual-ehcp48jf/` contains wrapper, logs/timing, JSON, original names and screenshots/attachments. JSON start `2026-11-29T02:49:27.575Z`; SHA-256 `c2d6abb039e674a5bd875a06b9b53aa5fed2f687ff63491cd18b7c00baee7d57`.

Final evidence: `/tmp/onolys-web-task6-visual-final-ak_hij1a/` contains wrapper, logs/timing, JSON, final screenshots/attachments, `reconciliation.json`, effective filtered `axe.json`, `shots.json`, and empty `ports-after.txt`. JSON start `2026-11-29T02:52:40.881Z`; SHA-256 `2e2f513441d38cb4c159330a4a17f9107938e6ca556ed7ac2885b163e3cb3fb8`. Reconciliation takes final results for the ten affected cases and first-run results for the other 40, proving every original name and effective outcome. Known Vite loader/theme-init/chunk and Node color warnings remain. The expected `[fail:no_speech]` backend event is part of the failure-screen proof.

## Handoff

This visual-only batch is done; no more browsers/emulators will be started by this worker. Parent owns T0-E042–E091 reconciliation, final stack-default/config/helper consolidation, the full integrated run and Task 7 aggregate CI budget. The 172.48-second complete visual-only wall time is a local component measurement, not a complete hosted-job budget. Parent retains the owner visual glance at evidence; there is no new product or design decision.
