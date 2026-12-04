# Playwright regression suite

Run real-browser journeys against the local API, Firestore and Auth emulators. Each test signs up a fresh user through the app. Verification journeys read real out-of-band codes through the Auth emulator REST API and follow `/auth/action` links. Invalid password-reset action pages run in the browser too. Successful password reset, Google sign-in and cross-tab sign-out remain unit coverage.

## Prerequisites and commands

Install Node 22+, Java 21, Python 3.12, uv, ffmpeg, and the Firebase CLI at the [repository pin](../../../../.github/firebase-tools-version). The [local setup guide](../../../../docs/onolys/testing/local-setup.md#prerequisites) shows the install command. From the repository root, install dependencies and the pinned Playwright browser.

```sh
npm --prefix onolys/web ci
uv sync --frozen --package onolys-api
(cd onolys/web && npx playwright install --with-deps chromium)
```

Keep the API port 8000, Firestore port 8080 and Auth port 9099 free. The default and smoke suites also use Vite on 5173 and CSP preview on 4173. The separate analytics suite uses CSP preview on 4174. Playwright owns the API and web server lifecycles. Stop any manually started local stack first. Open app URLs as `localhost` because the API CORS configuration expects it.

Run from the repository root.

```sh
npm --prefix onolys/web run e2e
CI=1 npm --prefix onolys/web run e2e
CI=1 npm --prefix onolys/web run e2e -- --config tests/e2e/playwright.smoke.config.cjs --trace off
npm --prefix onolys/web run e2e -- --config tests/e2e/playwright.analytics.config.cjs
npm --prefix onolys/web run e2e -- login --project=e2e
npm --prefix onolys/web run e2e -- --headed
```

The default suite has 104 cases. The PR subset selects 13 `@smoke` cases, including the signed-in mobile layout journey. The separate analytics configuration has two cases. All configurations use zero retries and fresh browser contexts and emulator users. `CI=1` uses three workers for the default and analytics configurations and two for smoke. Local runs use four workers.

For interactive app development, use two terminals from the repository root.

```sh
# Terminal 1
bash onolys/api/scripts/dev.sh
```

```sh
# Terminal 2
npm --prefix onolys/web run dev:local -- --port 5173 --strictPort
```

`dev:local` reads the committed `.env.stack` with public dummy Firebase identifiers and loopback endpoints. The real API runs combined mode with local storage, an in-process queue and stub providers. Browser journeys exercise upload, speaker confirmation, `report_ready`, report dialogs, sample reports and voice interviews. Transient visual states use Playwright request interception to hold one response.

## Projects and evidence

| Project | App | Specs |
|---|---|---|
| `e2e` | Vite on 5173 without CSP | The `.spec.cjs` files outside the CSP project |
| `csp` | Stack build and preview on 4173 | `csp.spec.cjs`, `visual.spec.cjs`, `shell-csp.spec.cjs` and `interview.spec.cjs` |
| `analytics` (separate configuration) | Chromium against a stack build and CSP preview on 4174 | `analytics.e2e.cjs` |

The CSP project builds into `onolys/web/node_modules/.cache/csp-stack-preview`. Vite preview serves the `onolys/web/firebase.json` hosting policy plus loopback connections to API 8000, Firestore 8080 and Auth 9099, the local voice WebSocket on 8000, and the Auth emulator frame source. The development server has no CSP. `shell-csp.spec.cjs` checks shell and dialog behavior under the same preview policy. The voice scenario runs against this preview policy too. CSP tests assert zero unexpected browser violations and retain a deliberate violation as a positive control.

The `e2e` and `csp` servers clear the measurement ID. Existing smoke and CSP cases check that the tag, banner, analytics cookies and analytics requests are absent. The `analytics` project uses `G-E2EONLY` and intercepts the Google tag and collection endpoints. Its cases check that consent survives reload, Settings can restore and revoke collection, and a real report sends a route template with only the allowed campaign parameters. Both check for CSP violations. [Analytics configuration](playwright.analytics.config.cjs) · [Analytics cases](analytics.e2e.cjs)

`visual.spec.cjs` captures light/dark and mobile screenshots and runs axe checks for color contrast and critical violations. The full suite produces 56 visual screenshots and 56 gated axe scans. Screenshots are review evidence with no pixel baseline or waiver list. Review the images separately from the automated pass result.

Default per-test output goes to `onolys/web/tests/e2e/test-results/`. Visual screenshots attach to each test report and live in that test’s `shots/` subdirectory. `E2E_SHOTS=1` also enables optional spec screenshots. Keep independent runs in separate output/report locations and preserve their screenshots. Keep logs outside the Vite source tree or inside `test-results/` to avoid reloads during tests.

Fixtures live in `fixtures/` and include `ten-min.mp3`, `one-min.wav` and `notaudio.txt`. Tests use in-app navigation after login so the real Firebase session persists.

## CI

PRs affecting the app run the smoke subset in `prod-web-e2e` with `E2E_SHOTS=1`. Download `web-e2e-results` on the workflow run to see screenshots of sign-in, Settings, sample and synthetic session reports, and the coded transcript dialog at phone width. The runner uses Firebase emulators and provider stubs. Other CI events run the complete suite. Nightly also runs the full suite with `E2E_BROWSER=firefox` and `E2E_BROWSER=webkit` after installing the matching pinned browsers and dependencies. Firefox uses mobile viewport and touch checks with `isMobile` disabled. Clipboard permission grants apply only to Chromium. Other engines use the Copy button user activation.

The separate analytics configuration runs in the `web-analytics` job of the nightly workflow. That workflow runs on a schedule and supports manual dispatch. [Nightly workflow](../../../../.github/workflows/prod-nightly.yml)
