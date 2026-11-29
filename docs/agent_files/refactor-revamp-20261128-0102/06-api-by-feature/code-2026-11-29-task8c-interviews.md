# Code run — 2026-11-29 — 06 Task 8c practice interview lifecycle

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `021b12c69586125984ce01fe7f23cc2209761fd9`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 8c — Group practice interview lifecycle`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/R2 and Task 8, and Task 8a/b evidence. No new branch/worktree, sub-agent, PR, deployment, cloud/provider call, force push or tag. This checkpoint's existing-branch fast-forward push is authorized by the handoff.

## Changes and preservation

- `git mv` first, then merged the settlement job, delayed sweep and three Firestore interview transaction implementations into `voice/interviews.py`. The feature's `create_interview_reserved`, `transition_interview` and `update_interview_if_conn` accept an explicit `Db`; existing repository callers delegate to that single implementation until Task 10. Removed both old jobs modules without forwarding shims.
- Create/end rules take explicit repository, settings, selections, queue, user, client info and clock inputs. Routes retain authentication, request/response models, decorators, IDs, HTTP inputs and response projection for Task 9. Validation precedes the create clock sample; end samples the clock after merging client metadata, preserving the previous refund-time ordering. Create-time browser/build provenance wins; end can add recorder/engine details.
- Open-interview refusal, atomic daily reservation, inside-transaction ownership rechecks, connection lease guard, queue-failure abandonment/refund, idempotent settlement, reservation-day refund ceiling, stale-checkpoint aging, reconnect timing and sweep rechecks/terminal choices are preserved. Relay behavior and mutable connection state are unchanged; only its settlement import moved.
- Scenario validation/public projection fits with the interview feature, so `voice/scenarios.py` is merged and deleted. Packaged resource paths, scenario bytes, private persona fields, voice selection, schema checks, source language/title/change-goal provenance and public allowlist remain unchanged. Scenario/sweep policy constants now live in API `constants.py`.
- API/settlement/sweep/clock/relay tests now mirror `tests/voice/`; eight existing interview transaction/linkage/concurrency tests moved out of the broad repository file into `voice/test_transactions.py`. Manual-clock/server helpers moved to `tests/helpers/voice.py`; durability and other callers use their actual new owners. Added a direct create/end use-case test against the real emulator, covering metadata provenance, post-merge clock sampling and repeat-settlement refund accounting.

## Exact voice layout and accepted exceptions

Five implementation modules remain: `interviews.py` **295 lines** (including scenario loader), `providers.py` **268**, `relay.py` **488**, `gemini_live_vertex.py` **165**, `clock.py` **41**, plus the existing **83-line** `__init__.py` containing shared provider protocols/events. This replaces the literal three-file target with the actual cohesive layout; PRD/TASKS reconcile it in the checkpoint documentation.

Gemini SDK mapping remains separate because combining it with providers would be 433 lines (Task 8b rationale). Clock stays together as a deterministic injected concept; merging into relay would be 529 lines, or into providers 309. The shared provider protocols keep the provider/SDK dependency direction explicit. Relay remains 488 lines to preserve its single mutable connection/session state rather than split state ownership across files. No extra source abstraction or compatibility module was introduced.

## Test-first evidence and verification

All Firestore/Auth checks use the existing local emulators at `127.0.0.1:8080` / `127.0.0.1:9099`, with these env vars set:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
```

