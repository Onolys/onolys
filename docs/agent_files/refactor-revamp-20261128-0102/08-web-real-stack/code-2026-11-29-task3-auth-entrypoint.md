---
status: done
summary: Task 3 locally passes 1046 tests with coverage through npm test's Auth-emulator lifecycle; CI invokes that entrypoint once.
date: 2026-11-29
---
# 08 Task 3 — Auth-emulator test entrypoint

Branch `refactor/revamp`; starting HEAD `ccbf55c8`. Task 3 is locally done; Task 4 is next. Hosted CI execution and timings remain pending a future PR; no hosted result is claimed.

## Changes

- `web/package.json` owns the auth-only emulator lifecycle: `firebase emulators:exec --only auth --config ../api/firebase.json --project demo-onolys 'vitest run'`. Task 09 later repoints the config path. `check:api` is untouched.
- The `web` CI coverage step runs plain `npm test` once, with step-local `WEB_TEST_COVERAGE=1`. Vitest's native `coverage.enabled` reads that variable and uses `text-summary`; Bash pipefail, `tee coverage-summary.txt`, and the GitHub step summary remain. Existing Java 21 and cached Firebase CLI setup remain for Task 7.
- The README now documents plain `npm test` and its Java 21/Firebase CLI prerequisites. Broader documentation remains Task 10.
- `renderApp` already uses `createTestAuthService` from installed `@onolys/common` **0.4.1**. Inspection of `dist/auth/testing.js` and `dist/chunk-IQ6CBLUC.js` confirms it creates the real Firebase service with `http://127.0.0.1:9099`, then calls `getAuth(initializeApp(config))` and `connectAuthEmulator`. `signInTestUser` seeds through emulator REST and signs in through that service. Preserved this existing implementation; no fake/stub fallback or redundant rewrite. The existing mock-data/token-helper dependency stays with the later migration tasks.

## Verification

Before editing, an ephemeral Node assertion requiring the Auth-emulator test entrypoint failed against `test: "vitest run"`. Afterward, entrypoint/CI assertions pass: exact command, one plain `npm test`, coverage opt-in, Bash shell, and no outer `firebase emulators:exec` in the `web` job. No permanent test duplicates configuration.

Full CI coverage-step equivalent, from `web/`:

```sh
set -o pipefail
export PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export WEB_TEST_COVERAGE=1
/usr/bin/time -p npm test 2>&1 | tee /tmp/onolys-web-t3/full-coverage.log
```

**1046 passed / 65 files**, exit **0**; Vitest **71.04 s**, complete command **74.46 s**. This equals T0's 1042 plus Task 2's four new proofs; no test removed. v8 coverage: statements **94.79% (3187/3362)**, branches **87.76% (2216/2525)**, functions **93.72% (806/860)**, lines **96.96% (2778/2865)**. The command starts one Auth emulator and shuts it down successfully. These are local step timings, not hosted job timings.

Explicit existing sign-in/render checks, with `WEB_TEST_COVERAGE` unset and the same PATH/Java:

```sh
firebase emulators:exec --only auth --config ../api/firebase.json --project demo-onolys \
  './node_modules/.bin/vitest run tests/app/layout.test.tsx tests/app/createAuthService.test.ts tests/helpers/renderApp.test.ts --reporter=verbose'
```

**29 passed / 3 files**, **4.74 s**, exit **0**; log `/tmp/onolys-web-t3/auth-render.log`. Named assertions include real sign-up ID-token forwarding, verified/unverified `renderApp` navigation, account-menu sign-out to `/login`, user-change cache cleanup, and account isolation. Coverage stays disabled by default. The first supplemental command used bare `vitest` outside npm and failed with shell exit 127; using the local binary above corrected that command's PATH without a repository change.

`npm run typecheck`, `npm run lint`, `npm run check:api`, `npm run build -- --outDir /tmp/onolys-web-t3/dist`, `actionlint -color`, and `git diff --check` all exit **0**. Generated schemas and lockfile are unchanged. Existing Vite native-loader/classic-script/chunk warnings and the deliberate external build-output warning remain non-failing. After both emulator lifecycles, ports 9099/4400/4500 have no listeners and no test emulator remains.

## Boundaries

Only Task 3 config, README, tracking and this evidence changed. No production behavior/schema, dependency, e2e, provider, shared action, branch/worktree, push, PR, deploy, tag, or Kane CLI operation. No owner-only step or design deviation. Tasks 4–11 remain open; hosted CI proof stays pending.
