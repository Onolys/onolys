---
status: done
summary: Controller suite ports all five original cases from a hand-written socket to strict MSW WebSocket interception, preserving names and strengthening exact reconnect/token/recorder assertions.
date: 2026-11-29
---
# 08 Task 4 — Live controller batch

Branch `refactor/revamp`; starting HEAD `6317e61c`. Scope: `web/tests/features/interview/live/controller.test.ts` and this evidence file. All five original runtime names remain, with no added, removed, renamed, skipped or weakened cases. Ledger rows **T0-146–T0-150** are verified by this batch; ledger edits remain with the principal orchestrator for its next tracking checkpoint.

## Changes and preservation

Removed the `fakeRelay` type import and the hand-written `Sock` class, including its manually implemented readyState, event delivery, close/send behavior and close counter. The suite selects the existing strict MSW server, registers a per-case `socket()` (`ws.link`) connection handler, and exercises the controller's default production socket factory. The actual WebSocket reaches the registered interception; no Auth, HTTP, browser, emulator, external service, production seam, shared helper or schema changes are required.

Each case observes actual vendor connection/open/auth-message/close events and controller subscribers as needed:

- First-connect drop before any ready pauses the recorder exactly once. No retry exists at 999 ms; one exists at 1000 ms. Its actual auth message is checked, non-resumed ready resumes exactly once, and subscribers see connecting → reconnecting → live.
- Ready alone does not reset the original budget. Every retry is bounded by 999 + 1 ms, each ready reaches live, and the sixth connection's drop reaches `connection_lost` exactly at 5000 ms, with five pauses and resumes. Advancing another second creates no further connection.
- Eight content-bearing reconnects remain reconnecting at 8000 ms. Every binary frame reaches the audio engine, with exactly eight play/resume calls and nine pauses; every connection transmits the resolved token, and no error phase is observed.
- Rejected tokens cause an actual 1000 close exactly once per connection, no auth sends, three pauses, four token attempts/connections and terminal `connection_lost` at 3000 ms. Subscriber phases and the absence of unhandled rejections remain asserted. No extra connection appears after exhaustion.
- Disposing while token resolution is pending closes the actual connection exactly once. Its late rejection cannot send auth, change subscribers/state, pause/resume recording or retry during a 5000 ms advance.

Cleanup disposes every controller and drains vendor delivery before restoring real timers.

## Vendor and clock behavior

Installed **MSW 3.0.7** and its installed `@mswjs/interceptors` source were inspected, in particular `web-socket-client-connection.ts`, `web-socket-class-transport.ts`, `web-socket-override.ts` and MSW's handler types. `client.close()` uses the transport's internal closure path, which accepts the original **1006** close code; no 1011 substitution or altered production branch was needed. Client-to-controller and controller-to-client delivery uses microtasks. `vi.advanceTimersByTimeAsync(0)` drains that delivery while preserving fake wall time; retry advances retain exact boundaries. No sleeps, manual socket/transport implementation, custom polling or additional timer allowance was necessary.

## Verification

Node **22.23.4** throughout. From `web/`, with `/root/.nvm/versions/node/v22.23.4/bin` prepended to PATH:

```sh
npx vitest run tests/features/interview/live/controller.test.ts
```

Original suite baseline: **5 passed / 1 file**, exit 0, runner **1.19 s**.

A scoped negative control temporarily changed only the test's injected `retryDelayMs` from 1000 to 1001 and ran:

```sh
npx vitest run tests/features/interview/live/controller.test.ts -t 'resumes the recorder on a non-resumed ready'
```

It failed at the exact 1000 ms connection-count assertion: **expected length 2, received 1**, exit **1** (one failed, four filtered). The original option was restored immediately. This proves the fake-clock boundary remains active against real intercepted connection events. Negative output: `/tmp/onolys-web-t4-controller-negative.log`.

Final scoped green command:

```sh
npx vitest run tests/features/interview/live/controller.test.ts \
  --reporter=default --reporter=json --outputFile=/tmp/onolys-web-t4-controller.json
```

**5 passed / 1 file**, exit **0**, runner **1.09 s**; zero strict/unhandled diagnostics. The only Vite notice is the pre-existing native config-loader extension warning. The JSON retains all five original full runtime names.

Static gates: `npm run lint`, `npm run check:api`, `npm run build -- --outDir /tmp/onolys-web-t4-controller-dist`, and final `npm run typecheck` all exited **0**. The first concurrent typecheck observed another worker's in-progress `Interview.test.tsx:123` WebSocketData type mismatch; build and a fresh typecheck passed after that worker fixed it. Generated `schema.d.ts` and `report.d.ts` have no diff. Scoped `git diff --check -- web/tests/features/interview/live/controller.test.ts` passed. The whole-tree whitespace check observed a trailing-space line in the concurrently edited Interview suite; that was reported to the orchestrator and left with its owner.

No full unit suite, Auth emulator, browser/e2e, Kane CLI, dependency/network operation, branch/worktree creation, push, PR, deployment or tag action occurred. No owner-only step. Remaining task/ledger/review coordination stays with the orchestrator.
