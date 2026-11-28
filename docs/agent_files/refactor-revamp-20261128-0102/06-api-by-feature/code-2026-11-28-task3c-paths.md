# Code run — 2026-11-28 — 06 Task 3c: models and persisted paths

Branch: `refactor/revamp`. Starting commit: `191bd80d`. `git pull --ff-only` reported already up to date. Focused continuation of Task 3; Task 3 itself is not complete. No TASKS edits, push, PR, deploy, or live documentation edits.

## Changes and choices

- Moved `repo/models.py` to `data/models.py` with `git mv`; its contents remain byte-identical (`376a3dec66f40566281ba96ba992fa905c1cf0b0`). Moved `repo/large.py` to `data/blobs.py`; packing/unpacking still uses the same compact UTF-8 JSON, inclusive 500 × 1024 byte boundary, pointer fields, content type, and storage operations. Neither old module remains. API, tests, memory-measurement script and mutation-test exclusions point to the new locations.
- API `constants.py` owns all existing Firestore collection names, the current transcript/draft/checkpoint ids, blob key/prefix templates, and the inline byte cap. `data/paths.py` composes document/collection paths, usage ids, null-separated SHA-256 idempotency ids, and blob keys/prefixes. The sweep checkpoint remains `_maintenance/sweep_active_runs`.
- Repo reference helpers delegate composition to paths while retaining ownership checks in their callers and transactions. Child documents without a stored uid still inherit the session's ownership. No generic Db CRUD rewrite or transaction movement was included, and `data/store.py` and native retry policies are untouched. The existing static uid-query guard recognizes `_children` as the reference constructor it now is; runtime foreign-user/transaction ownership assertions remain.
- Preserved **both** transcript addresses: ordinary repo writes use `{uid}/{sid}/transcript.json`, while an initial atomic attachment uses `{uid}/{sid}/transcripts/{uuid}.json`. Losing attachments still delete only their own blobs. Report publication retains the unique run/random-suffix object id and the same atomic report version assignment; ordinary report storage retains its report-id object key.
- Upload staging stays under `uploads/{uid}/{sid}/{upload_id}`, original audio under `{uid}/{sid}/audio/original.{fmt}`, canonical audio under `{uid}/{sid}/audio/canonical.flac`. Session/upload/audio/run cleanup prefixes and run artifact objects are composed centrally, including upload routes, validation, task-liveness cleanup, deletion and report artifact helpers.
- Added exact-address/inline-boundary/Unicode tests, six child-write ownership rechecks after the initial parent read, and a large competing-transcript attachment regression proving that the winner resolves and only the losing unique object is removed.

## Verification

Test first: the new `api/tests/data/test_paths.py` initially failed collection because `onolys_api.data.blobs` did not exist yet (expected ImportError, exit 2). After implementation the address/boundary checks pass. There are 18 tests in that file.

CPU-focused command:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/data/test_paths.py api/tests/test_limits.py \
  api/tests/test_machine.py api/tests/test_progress_fields.py \
  api/tests/test_firestore_client.py api/tests/test_repo_uid_filter.py \
  api/tests/test_error_map.py api/tests/test_failure_kind.py \
  api/tests/test_rating.py api/tests/test_real_stt.py \
  -m 'not firestore' -q
```

**262 passed, 139 deselected in 1.40s**, exit 0. Log: `/tmp/onolys-t3c-cpu.log`.

Main focused local Firestore-only emulator command:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore --project demo-onolys \
  "uv run --no-sync --package onolys-api pytest \
  api/tests/data/test_paths.py api/tests/test_repo_contract.py \
  api/tests/test_audio_upload.py api/tests/test_audio_integration.py \
  api/tests/test_validate.py api/tests/test_upload_failure.py \
  api/tests/test_transcribe.py api/tests/test_transcript_upload.py \
  api/tests/test_delete.py api/tests/test_session_atomicity.py \
  api/tests/test_run_artifacts.py api/tests/test_firestore_cross_instance.py \
  api/tests/test_sweep_fairness.py api/tests/test_machine.py \
  api/tests/test_progress_fields.py \
  -k 'not concurrent and not parallel and not contention' \
  -m 'not live and not flaky and not nightly' -q --durations=12"
```

**329 passed, 9 deselected in 60.05s**, exit 0; emulator shut down normally. Log: `/tmp/onolys-t3c-emulator-final.log`. This selection includes the real ffmpeg upload-to-canonical/STT-reference integration, foreign uid reads/writes, deleted/deleting-session child writes, the six new parent-owner transaction checks, stable and unique large transcript pointers, large report pointers, atomic publication/version lookup, full hard-delete and task cleanup races, run artifact pointers, sweep checkpoint fairness, and the non-hot-document cross-instance cases. The retained API-key rotation concurrency invariant also passed (10.74s).

A separate touched email-rate path selection in the same Firestore-only emulator configuration:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_email_rate.py -k 'not concurrent' -q
```

**21 passed, 1 deselected in 4.42s**, exit 0; emulator stopped normally. Log: `/tmp/onolys-t3c-email.log`.

An initial main selection used only `-k 'not concurrent'`, which also selected parallel quota pressure tests because their names use `parallel`. Stopped that attempt (exit 143) and reran the final selection above to avoid repeating Task 3b's unrelated hot-document contention gate. No passing outcome is claimed for the stopped run. No concurrency test was deleted or runtime retry policy changed.

Other final checks:

- `uv sync --frozen --package onolys-api`: exit 0.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken**, 357 files / 2097 dependencies.
- `uv run --no-sync --package onolys-api pytest api/tests --collect-only -q`: **2034/2036 tests collected (2 deselected) in 2.27s**, no import errors. Log: `/tmp/onolys-t3c-collection.log`.
- Both contract generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`) succeeded. `git diff 9267a759 --exit-code -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts` is empty. Independently checked all **22** working-file Git blob hashes against T0 `9267a759`; exact.
- No old `repo.models` / `repo.large` imports or module paths remain in `api/`. `git diff --check`: exit 0.

## Remaining work

No blocker for this batch. Generic Db CRUD, owned/ownerless data operations and thin document-wrapper delegation remain for the next scoped Task 3 batch, followed by the remaining constants/feature moves, Task 3 aggregate checks and sub-project review. No full test lane, hosted CI or shipping result is claimed here. Parent orchestrator owns TASKS status and handoff updates.
