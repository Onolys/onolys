---
status: done
summary: Task 2 adds stateless typed HTTP/status/WebSocket seams, migrates all 14 API client cases, and passes 55 focused cases plus static/build gates.
date: 2026-11-29
---
# 08 Task 2 — Typed test seams

Branch `refactor/revamp`; starting HEAD `7f78f2f9`. Scope: test helpers, one migrated suite, and task/ledger bookkeeping. Task 1 is marked done against its committed T0 evidence; Task 2 is done. Task 3 is next.

## Changes and preservation

- `tests/helpers/server.ts`: zero default handlers, small per-file `enableStrictServer()` opt-in. Global setup starts, resets and closes exactly one selected server. Unported suites continue using the existing mock server; its implementation is untouched. The switch retires in Task 8.
- `api.ts`: `SessionDetail`, `ReportView`, `UploadLimits`, `Usage` builders derive directly from generated `components["schemas"]`, with explicit small defaults and shallow parameter overrides. `respond.*` matches actual GET routes, the configured API base URL or an explicit base, and supports MSW `once`. No lifecycle/authentication logic, contract casts, copied fixtures, or implicit handlers.
- `statusSource.ts`: typed documents and the existing `createMemoryStatusEmitter()` through `setStatusListener`; clear and reinstall after each strict test. Its original utility definition moves in Task 8, without duplicating it now.
- `socket.ts`: vendor `ws.link`; a real `WebSocket` echo assertion proves interception by the same MSW server.
- `tests/api/client.test.ts`: all **14 → 14** cases and original assertions retained, using strict interception and typed usage responses. Token/header/401/body-replay/idempotency/error checks remain.
- T0 rows **T0-001–T0-014** checked; no other rows checked. **14 complete / 568 open** of the original 582 affected unit/browser rows. No case deleted. T0 full baseline remains the measured **1042 cases / 64 files**; this change adds **4 cases / 1 file**, implying **1046 / 65** for a later full run, which was not run here. The 37 unported cases exercised below also pass.

## Vendor behavior verified locally

Installed `msw/package.json` confirms **3.0.7**. Its declarations and `src/node/setup-server.ts`, `core/experimental/on-unhandled-frame.ts`, `core/experimental/frames/{http,websocket}-frame.ts`, and `core/experimental/sources/interceptor-source.ts` establish:

- This version uses `onUnhandledFrame`, and already includes `WebSocketInterceptor`.
- `defaults.error()` only prints diagnostics; it does not stop outbound traffic.
- Throwing an ordinary HTTP `Error` becomes a synthetic 500. Throwing `Response.error()` makes the vendor resolver produce a fetch network failure; WebSocket errors use the vendor Error path.

Global setup preserves the sole exact **Auth-emulator HTTP origin** exemption, logs other unhandled frames and rejects them through those vendor paths. The negative test opens an ephemeral loopback listener, verifies `fetch` rejects and the listener receives **zero requests**, then closes it. No external network dependency.

## Verification

Test first: `PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH web/node_modules/.bin/vitest run --root web tests/helpers/network.test.ts` failed because `./server` did not exist. During implementation the negative check exposed the synthetic-500 behavior above; switching to the verified vendor network-error response made it pass.

One fresh Auth-emulator lifecycle, from `web/` (Node **22.23.4**, Java **21**):

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
firebase emulators:exec --config ../api/firebase.json --only auth --project demo-onolys \
  'npm test -- tests/helpers/network.test.ts tests/api/client.test.ts tests/api/statusListener.test.ts tests/api/tokenRetry.test.tsx tests/helpers/renderApp.test.ts tests/features/dashboard/SessionsPage.test.tsx tests/features/usage/usage.test.ts --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t2/vitest.json'
```

**55 passed / 7 files**, exit 0; Vitest duration **4.91 s**. Strict helper/client **18/18**; existing status, emulator-backed auth/token retry, render helper, dashboard and usage **37/37**. Log/JSON: `/tmp/onolys-web-t2/{focused.log,vitest.json}`. Emulator shutdown completed.

With the same Node PATH, `npm run check:api`, `npm run typecheck`, `npm run lint`, and `npm run build -- --outDir /tmp/onolys-web-t2/dist` each exited **0**. Generated `schema.d.ts` and `report.d.ts` are unchanged; `git diff --check` passed. Existing Vite native-config/classic-script/chunk-size notices and the intentional external output-directory notice remain non-failing.

## Follow-ups and boundaries

Task 3 owns the `npm test` Auth wrapper/CI and render-helper cleanup. Tasks 4–8 own remaining ports and deletion. No production code/schema, dependency, package script, CI, provider, preview, browser/e2e setup, branch/worktree, push, deployment or tag changes. No owner-only steps. No design deviation; temporary single-server selection implements the explicitly approved migration coexistence.
