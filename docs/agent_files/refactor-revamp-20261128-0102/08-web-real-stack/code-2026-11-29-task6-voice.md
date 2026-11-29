---
status: done
summary: Added actual voice browser coverage; repaired the missing local combined relay wiring without enabling a deployed combined relay.
date: 2026-11-29
---
# Code Run — 2026-11-29 — 08 Task 6 voice

Branch: `refactor/revamp`. Started at `e23efd43`; independent session/mobile batches continued on the shared branch. This batch owns only the added interview browser spec, the narrowly authorized local voice wiring/regression, and this artifact. Shared TASKS, ledger, helpers, Playwright config and handoff indexes remain orchestrator-owned. Task 6 remains in progress overall.

## Result and scope

One additional browser case, `real voice relay authenticates, records and links a charged practice session`, now proves the R4/O4 voice path through the actual API/relay. It signs up a fresh account in the UI, consumes a real API-issued Auth emulator OOB action through the app, selects a scenario and voice, tests the microphone, starts talking, and observes the real WebSocket through native Playwright events. It verifies auth first, ready, binary audio in both directions, End, socket closure and the real terminal API state. It then verifies session linkage, the free first rating, successful recorder upload completion, and one interview unit with no rating unit charged in API-backed Settings. This is an added coverage case, not a retirement of any T0 case.

The only browser media fixture supplies an oscillator-backed `MediaStream` using standard Web Audio in this spec's own page. The actual browser AudioWorklets, capture/playback graph, MediaRecorder, file upload and network execute unchanged. No fake socket/relay, API interception, copied server behavior, forced clock, provider call or product UI change. The case has no browser-name skip: it skips only if the browser actually lacks the required media/worklet constructors. Chromium executed without skipping; Firefox/WebKit were not run locally and remain nightly validation scope.

The API refunds interviews under 30 seconds and rejects their session link. The test polls the actual visible elapsed clock until at least 31 seconds; no fixed long sleep, shortened provider/limit setting or clock advance is used. Full speaker/report/rating reruns remain with the other Task 6 browser scopes.

## Two real local wiring defects and authorized repair

The initial actual POST `/interviews` returned `ws://localhost:8081/v1/voice/<id>` even though `dev.sh` starts only combined mode on :8000. After the authorized local default export fixed that URL, the actual WebSocket received 403: combined mode did not initialize or register the relay at all. The existing fixture provider existed but was usable only in the separate dedicated voice service.

- `api/scripts/dev.sh` now defaults `VOICE_URL` to `ws://127.0.0.1:$PORT`, preserving explicit overrides.
- `ServiceMode.local_relay` grants combined mode the relay only in `LOCAL_ENVS`. Its voice adapter is the same object already built in combined `app.state.adapters.voice`; the dedicated voice service retains its original adapter construction.
- The real socket router is included once when enabled. Dedicated voice still returns before public docs/tasks/blob routes. API, worker, staging combined PR preview and dedicated voice service responsibilities remain covered by mode regressions.
- Mode regressions cover both local/test environments and explicit staging PR preview exclusion. The latter verifies actual public/task HTTP routing remains available while the socket is absent. The tests use the real Firestore emulator.

No provider, schema, dependency, relay algorithm/timing, cloud, preview or deployment configuration changed. Scope was expanded by the orchestrator only after the two actual browser failures were preserved.

## Test-first and debugging evidence

Evidence directory: `/tmp/onolys-web-task6-voice-jm8qn2p0/`. Earlier results are retained separately.

| Evidence | Actual result |
|---|---|
| Discovery before adding the spec | `E2E_STACK=1 npm run e2e -- --list interview.stack.cjs`: exit 1, no tests found |
| Discovery after adding the spec | Exactly 1 added runtime case |
| Actual wrong URL red | `red.log`, `red-results.json`: expected :8000, received :8081; fails immediately after real POST before starting a socket |
| Actual absent relay red | `relay-route-red.log`, `relay-route-red-results.json`: real socket refused 403, UI reconnects |
| Combined mode regression red | `modes-red.log`: 2 failed, 22 deselected; missing voice adapter in local/test combined |
| Final mode regression | `modes-green.log`: **24 passed in 4.36s** |
| Final actual browser | `final.log`, `results.json`: **1 passed**, no skipped, flaky, unexpected cases or runner errors |

