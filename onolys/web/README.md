# web/ (main app)

React 19 + Vite + TypeScript. From `onolys/web/`, run `npm run dev:local`, `npm run build`, `npm test`, `npm run lint`, `npm run typecheck`, `npm run e2e` (see `tests/e2e/README.md`).

## Layout

```
src/   main.tsx  constants.ts  config.ts
  app/       shell, route table (routes.tsx), error boundaries, query client, createAuthService
  api/       typed client, errors (`errorCodes.ts` is the one place error codes and their copy live), status listeners, schema.d.ts / report.d.ts (generated: `npm run gen:api`)
  features/  one folder per screen: dashboard interview legal rating report session settings speakers upload usage
tests/ mirrors src/ (app/ api/ features/<x>/); helpers/ (setup, renderApp, csp); e2e/ (Playwright)
```

- `constants.ts` holds fixed values (Firestore collection, trusted app hosts, retry/stale/poll numbers) and `ROUTES`, the only place a web URL path is written. `config.ts` alone reads `import.meta.env`.
- Dependency rule — `features/*` import `api/`, `constants.ts`, `config.ts` and `@ds`. `app/` imports features. Product features use the `app/analytics` entry point to send events. Settings imports the consent store for its privacy control. A feature imports another feature through a named export of the owning feature.
- Tests import source with the `@/` alias (`src`). `src/` keeps relative imports.

## Design system and sign-in (`src/design-system`, alias `@ds`)

- Source — `src/design-system/` lives in this repo and is shared with `eval/web` through the `@ds` alias (no npm package, no version bump).
- It owns the theme, tokens, shared components, the account/theme/footer shell pieces and the whole sign-in feature (`@ds/auth`, `@ds/auth/firebase`, `@ds/auth/testing`). This app keeps only `src/app/createAuthService.ts` (wires the email routes into the Firebase service) and `src/api/useApiClient.ts`.
- CSS entry — `src/app/index.css` (cascade layers `theme, base, components, utilities`). Fonts come from `src/design-system/styles/theme.css`. Keep `build.assetsInlineLimit` default so the font stays a `.woff2` file (CSP).
- `/theme-init.js` is not committed. The Vite config (`config/vite.base.ts`, shared with eval/web) copies it from `src/design-system/theme-init.js` into `public/` on every dev, build and test run.

## Local development

Install Node 22+, Java 21, Python 3.12, uv, ffmpeg, and the Firebase CLI at the [repository pin](../../.github/firebase-tools-version). The [local setup guide](../../docs/onolys/testing/local-setup.md#prerequisites) shows the install command. From the repository root, install dependencies once.

```sh
npm --prefix onolys/web ci
uv sync --frozen --package onolys-api
```

Keep ports 8000, 8080 and 9099 free. Start the API with local Firestore and Auth emulators in one terminal from the repository root.

```sh
bash onolys/api/scripts/dev.sh
```

Start Vite in another terminal from the repository root, then open `http://localhost:5173`.

```sh
npm --prefix onolys/web run dev:local -- --port 5173 --strictPort
```

`dev:local` reads `.env.stack`, which contains public dummy Firebase identifiers and loopback API, Auth and Firestore endpoints. Sign up through the app, read your account’s `oobCode` from the [local Auth action-code endpoint](http://127.0.0.1:9099/emulator/v1/projects/demo-onolys/oobCodes), then open `http://localhost:5173/auth/action?mode=verifyEmail&oobCode=<code>` to verify and continue. The API uses local blobs, an in-process queue and stub STT, LLM and voice providers. Upload audio to reach a report, or open `/sample`.

`dev:live` reads live-mode settings. Copy `.env.example` to `.env.local` and fill in live Firebase identifiers and the designated public support address in `VITE_CONTACT_EMAIL` when using that mode. Keep optional emulator fields empty in the example.

The default `npm run build` requires `VITE_CONTACT_EMAIL` for deployments. The `stack` and `test` modes configure a reserved `example.test` address for local development and CI.

Google Analytics is optional. The production deployment takes its measurement ID from `PROD_VITE_GA_MEASUREMENT_ID` and passes it to the build as `VITE_GA_MEASUREMENT_ID`. Leave it blank for ordinary development. [Web analytics guide](../../docs/onolys/implementation/web-analytics.md)

## Tests

`npm test` starts and stops the real Auth emulator on port 9099. It requires firebase-tools and Java 21 on PATH. Run checks from the repository root.

```sh
npm --prefix onolys/web test
npm --prefix onolys/web run typecheck
npm --prefix onolys/web run lint
npm --prefix onolys/web run build -- --mode stack
npm --prefix onolys/web run check:api
```

Set `WEB_TEST_COVERAGE=1` for coverage. Unit tests use the real Firebase Auth service. `tests/helpers/server.ts` supplies one strict MSW node server with no default HTTP handlers. Each test declares typed API responses through `api.ts`, pushes status documents through `statusSource.ts` and uses MSW WebSocket interception through `socket.ts`. Unexpected network requests fail. Only the exact Auth-emulator origin bypasses interception.

Playwright starts and stops its own stack. The default configuration runs 104 cases and PR smoke selects 13. The nightly workflow also runs a separate two-case Chromium analytics project on port 4174 with a dummy measurement ID and stubbed Google endpoints. [Playwright instructions](tests/e2e/README.md) · [Nightly workflow](../../.github/workflows/prod-nightly.yml)
