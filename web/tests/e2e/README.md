# tests/e2e: Playwright regression suite (web/, main app)

Real-browser checks only. Behaviour already covered by vitest (auth pages, /auth/action, flows) is not repeated here. Specs assert the CORRECT behaviour. Titles tagged `@smoke` form the PR subset.

## Run on the local API stack

From `web/`, run `npm run e2e`. The config starts the API, Firestore and Auth emulators, and stack-mode web servers. It requires firebase-tools, Java 21, Python/uv and ffmpeg on PATH. Leave the stack ports free before starting. Each spec signs up its own fresh user through the app; `verifyEmail()` in `helpers.cjs` follows the verification link out of band through the emulator's REST API.

`@playwright/test` is a web devDependency (pinned to the preinstalled 1.65.1). Chromium is preinstalled on this machine; do not run `playwright install` here (CI does). The config starts `npm run dev:local` on :5173 itself
(with exclusive ports). Tests are independent and `fullyParallel`. CI runs them in the `web-e2e` job (`CI=1`: 3 workers, no retries, `github` reporter). Single spec: `npm run e2e -- login`.

## Projects

- `e2e` (stack mode on :5173, no CSP): every spec except the two below.
- `csp` (`E2E_CSP_PORT`, default :4173): `csp.spec.cjs` (zero CSP violations) and `visual.spec.cjs` (light/dark screenshots to `test-results/shots/{light,dark}-*.png` + axe color-contrast/critical gate). Its webServer builds `--mode stack` into `node_modules/.cache/csp-stack-preview` and runs `vite preview`, which serves the `firebase.json` CSP with loopback API/emulator connections (`preview.headers` in `vite.config.ts`). Run one: `npm run e2e -- csp.spec --project=csp`. Waived axe screens go in `TODO` in `visual.spec.cjs`.

## Notes

- Open the app as `localhost`, not `127.0.0.1` (api CORS).
- Specs navigate in-app (`spa()` helper) after login. Session state persists in the API and Firestore emulator across reloads.
- Not covered here: `/auth/action` oobCodes, cross-tab sign-out and Google sign-in (the unit suite covers the auth pages on the same emulator).
- Do not write logs/artifacts under `web/` outside `tests/e2e/test-results/` (vite full-reloads the page on file changes,
  which restarts the app mid-test). Screenshots are off by default; `E2E_SHOTS=1` writes `test-results/shots/spec-*.png` (gitignored).
- Specs: signed-out (nav/guards by auth phase, back/reload), login (logout+back, `?next=`), signup (double submit, unverified phase), mobile (iPhone 13 horizontal scroll), session-flow (file precheck, double Start, unmount autosave, missing session, clipboard, interview page).
- Fixtures: `fixtures/ten-min.mp3` (10:30 sine), `one-min.wav`, `notaudio.txt`.

## CI tiers

PRs use `npm run e2e -- --config tests/e2e/playwright.smoke.config.cjs`: the nine `@smoke` Chromium cases, including production CSP, focus, native dialog and auth/upload sentinels. Both servers start intentionally because the CSP sentinel needs the built app. Main candidates and nightly retain the complete suite. Nightly also runs the full suite with `E2E_BROWSER=firefox` and `E2E_BROWSER=webkit`; those jobs install their pinned Playwright browsers and system dependencies. Firefox retains the mobile viewport/touch checks with `isMobile: false`, since that browser does not support Playwright's mobile emulation flag. Clipboard permission grants apply only to Chromium; other engines use the Copy button's user activation.
