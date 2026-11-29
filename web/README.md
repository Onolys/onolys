# web/ (main app)

React 19 + Vite + TypeScript. Run `npm run dev:local`, `npm run build`, `npm test`, `npm run lint`, `npm run typecheck`, `npm run e2e` (see `tests/e2e/README.md`).

## Layout

```
src/   main.tsx  constants.ts  config.ts  styles/
  app/       shell, route table (routes.tsx), error boundaries, query client, createAuthService
  api/       typed client, errors, status listeners, schema.d.ts / report.d.ts (generated: `npm run gen:api`)
  features/  one folder per screen: dashboard interview legal rating report session settings speakers upload usage
tests/ mirrors src/ (app/ api/ features/<x>/); helpers/ (setup, renderApp, csp); e2e/ (Playwright)
```

- `constants.ts` holds fixed values (Firestore collection, trusted app hosts, retry/stale/poll numbers, default contact address) and `ROUTES`, the only place a web URL path is written. `config.ts` alone reads `import.meta.env`.
- Dependency rule — `features/*` import `api/`, `constants.ts`, `config.ts` and `@onolys/common`. `app/` imports features. A feature never imports `app/` or another feature except through a named export of the owning feature.
- Tests import source with the `@/` alias (`src`). `src/` keeps relative imports.

## Design system and sign-in (`@onolys/common`)

- Dependency — `git+https://github.com/Onolys/onolys-common.git#v0.4.1` (public repo over HTTPS with committed `dist/`, so installation needs no build). Keep the lockfile `resolved` as `git+https://...`. After `npm i`, npm may rewrite it to `git+ssh://`. Change it back and check `GIT_SSH_COMMAND=false npm ci` still works.
- It owns the theme, tokens, shared components, the account/theme/footer shell pieces and the whole sign-in feature (`@onolys/common/auth`, `/auth/firebase`, `/auth/testing`). This app keeps only `src/app/createAuthService.ts` (wires the email routes into the Firebase service) and `src/api/useApiClient.ts`.
- CSS entry — `src/styles/index.css` (cascade layers `theme, base, components, utilities`). Fonts come from `@onolys/common/theme.css`. Keep `build.assetsInlineLimit` default so the font stays a `.woff2` file (CSP).
- `/theme-init.js` is not committed. `npm run copy:theme-init` (run by `predev:*` and `prebuild`) copies it from the installed package into `public/`.
- Bump with `npm i git+https://github.com/Onolys/onolys-common.git#vX.Y.Z`, fix `resolved` as above, run tests and e2e.
- For local development against a checkout, use `npm i file:../../onolys-common` (path to your clone), run `npm run build:watch` there. npm symlinks it at `node_modules/@onolys/common`, and the existing `@source "../../node_modules/@onolys/common/dist"` follows that symlink. Restore the git spec and lockfile before committing.

## Local development

Install Node 22+, Java 21, firebase-tools 15.37.0, Python 3.12, uv and ffmpeg. From the repository root, install dependencies once.

```sh
npm --prefix web ci
uv sync --frozen --package onolys-api
```

Keep ports 8000, 8080 and 9099 free. Start the API with local Firestore and Auth emulators in one terminal from the repository root.

```sh
bash api/scripts/dev.sh
```

Start Vite in another terminal from the repository root, then open `http://localhost:5173`.

```sh
npm --prefix web run dev:local -- --port 5173 --strictPort
```

`dev:local` reads `.env.stack`, which contains public dummy Firebase identifiers and loopback API, Auth and Firestore endpoints. Sign up through the app, read your account’s `oobCode` from the [local Auth action-code endpoint](http://127.0.0.1:9099/emulator/v1/projects/demo-onolys/oobCodes), then open `http://localhost:5173/auth/action?mode=verifyEmail&oobCode=<code>` to verify and continue. The API uses local blobs, an in-process queue and stub STT, LLM and voice providers. Upload audio to reach a report, or open `/sample`.

`dev:live` reads live-mode settings. Copy `.env.example` to `.env.local` and fill in live Firebase identifiers when using that mode. Keep optional emulator fields empty in the example.

## Tests

`npm test` starts and stops the real Auth emulator on port 9099. It requires firebase-tools and Java 21 on PATH. Run checks from the repository root.

```sh
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web run build
npm --prefix web run check:api
```

Set `WEB_TEST_COVERAGE=1` for coverage. Unit tests use the real Firebase Auth service. `tests/helpers/server.ts` supplies one strict MSW node server with no default HTTP handlers. Each test declares typed API responses through `api.ts`, pushes status documents through `statusSource.ts` and uses MSW WebSocket interception through `socket.ts`. Unexpected network requests fail. Only the exact Auth-emulator origin bypasses interception.

[Playwright instructions](tests/e2e/README.md) cover the full real-stack suite, PR smoke subset, CSP preview, screenshots and accessibility checks. Playwright starts and stops its own stack.
