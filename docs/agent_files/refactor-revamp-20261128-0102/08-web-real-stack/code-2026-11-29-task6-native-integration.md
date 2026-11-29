---
status: done
summary: Native-default real-stack browser migration passes 104 full and 11 smoke cases, with exact original-case mapping and clean CSP/axe evidence.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 native integration

Branch `refactor/revamp`, existing worktree, started from `f334c7d2`. Independent CI-only commit `d071f2ac` landed during the run. This commit owns final browser configuration/helper/spec normalization, this artifact, Task 6 status and its T0 mapping. No product/mock source, dependency, API contract, CI workflow, provider/cloud, branch/worktree, PR/push/tag or deployment changes.

## Result and final behavior

The ordinary CJS entry point `npm run e2e` now discovers **104 cases / 12 files**. Before this change the unflagged command failed with `No tests found` (0 cases); native discovery is the regression check. Temporary `E2E_STACK`/`E2E_RATING` selection and all `*.stack.cjs` filenames are gone. Regular specs use stack Vite :5173, CSP/visual specs use stack build/preview :4173, and four rating-on journeys always run in their dedicated project/server on :5174. All share `api/scripts/dev.sh` on :8000 with local Auth/Firestore and CORS for all three browser origins. Explicit VITE rating flags isolate both disabled servers from the enabled server. Real-stack graceful teardown is retained; no server is reused.

Full CI uses **three native Playwright workers**, authorized as a bounded setting after the prior two-worker visual-only run took 172.48 s. Local non-CI remains four. Smoke uses the same servers/projects and `@smoke` selection, capped at **two CI workers**. No job splitting, test removal/skip, retry, timeout increase, shared account, waiver or weakened assertion was introduced.

`helpers.cjs` now owns UI signup, unique `emailFor`, real API-issued Auth emulator OOB verification (including the sibling action tab/next-destination behavior), and the real authenticated API/local vendor Firestore seams. `signUp` and `confirmVerified` remain available. The obsolete account-admin verification implementation, `stack-helpers.cjs` wrapper, stale mock-mode comments and unused `expectStrictPolicy` header check are removed. Existing screenshot paths/callers remain intact. Removing the unused header helper also exposed a dead `expect` import in lint; only that import was removed after the full run and before the smoke run. Browser behavior was unchanged.

## Preserved coverage

All **91 original browser cases** map to their actual final homes in the [T0 ledger](code-2026-11-29-task1-t0-ledger.md). Machine reconciliation matched every original leaf title (and scheme where needed); the previously documented CSP E038 title deliberately says browser enforcement rather than header inspection. It retains the enforcement assertion and positive control. Prior scoped artifacts remain the behavior explanations: [auth](code-2026-11-29-task6-auth-signed-out.md), [sessions/journeys](code-2026-11-29-task6-session-journeys.md), [voice](code-2026-11-29-task6-voice.md), [mobile/CSP](code-2026-11-29-task6-mobile-csp.md), [visual](code-2026-11-29-task6-visual.md).

The **nine former unit journeys** T0-329–337 have proven homes in `journeys.spec.cjs` and the isolated `rating.spec.cjs`; their fake-backed unit file is deliberately left for Task 8 deletion. Counts reconcile as **91 + 9 journeys + 1 no-speech + 1 voice + 2 Task 5 signup/CSP proofs = 104**. Ledger is **559 checked / 23 open / 582 original rows**. Remaining config 10, fake-relay 10 and render-helper 3 rows belong to Task 8.

Fast intermediate-state copy retains its explicit SessionPage unit coverage and the visual processing browser proofs documented in the session artifact. No new fake state machine or product seam was introduced here.

## Executed evidence

Native commands from `web/`, each launched against its own clean stack:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 \
  /usr/bin/time -f '%e seconds wall' -o /tmp/onolys-web-task6-native-bv7t5j40/full/run.time \
  npm run e2e -- --config /tmp/onolys-web-task6-native-bv7t5j40/full/playwright.config.cjs \
  > /tmp/onolys-web-task6-native-bv7t5j40/full/run.log 2>&1

PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 \
  /usr/bin/time -f '%e seconds wall' -o /tmp/onolys-web-task6-native-bv7t5j40/smoke/run.time \
  npm run e2e -- --config /tmp/onolys-web-task6-native-bv7t5j40/smoke/playwright.config.cjs \
  > /tmp/onolys-web-task6-native-bv7t5j40/smoke/run.log 2>&1
```

Temporary wrappers import the final repo configs and change only reporters/output destinations and browser executable to installed `/usr/bin/google-chrome`. They preserve native servers, workers, projects, timeouts and zero retries. The full command ran with the exact final executable behavior; smoke then ran after removal of one unused import. No Kane CLI or external browser harness was used. Earlier ignored evidence was not overwritten.

| Check | Actual result |
|---|---|
| Full native stack, three CI workers | **104 passed**, 0 failed/skipped/flaky, 0 runner errors |
| Full timing | **240.059365 s runner / 240.91 s shell wall**, under five minutes |
| Independent smoke, two CI workers | **11 passed**, 0 failed/skipped/flaky, 0 runner errors |
| Smoke timing | **53.069229 s runner / 53.96 s shell wall**, under five minutes |
| CSP | Zero unexpected violations in every CSP/visual assertion; deliberate positive control still detected |
| Axe | **56 scans**, zero color-contrast or critical violations, no waivers |
| Screenshots | **56 visual PNG attachments**, retained under full native test outputs |
| Final lint / typecheck | `npm run lint` and `npm run typecheck`, exit 0 |
| Stack build | Real full and smoke startup each ran `npm run build -- --mode stack ...` successfully |
| Generated contracts | `git diff --exit-code f334c7d2 -- web/src/api/schema.d.ts web/src/api/report.d.ts`, exit 0 |
| Owned-path whitespace | `git diff --check -- 'web/tests/e2e/*.cjs'` plus the three owned Task 6 documents, exit 0 |
| Teardown | All six ports :8000/:8080/:9099/:5173/:4173/:5174 free after each run |

Timing includes native Playwright stack startup, Firebase emulators, Vite development servers, stack build/preview, browser execution and graceful teardown. It excludes hosted checkout/setup/install/upload steps, so this is **local CI-shaped evidence, not a hosted-job-duration or hosted-green claim**. No entire unit suite was rerun for this test-harness-only normalization.

Evidence root: `/tmp/onolys-web-task6-native-bv7t5j40/`. Each lane retains its wrapper, `run.log`, `run.time`, `results.json`, per-test outputs, `case-inventory.json`, and empty `ports-after.txt`. Root `reconciliation.json` provides actual per-ID source line mapping, stats and evidence counts; `lint.log`/`typecheck.log` hold final check outputs. Full JSON start `2026-11-29T02:56:27.587Z`, SHA-256 `7b720358fad5999c7ca88097f3a568426c38bcc5fa2d5783624e3d83e89a5eaa`. Smoke JSON start `2026-11-29T03:00:35.227Z`, SHA-256 `c3edb2b4c8facb2f9c3116b99b3642e73c63a9e4ee70828f12b989d396ff920c`. Known Vite loader/theme-init/chunk and Node color warnings remain; intentional failure fixtures produce expected API failure events.

## Handoff

Task 6 is locally done. All six ports were permanently released immediately after the separate smoke run, with no later server/browser/emulator restart. Parent continues Task 7 hosted validation and Tasks 8–11. Owner-only: glance at final visual screenshots during Task 11; no screenshot baseline exists. Full 08 acceptance and hosted CI remain unclaimed.
