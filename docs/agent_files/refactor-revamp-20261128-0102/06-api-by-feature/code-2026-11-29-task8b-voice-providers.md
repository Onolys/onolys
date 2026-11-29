# Code run — 2026-11-29 — 06 Task 8b voice providers

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `485fee64`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 8b — Group voice providers and configuration`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1 and Task 8. No UI touched. No new branch/worktree, sub-agent, PR, push, deployment, live voice/provider call or TASKS edit.

## Changes and intentional decisions

- Used `git mv` before merging `voice/select.py`, `fixture.py`, `prompt.py` and the remaining `adapters/real.py` registry into `voice/providers.py` (268 lines). Removed all three obsolete source modules; existing runtime and live/test imports now point directly to their owner, with no compatibility shims.
- `RealVoice` still caches one adapter per provider and returns its session directly. `build_voice_adapter` now belongs to providers; both dedicated voice-service startup and combined adapter composition use it. The adapter container and its protocols remain for the later cleanup batch. Provider/event/session models and concrete session return values are unchanged.
- Configuration precedence remains explicit `VOICE_PROVIDERS_FILE`, a sibling of `ROUTES_FILE`, then packaged default. Config/model/voice/language/options overlays, the 30 supported voices, provider validation and error types are unchanged. Configuration resource names now live in API constants.
- Fixture audio/script/failure behavior and the complete private persona prompt are preserved. A direct AST comparison with `485fee64` confirms all six fixture/prompt definitions, including tone generation and prompt literals, are identical. Clock code is untouched and its four tests pass.
- Intentional R1 file-count exception: cohesive Gemini SDK implementation stays in `gemini_live_vertex.py` (165 lines); combining it with providers would be 433 lines. This applies the accepted Chirp rationale from Task 5 and avoids splitting SDK request/event mapping. No SDK implementation was copied or exported through a second provider API.
- Provider/config/SDK tests, the excluded live check and scenario/prompt tests now live under `tests/voice/`, with a package marker for pytest naming. Three voice-provider/wiring tests moved from interview tests into the provider suite. Relay tests only changed their fixture import. Clock/relay/interview regrouping, scenario loader placement and lifecycle/transaction work remain Task 8c.

## Test-first characterization

Added regression coverage before source changes for adapter caching/session identity and independent options/voice-list copies. Against the previous implementation, `uv run --no-sync --package onolys-api pytest api/tests/test_voice.py api/tests/test_voice_clock.py -q --tb=short` passed **23 tests in 0.20s**, `/tmp/task8b-before.log`. This behavior-preserving refactor uses passing characterization rather than a deliberately broken product implementation.

## Verification

Started existing local firebase-tools with `api/firebase.json`, project `demo-onolys`, Firestore on `127.0.0.1:8080` and Auth on `127.0.0.1:9099`. All behavior tests below set `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`; inference and voice use local fixtures or injected SDK clients.

Final focused command from worktree root:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/voice api/tests/test_voice_clock.py api/tests/test_interviews.py \
  api/tests/test_config.py api/tests/test_voice_relay.py \
  api/tests/test_voice_relay_gaps.py api/tests/test_combined_integration.py \
  api/tests/test_logging_context.py api/tests/pipeline/test_real_flow.py \
  -q --tb=short
```

**248 passed, 1 deselected, 60 warnings in 30.62s**, `/tmp/task8b-focused-final.log`. The deselected test is the real Vertex voice check; warnings are existing websockets/uvicorn deprecations. Covers provider configuration, fixture behavior, injected Gemini SDK mapping, prompts/scenarios, clock behavior, interview API, full websocket relay, dedicated voice mode, combined integration and real-engine fixture flows.

- Additional adapter/mode/contract gate: same uv/pytest prefix with `api/tests/pipeline/test_adapters.py api/tests/test_service_modes.py api/tests/test_public_contract.py api/tests/test_contracts_cli.py -q --tb=short` → **49 passed in 4.78s**, `/tmp/task8b-wiring.log`.
- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task8b-ruff.log`.
- From api/, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, 352 files/2160 dependencies, `/tmp/task8b-imports.log`.
- Whole-suite collection: `uv run --no-sync --package onolys-api pytest api/tests --collect-only -q` → **2003/2005 tests collected (2 deselected) in 0.86s**, `/tmp/task8b-collection.log`.
- Both offline API generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`, same uv prefix) and `npm --prefix web run gen:api` succeeded. Byte comparisons against `git show 51dbd64b:<path>` verify **23/23 artifacts byte-identical**: OpenAPI, 20 public schemas and both TypeScript declarations, `/tmp/task8b-artifact-bytes.log`. Generated files have no diff.
- Fixture/prompt AST comparison: **6 identical definitions**, `/tmp/task8b-preserved-behavior.log`. `git diff --check` passes; source/test searches find no old fixture/select/prompt or adapters.real imports.

## Timing-sensitive relay observation and handoff

The first broader focused run returned **1 failed, 247 passed, 1 deselected in 37.37s**, `/tmp/task8b-focused.log`. `test_reconnect_within_window_resumes_with_elapsed_and_handle` observed stored `duration_s == 491.0` instead of `600.0` after reconnect, while its captured close event logged `outcome=time_up, elapsed_s=600.0`; the document state was already `ended`. The immediate isolated rerun passed **1 test in 0.55s**, `/tmp/task8b-reconnect-rerun.log`, and the complete focused rerun passed all 248 tests above. No relay/clock/lifecycle logic changed in this batch. Reproduce/check synchronization between checkpoint and terminal writes in Task 8c if it recurs; this observation is recorded rather than silently broadening provider work.

No concrete provider-task blocker or owner-only step remains. Task 8b is complete; Task 8c, aggregate full lanes/coverage, independent sub-project review and shipping remain later gates. TASKS is unchanged for the orchestrator.
