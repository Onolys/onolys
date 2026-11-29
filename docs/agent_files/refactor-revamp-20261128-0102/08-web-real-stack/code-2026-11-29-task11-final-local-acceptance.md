# 08 Task 11 — Final local acceptance

Existing branch `refactor/revamp` and linked worktree. Final tested source `e932895929f968a989528d30ee32b37604104d8a`. This checkpoint changes only README/evidence/status documents after the measured runs. It makes no hosted CI or owner visual-approval claim.

## Measured final-tree gates

| Gate | Actual result | Time |
|---|---|---|
| `WEB_TEST_COVERAGE=1 npm test` | 60 files, 891 cases passed, zero failures/skips | 54.14 s Vitest, 57.47 s shell |
| `npm run typecheck` | exit 0 | 7.14 s shell |
| `npm run lint` | exit 0 | 7.97 s shell |
| `npm run build` | exit 0 | 8.38 s shell |
| `npm run check:api` | exit 0, generated declarations unchanged | 1.81 s shell |
| Native full `npm run e2e`, CI workers 3 | 104 passed, zero failed/skipped/flaky, zero runner errors, one attempt each | 240.293824 s runner, 241.16 s shell |
| Independent native smoke, CI workers 2 | 11 passed, zero failed/skipped/flaky, zero runner errors, one attempt each | 49.713637 s runner, 50.53 s shell |
| `/root/.local/bin/actionlint` | exit 0, no diagnostics | local check |
| `uv run --no-sync --package onolys-engine pytest scripts/ci/test_required_gate.py -q` | 8 passed | 0.03 s pytest |

All browser runs use zero retries. Full projects contain **44 e2e, 56 CSP and 4 rating cases**. The full run has **56 axe attachments with zero color-contrast/critical violations**, **56 existing PNG screenshot attachments**, and no axe waivers. All CSP assertions pass with zero unexpected violations, including the corrected voice case. Both deliberate CSP enforcement controls still detect their intentional inline-style violation.

The real voice attachment confirms one authenticated WebSocket, 1,000,320 audio bytes sent and 7,200 received, a 31.214-second call, linked recorded session and interview usage increasing from 0 to 1 without changing eval usage. The same existing case passes under built CSP in 34.1 seconds.

Coverage remains statements **95.30% (2356/2472)**, branches **88.32% (1627/1842)**, functions **93.99% (626/666)** and lines **97.16% (2053/2113)**. The unit lane has no unexpected MSW, stderr, unhandled or React act diagnostics. Existing Vite native-loader, classic theme-script and chunk-size notices, Node color warnings and the existing pytest fixture-scope deprecation remain. Intentional failure journeys emit their expected API failure events.

## Acceptance accounting

- Every **582/582** original T0 ledger row is checked, with an actual stateless/browser home or an explicit deletion reason and API owner. Final unit count is the preceding 910 minus ten obsolete relay cases and nine browser-migrated unit journeys, giving **891**. The 104 browser cases retain all 91 original browser cases and the migrated journeys.
- The retirement grep across tracked `web`, `.github` and `scripts`, excluding the lockfile, returns zero matches. The named-database and email-rate-limit greps return zero in web. The pinned common package also has zero email-rate-limit matches. All required deleted paths are absent.
- `schema.d.ts` and `report.d.ts` are byte-identical to `b025c7ac`. SHA-256 values are `87508f3dae703cf56b6e65536ab5c7f19e4cd9e18c8c5027f10941223071f50e` and `850ad577f678c2054c6b1ef7a486cc1d6e17a34804f895c9f5c239a930466b52` respectively.
- No production `className`, `style` or CSS-import diff exists after 06 at `b025c7ac`. Production `web/firebase.json` is unchanged. `.env.stack` endpoints are loopback, `.env.example` emulator fields are blank and `dev:live` is unchanged by direct inspection.
- The [default-stack browser walkthrough](code-2026-11-29-tasks9-10-local-defaults.md) used one real `dev.sh` and `dev:local` pair with `CORS_ORIGINS` and `APP_BASE_URL` unset. It verified UI signup, actual Auth-emulator OOB verification, upload, clinician confirmation, API status `report_ready`, report, `/sample` and its transcript dialog with zero page errors. It took 23.426 s in the browser and 29.67 s including startup and teardown.
- All six stack ports 8000, 8080, 9099, 5173, 4173 and 5174 are free after each browser lane. They were permanently released after final smoke. No subsequent browser, emulator or server start occurred.

## Native reproduction and evidence

Environment used Node **22.23.4**, Java **21.0.13.1**, existing Firebase CLI **15.37.0**, uv and ffmpeg. The pinned Playwright Chromium download is absent on this machine, so temporary native config wrappers select installed `/usr/bin/google-chrome` and isolated evidence destinations. They import the exact repository full/smoke configs. Automated identity checks preserve native servers, projects, selection, timeouts, workers and retries. SHA-256 checks prove all **17** copied spec/helper `.cjs` files are byte-identical to the tested source. Fixtures are symlinked. Existing ignored repository results and screenshots remain untouched.

Commands from repository root used the established tool PATH and Java location. The unit/static script changes directory to `web` for the npm commands in the table.

```sh
export PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
CI=1 npm --prefix web run e2e -- --config /tmp/onolys-web-final-7q_26jig/full/playwright.config.cjs --trace off
CI=1 npm --prefix web run e2e -- --config /tmp/onolys-web-final-7q_26jig/smoke/playwright.config.cjs --trace off
```

Independent evidence root `/tmp/onolys-web-final-7q_26jig/` contains `run-static.sh`, unit/static logs and times, final actionlint/required-gate logs, `static-acceptance-final.json`, `native-config-verification.json` and `final-browser-summary.json`. Each browser lane has its wrapper, source manifest, case inventory, JSON result, run log, shell timing, per-test output and empty `ports-after.txt`. Full screenshots are attached in each visual test's `results/.../shots/` directory. `manual/` retains the default local walkthrough, report/sample screenshots and preflight green. `focused/` retains both expected red proofs. Only this task's generated untracked Firebase debug logs were archived into its evidence directories.

Full JSON starts **2026-11-29T03:12:38.300Z**, SHA-256 **5821f9126d6c5301cc58fba56e93a62b084529a0c77aeb0497fa90dcbc8602ca**. Smoke JSON starts **2026-11-29T03:16:55.005Z**, SHA-256 **fdaff000bca6a7bf95da3f12d67e0d6ab61b3048caa428ce6620447853d3e8d6**. These timings include native stack/browser startup, build/preview, execution and graceful teardown. They exclude hosted checkout/setup/install/upload and are not whole hosted-job budget measurements.

## Review and next scope

[Independent review synthesis](review-2026-11-29-final-local.md) records local PASS after both reproduced corrections. Tasks 9–10 are locally complete and Task 11 passes the local gates. Task 7 hosted execution, hosted whole-job/critical-path timing and cache measurements remain pending. The owner's visual screenshot glance remains pending. Next is **09 infra per environment**, without claiming those pending checks passed.

The existing-branch checkpoint push is separately authorized after this documentation commit, using fetched ancestry verification, an immutable HEAD refspec and independent remote equality verification. Its actual receipt belongs in the ignored current handoff and task evidence. No PR, force push, new branch/worktree, tag, deploy, provider or other cloud operation is authorized.