- Pre-change lifecycle/sweep characterization: `uv run --no-sync --package onolys-api pytest api/tests/test_interviews.py api/tests/test_interview_sweep.py -q --tb=short` → **59 passed in 10.46s**, `/tmp/task8c-before.log`.
- New direct feature test was run first and failed collection because `onolys_api.voice.interviews` did not exist, `/tmp/task8c-red.log`. After extraction, lifecycle/API/sweep/transaction gate → **68 passed in 16.78s**, `/tmp/task8c-green.log`. The first relocated run exposed a stale sibling test import; it was updated to the explicit `voice` test package before the passing gate.
- Explicit clock-order follow-up: `pytest api/tests/voice/test_lifecycle.py api/tests/voice/test_interviews.py api/tests/voice/test_interview_sweep.py` with the same uv/env flags → **60 passed in 9.66s**, `/tmp/task8c-clock-order.log`. The direct test checks persisted recorder metadata before returning the settlement time.
- Initial broader gate → **335 passed, 1 deselected, 62 warnings in 78.64s**, `/tmp/task8c-focused.log`. Broader gate including public contract/CLI checks → **353 passed, 1 deselected, 62 warnings in 80.88s**, `/tmp/task8c-focused-final.log`. Final exact-source rerun is recorded below.
- Selected refund/interview/cross-instance invariants: same uv/env prefix, `pytest api/tests/usage/test_charge.py api/tests/usage/test_caps.py api/tests/usage/test_daily_caps.py api/tests/test_t08_hardening.py api/tests/test_repo_contract.py api/tests/test_firestore_cross_instance.py -k 'interview or refund or double_release or cross_instance_concurrent_claims or cancel_from_another' -q --tb=short` → **31 passed, 109 deselected in 15.53s**, `/tmp/task8c-invariants.log`. The broader voice gate also runs the retained eight-writer interview-start invariant and stale-connection checkpoint invariant.
- AST comparison against `021b12c6`: **14 lifecycle/sweep/scenario/transaction function bodies unchanged** after normalizing moved constant names, `self._client` to `db.client`, path helpers and `in_transaction(db, ...)`, `/tmp/task8c-preserved-behavior.log`.
- Ruff: `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task8c-ruff.log`.
- Import-linter from `api/`: `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, `/tmp/task8c-imports.log`.
- API collection: same uv prefix, `pytest api/tests --collect-only -q` → **2004/2006 tests collected (2 deselected) in 0.91s**, `/tmp/task8c-collection.log`. Relative to Task 8b, one direct-use-case test was added and existing cases were moved without duplication.
- Both offline API generators and `npm --prefix web run gen:api` pass. Byte comparison to `git show 51dbd64b:<path>` verifies **23/23 generated artifacts identical**: OpenAPI, 20 public schemas and both TypeScript declarations, `/tmp/task8c-artifact-bytes.log`. No generated-file diff. `git ls-files api` contains no `rating.schema.json`; existing engine-protocol rating-schema tests are in the focused gate.

Task 8b's reconnect stored-duration observation did not recur in the broader passing runs. Production relay/clock timing is unchanged; no timing workaround was added. The excluded live Vertex check remains excluded; warnings are existing websocket/uvicorn deprecations.

No owner-only blocker. This targeted checkpoint does not claim full API lanes, aggregate coverage, hosted CI timings, the whole-sub-project independent review, final cleanup or an engine-v1 tag; those remain later gates. Next is Task 9 HTTP/tooling/CI, then Task 10 proxy/folder retirement and final enforcement.

## Final exact-source gate

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/voice api/tests/rating api/tests/sessions/test_interview_link.py \
  api/tests/audio/test_interview_audio_check.py api/tests/test_combined_integration.py \
  api/tests/test_logging_context.py api/tests/test_t10_durability.py \
  api/tests/pipeline/test_real_flow.py api/tests/test_service_modes.py \
  api/tests/test_public_contract.py api/tests/test_contracts_cli.py -q --tb=short
```

With the emulator env above: **353 passed, 1 deselected, 62 warnings in 80.42s**, `/tmp/task8c-verified.log`. This run includes the final explicit clock callback inputs and scenario consolidation. Reconnect duration passed again without any synchronization or production timing change. All three generators were rerun successfully against the final source (`/tmp/task8c-generators.log`); all 23 bytes comparisons remain exact.

The reused Firestore/Auth emulator process was then asked to shut down with SIGINT; graceful completion is recorded in `/tmp/task8b-emulators.log`. No cloud service or paid provider was called.
