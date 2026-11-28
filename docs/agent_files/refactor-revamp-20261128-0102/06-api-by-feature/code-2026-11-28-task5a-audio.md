# Code run — 2026-11-28 — 06 Task 5a audio

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting commit: `51dbd64b`; `git pull --ff-only` was already up to date.
Commit message: `06-api-by-feature: Task 5a — Group audio checks and ffmpeg`.

## Completed

Read AGENTS, mission, coding rules and 06 PRD R1/R3/Task 5; applied the dev-code task-agent workflow within the supplied Task 5a scope. No new branch/worktree, sub-agent, push, PR, deployment or live-provider call. `TASKS.md` is unchanged.

- Replaced flat `audio.py`, `audio_child.py` and `jobs/validate.py` with `audio/{rules,ffmpeg,validate}.py` plus a package initializer. All runtime callers, measurement scripts, mutation exclusions and tests point directly to the new modules; no old import shim remains.
- `rules.py` owns MIME aliases, extension resolution, byte sniffing and the common public upload limits. The actual fixed values (active 300 MiB upload maximum, 1 s minimum, 20 minute provider fallback, short warning/margin, canonical FLAC properties, ffmpeg deadlines/demuxers, child resource bounds, sniff/hash sizes and audio warning/event names) live once in API `constants.py`. The provider-neutral STT parameter fallback uses the same duration constant. Environment defaults and persisted path composition remain in their existing modules.
- Folded the resource-limited child into `audio.ffmpeg`: both tools launch `python -m onolys_api.audio.ffmpeg`, whose unchanged main guard applies the same CPU/address-space/file-size/open-file hard and soft limits before `os.execvp`. ffprobe/ffmpeg arguments, explicit demuxers, file-only whitelist, stdin handling and subprocess timeouts are unchanged.
- Validation retains its existing session/task import hooks, failure purge/discard/no-charge behavior, validated-original preference, late staging removal, deletion checks, canonical output, duration fallback/bounds, mismatch logging and progress transition behavior.
- Moved `canonical_audio_ref` alongside its provider-neutral `AudioRef` in `transcription/__init__.py`; type-only model/storage imports avoid the existing models-to-transcription dependency cycle. Its lazy download callable and single-download cache are preserved and explicitly verified. Task 5b may relocate it with transcription provider code.
- Moved audio upload, validation, upload-failure/limits, resource-bound tools, real-ffmpeg and interview-audio-check behavior tests into `tests/audio/`. Shared audio fixtures and validate/cancellation helpers now live in `tests/helpers/audio.py`; updated every consumer, the stack-path hook and the moved test's repository-relative Terraform path. The child-limit test now verifies all four exact bound pairs.

## Test-first evidence

Before implementation:

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_audio_tools_hardening.py -q --tb=short
```

Collection failed with `ImportError: cannot import name 'ffmpeg' from 'onolys_api.audio'`, proving the new module entry point was absent. Log: `/tmp/task5a-red.log`.

## Verification

Local Firestore/Auth emulators were started using the existing Firebase tooling:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Focused behavior gate:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/audio api/tests/test_blob_store.py \
  api/tests/test_gcs_blobstore_gaps.py api/tests/test_interview_link.py \
  api/tests/test_cancel_workers.py api/tests/test_progress_fields.py \
  api/tests/test_t10_durability.py api/tests/test_real_stt.py api/tests/usage/test_limits.py \
  -q --tb=short
```

**242 passed, 4 warnings in 39.40s**. Log: `/tmp/task5a-focused.log`. This includes real ffmpeg/ffprobe transcoding to FLAC/16 kHz/mono (no skip), signed upload rules, size/duration rejection, staging/original safety, upload discard, deletion/cancellation, mismatch and progress behavior. The warnings are dependency websocket deprecations.

Additional focused gates (same emulator variables):

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_usage_route.py \
  api/tests/test_healthz_cors.py api/tests/test_t08_hardening.py \
  api/tests/audio/test_tools_hardening.py api/tests/test_real_stt.py -q --tb=short
```

**53 passed in 4.96s**. Log: `/tmp/task5a-extra.log`. Covers user-limit overrides/isolation, local signed-upload CORS, bad-default-preset fallback and the strengthened exact resource-bound/lazy-reference checks.

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_transcribe.py -q --tb=short
```

**48 passed in 6.18s**. Log: `/tmp/task5a-transcribe.log`.

Final pure checks without emulator environment variables:

```bash
uv run --no-sync --package onolys-api pytest api/tests/audio api/tests/test_real_stt.py \
  api/tests/test_stt_types.py api/tests/test_staging_presets.py \
  -m 'not firestore and not live and not flaky' -q --tb=short
```

**35 passed, 78 deselected in 0.45s**. Log: `/tmp/task5a-unit-final.log`.

Generated-contract tests (`test_openapi.py`, `test_contracts_cli.py`, `test_public_contract.py`, with `-m 'not firestore and not live and not flaky and not nightly'`): **13 passed, 9 deselected in 1.87s**.

- Whole API collection: **1950/1952 tests collected, 2 deselected**, no errors (0.75s), `/tmp/task5a-collection.log`.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken** (351 files, 2071 dependencies).
- Both offline generators pass: `python -m onolys_api.openapi` and `python -m onolys_api.contracts` through the same `uv run --no-sync --package onolys-api` prefix.
- Byte assertions over OpenAPI, the 20 public JSON schemas and both generated web declaration files (**23 files**) are exact against `51dbd64b`. Against T0 `9267a759`, the only differences are the previously approved R10 email-description removals in OpenAPI and their generated web comments; every other byte matches.
- `git diff --check`: pass. All runtime old-module imports and old shared-helper imports are gone. Emulators stopped cleanly after validation.

## Limits and next work

No Task 5a blocker. Task 5b still owns the remaining transcription regrouping; session/task hooks deliberately remain until their owning moves. The frozen API README still names the historical audio/validate locations (README refresh belongs to Task 9); the 09-owned Terraform status-stub comment also names the old validation path. Neither is a runtime import.

No whole-suite race rerun, aggregate coverage, hosted CI/timing or independent sub-project-review claim. The orchestrator owns Task 5 bookkeeping and the later sub-project review/shipping gates.
