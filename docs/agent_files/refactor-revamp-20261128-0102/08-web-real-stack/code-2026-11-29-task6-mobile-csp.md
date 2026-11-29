---
status: done
summary: Eight mobile and four existing CSP browser cases ported to real signup, upload, report and interview-picker data; browser proof exposed and fixed the local Auth iframe policy.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 mobile and CSP batch

Branch `refactor/revamp`, continued in the existing worktree from `141b549e`. This scoped batch renames `mobile.spec.cjs` to `mobile.stack.cjs` and `csp.spec.cjs` to `shell-csp.stack.cjs`; the separate Task 5 `csp.stack.cjs` remains. Shared helpers/config selection, TASKS, T0 ledger, API schemas, and product UI are unchanged. The orchestrator authorized the additional one-line stack-preview CSP fix after the real browser exposed its need.

## Coverage mapping

| Original runtime row | Real-stack home | Preserved coverage |
|---|---|---|
| T0-E007–E011 | `web/tests/e2e/mobile.stack.cjs` public-route loop | All five original signed-out routes, original iPhone viewport/touch configuration, screenshots and no horizontal scroll |
| T0-E012 | `mobile.stack.cjs` header case | Header fits below the original 130px limit |
| T0-E013 | `mobile.stack.cjs` full mobile journey | Real signup/API-issued OOB verification, dashboard/chooser/upload, signed audio upload/transcription/speaker gate, actual report with no comparison/You column, real Settings and actual interview picker; screenshots and no horizontal scroll at each original page |
| T0-E014 | `mobile.stack.cjs` maximum email case | Original email expression and title, real signup and verify-page overflow assertion |
| T0-E038 | `web/tests/e2e/shell-csp.stack.cjs` first case | Zero browser violations before intentional inline-style positive control; listener detects style-src enforcement |
| T0-E039 | `shell-csp.stack.cjs` signed-out shell case | Tab focus rings, privacy and 404; zero browser violations |
| T0-E040 | `shell-csp.stack.cjs` account case | Escape/menu focus return, Settings usage/account and retired-control absence, actual language/voice native selects, real upload/speaker/report, DeleteDialog Escape/focus return; zero violations |
| T0-E041 | `shell-csp.stack.cjs` native mobile transcript case | Same CSP project origin in the manual native context, transcript open/close/focus, pointed utterance highlight/scroll, Escape and focus return; zero violations |

All eight mobile titles and three remaining CSP test titles are identical to the original. Three CSP `@smoke` tags are retained. The obsolete CSP describe label now says stack CSP; E038's title now says the preview **enforces CSP**, matching locked R4. Its old production-header inspection is removed; the browser violation detector and intentional positive control remain intact. Additional zero-violation assertions run before leaving shell/select states.

The fast intermediate mobile `Coding the session` banner maps to the existing `web/tests/features/session/SessionPage.test.tsx:221` test **shows run sub-labels, the stay-or-leave copy and elapsed time, then links the report**. The local Engine can finish between browser frames. As directed, this batch proves the actual final report and does not force that banner in the mobile journey. Task 6's upcoming visual processing proof (T0-E064/E089) supplies held browser processing visibility; this artifact does not claim that separate proof. The original arbitrary interview delay is replaced by the actual GET `/v1/scenarios` response and visible Voice/ready Start interview controls. Mobile screenshot files use Playwright's task-owned output directory.

## Test-first failure and fix

Before renaming, scoped stack discovery selected **0 tests** and exited 1 (`No tests found`). After porting, it selects **12 cases / 2 files**, preserving 8 mobile + 4 CSP and three smoke tags.

The first actual native run is preserved at `/tmp/onolys-web-task6-mobile-csp-yzm6uadl/`: **12 passed / 1 failed** (the 12 migrated cases plus the existing Task 5 CSP proof). The manually created mobile context, now correctly using the CSP project baseURL, exposed a real console and DOM violation: Firebase Auth's emulator iframe at `http://127.0.0.1:9099` was blocked by `frame-src`. The stack preview had allowed that origin only in `connect-src`. The orchestrator authorized adding this exact loopback origin to `frame-src` solely within `mode === "stack"` in `web/vite.config.ts`. Production/default and mock policies are untouched; the detector was not weakened. The same 13-case real group then passed.

## Execution evidence

Final command from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 E2E_STACK=1 E2E_SHOTS=1 \
  /usr/bin/time -o /tmp/onolys-web-task6-mobile-csp-final-eekprv0r/run.time \
  npm run e2e -- \
  --config /tmp/onolys-web-task6-mobile-csp-final-eekprv0r/playwright.config.cjs --trace off \
  'mobile.stack.cjs|shell-csp.stack.cjs|csp.stack.cjs' \
  > /tmp/onolys-web-task6-mobile-csp-final-eekprv0r/run.log 2>&1
```

The temporary wrapper imports the repository config and changes only reporter/output destinations and executable to installed `/usr/bin/google-chrome`. The actual repository specs/helpers, native Playwright webServers, real API/Auth/Firestore, two CI workers, zero retries and repository timeouts are used. No Kane CLI, copied specs, dependency/browser install, fake backend, account-admin verification, cloud, push or deployment action occurred.

| Check | Actual result |
|---|---|
| Final native browser group | **13 passed**, zero failed/skipped/flaky, zero runner errors |
| Runtime | **64.306595 s** runner / **65.24 s** shell wall |
| Original browser reconciliation | **12 original = 12 migrated**, 8 mobile + 4 CSP, all three smoke tags retained; one E038 title adjustment described above |
| CSP browser proof | Zero unexpected violations in all four migrated cases and existing real pipeline/sample proof; intentional inline positive controls detected |
| Mobile screenshots | **13 PNGs**, task-owned output directory |
| `npm run typecheck` | Exit 0 after final CSP change |
| `npm run lint` | Exit 0 after final CSP change |
| Default `npm run build -- --outDir /tmp/onolys-web-task6-mobile-csp-final-build --emptyOutDir` | Exit 0 after final CSP change |
| `npm run check:api` | Exit 0 after final CSP change |
| Generated contracts versus `141b549e` | Unchanged |
| `git diff --check` | Exit 0 |
| Native teardown :8000/:8080/:9099/:5173/:4173/:5174 | No listeners; permanent release reported before another worker starts |

Final evidence directory `/tmp/onolys-web-task6-mobile-csp-final-eekprv0r/` includes wrapper, logs, timing, `results.json`, screenshots/results, discovery list, `reconciliation.json`, and `ports-after.txt` (header only, no listeners). JSON start `2026-11-29T02:47:54.280Z`; SHA-256 `36cea4f4c54cc9f2115d677525cd61f221d5bfaf4f0d9015fe213645e4e6f345`. Known Vite loader/theme-init/chunk and Node color warnings remain. The actual runtime covered Chromium; Firefox-compatible native context options are retained for the later browser matrix.

## Handoff

Done: scoped mobile/CSP port and stack-only local Auth iframe allowance. Parent owns ledger reconciliation for T0-E007–E014 and T0-E038–E041, visual processing/browser-matrix proof, final Task 6 consolidation and later review/acceptance. No owner-only action or product/UI change in this batch. Ports are permanently released; this worker starts no further browser, emulator or server process.