Two test-construction corrections are explicit: the installed Chromium returned null for observed request post bodies, so assertions now compare the chosen visible scenario/voice and the actual linked session response instead; one attempted baseline helper read raced the post-verification token refresh and received 403 while the UI's following verified request succeeded. The final spec observes its first successful UI `/usage` response from before signup and makes no helper-authenticated API request. The initial staging regression also attempted to inspect FastAPI's lazy included-router objects; it now checks real HTTP responses instead. These intermediate failed outputs remain in the evidence directory. Old generator module entrypoints were initially attempted and found removed; all reported successful generation uses the current `api/tools/gen_contracts.py` entrypoint.

Final browser command from `web/`:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 CI=1 E2E_STACK=1 \
  /usr/bin/time -o /tmp/onolys-web-task6-voice-jm8qn2p0/final.time \
  npm run e2e -- --config /tmp/onolys-web-task6-voice-jm8qn2p0/playwright.config.cjs \
  interview.stack.cjs --trace off
```

The temporary wrapper imports the repository config and changes only report/output destinations and the executable to installed `/usr/bin/google-chrome`. It uses native repo Playwright, the actual repository spec/helpers, `api/scripts/dev.sh`, existing stack projects/server commands/timeouts, and zero retries. No Kane CLI or browser install. Final JSON starts `2026-11-29T02:45:05.448Z`, runner **53.464618s**, shell wall **54.27s**, scenario **36.439s**. JSON SHA-256: `6fe055ff170c1982aef4d5e034b073ea41e7a5211123a64de4d79a9399327d52`.

The safe attachment, also decoded as `voice-evidence.json`, records one connection, sent `auth` then `end`, received `ready` plus speaking events, **1,000,960 audio bytes up / 7,200 down**, closed=true, duration **31.229909s**, and sessionLinked=true. It contains protocol facts and usage counts, never the auth token. Interview usage is **0→1**, rating usage **0→0**. Actual API recorder validation reports **31.3s uploaded / 31.2s relay / 0.1s difference**, result=ok, real `audio/webm;codecs=opus` recording.

Final API mode command from the repo root:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH \
  JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
  firebase emulators:exec --config api/firebase.json --only firestore --project demo-onolys \
  'FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest api/tests/test_service_modes.py -q'
```

Additional scoped gates, all exit 0:

- `npm run typecheck` and targeted ESLint on `tests/e2e/interview.stack.cjs`; `node --check` on that spec.
- `bash -n api/scripts/dev.sh`; `bash api/scripts/dev.sh --check`: `preflight ok (port 8000)` with Node22/Firebase/Java21 PATH above.
- `uv run --no-sync --package onolys-api ruff check api`: all checks passed.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **4 contracts kept, 0 broken**.
- Current generator write and `--check`, plus `npm --prefix web run gen:api`: passed. Exact byte comparison using `git show 51dbd64b:<path>` confirms **23/23 artifacts identical**: OpenAPI, 20 public schemas and both TypeScript declarations (`contract-bytes.log`).
- `git diff --check` and generated-schema diff: clean.

No redundant full unit/build/report suite was run for this scope. Expected Firebase emulator, Vite loader/theme/chunk and Node color warnings remain. The local-only media fixture is not a physical microphone/device-permission test, and cross-browser execution is not claimed.

## Port handoff and remaining work

No emulator, server or browser started until the session worker permanently released the shared ports. All browser/emulator runs above finished before permanent release of :8000/:8080/:9099/:5173/:4173/:5174; `ports-after.txt` is empty. No run occurred after release. Only artifact writing and the exact scoped commit remained afterwards.

Done: the additional real voice case and the two required local wiring repairs. Next: orchestrator-owned Task 6 integration, remaining browser batches/default flip, ledger and review. No owner-only step or new open design decision for this batch.
