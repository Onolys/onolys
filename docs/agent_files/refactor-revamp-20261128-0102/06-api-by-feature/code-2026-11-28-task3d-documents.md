# Code run — 2026-11-28 — 06 Task 3d: shared document operations

Branch: `refactor/revamp`. Starting commit: `b4fb1668`. `git pull --ff-only` reported already up to date. Final scoped batch of Task 3; the parent orchestrator owns the aggregate Task 3 checkpoint and review. No TASKS edit, branch/worktree creation, push, PR, deploy, live service contact, or sub-agent.

## Changes and choices

- Added `Db(client, blobs)` and `factory.build_db(settings, blobs=None)`. Existing `build_repo` constructs the handle once and passes it to `FirestoreRepo`; the existing client/blob constructor and test factory remain supported, including callers which need no blob operations and pass `None`. No test helper or provider fixture scope changed.
- `data/store.py` owns generic get/set/update/create, query/paging, model loading, SDK uid filtering and ownership checks. Owned calls require a nonempty string uid, with runtime rejection of `None`, empty strings, booleans, numbers and mappings. Existing repository transactions import the same ownership/query/loading helpers. Vendor transaction execution and retry policies remain unchanged; `in_transaction` also accepts a Db handle.
- Moved 42 nontransactional public repository operations into named functions in `data/docs.py`; repository methods delegate with unchanged public signatures. Simple operations fill generic parameters; the existing session batch create/update, blob packing/resolution/cleanup and uid-bound idempotency operations retain their required behavior in this shared module. Feature transactions (quota, claims, starts, cancel/stale/publication, auth rotation, interview lifecycle and checkpoint advancement) remain in the repo for Tasks 4/6/7/8.
- Checked writes use SDK transactions. Child writes read their session parent inside that transaction, reject foreign/missing/deleting parents, and add no owner fields to uidless child documents. Updates use native in-place update and fail if absent. Exclusive create retains ConflictError even when an existing top-level document belongs to another uid. Parent deletion/owner changes and blob cleanup regressions remain covered.
- User documents inherit their existing `users/<uid>` path ownership, including uidless records; a foreign user path is rejected even when it does not exist. Idempotency reads/deletes retain their uid-bound hash construction and accept older records without uid. API-key authentication uses a distinct narrow `lookup_api_key_for_auth` before an owner is known. Generic ownerless get/set/update remain separate names for eval. The named stuck-session sweep uses `query_unowned`; remaining transactional scans stay with their feature transactions. HTTP routes import no ownerless functions.
- Usage ownership audit: all supported creation paths write uid/date (ordinary increments, quota reserve, interview reservations/refunds, cancel, start and first-run). Field-only refund/release merges require an already-existing positive usage count. The parent confirmed keeping strict generic/named usage ownership checks; there is no evidence of supported uidless usage records requiring an exception.
- Reused session cursor bytes (`created_at|id`, urlsafe base64), uid filters, descending created-at/name ordering, deleting-session skipping, report projection and existing composite index fields. Generic cursors store ordered values rather than looking up the previous document, so paging survives deletion. The SDK's implicit document-name tie-breaker is explicit for paged queries; visibility filtering applies with or without a limit. The page cap moved into constants.

## Verification

Test first: the new document tests initially failed collection because Db did not exist (ImportError, exit 2). All new tests use the real Firestore SDK and local emulator, with LocalBlobStore at the existing blob seam.

Local Firestore emulator: cached official `cloud-firestore-emulator-v1.22.0.jar`, bound to `127.0.0.1:8080`, demo project. Every test receives the existing isolated project fixture. No cloud credentials/services were used.

Main focused command:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest \
  api/tests/data api/tests/test_repo_contract.py api/tests/test_factory.py \
  api/tests/test_repo_uid_filter.py api/tests/test_public_contract.py \
  api/tests/test_run_artifacts.py api/tests/test_session_atomicity.py \
  api/tests/test_transcript_upload.py api/tests/test_delete.py \
  api/tests/test_audio_upload.py api/tests/test_interviews.py api/tests/test_limits.py \
  -q -k 'not concurrent and not contention and not parallel' --tb=short
```

**301 passed, 6 deselected in 43.91s**, exit 0. Log: `/tmp/onolys-t3d-final.log`. Includes generic ownership/conflicts/explicit ownerless access, transaction commit/rollback/SDK retry fault tests, session paging/deleted cursors, report projection/large objects, uid isolation, parent owner rechecks, late-write deletion/blob cleanup, API-key invariants, usage, atomic publication, upload/transcript/delete/interview operations and the public contract. No broad hot-document concurrency rerun was needed.

After the final invalid-uid guard and constructor compatibility correction:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest \
  api/tests/data/test_documents.py api/tests/test_sessions.py \
  api/tests/test_sessions_integration.py api/tests/test_create_run.py api/tests/test_auth.py \
  -q -k 'not concurrent and not contention and not parallel' --tb=short
```

**134 passed in 10.32s**, exit 0. Log: `/tmp/onolys-t3d-routes-final.log`. Includes all 35 new CRUD checks and session/run/auth HTTP behavior.

Intermediate meaningful failures were corrected: blob-race tests originally reassigned `repo._blobs` after construction, bypassing the injected Db; they now inject the same DeleteOnPut stub through the unchanged repo_factory. A new generic deleted-cursor check exposed the SDK requirement for an explicit order when passing a dictionary cursor; the implicit name ordering is now explicit. Two auth configuration tests exposed existing intentional `repo_factory(None)` usage; that constructor support is preserved. Final assertions remain unchanged.

Other checks:

- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken**, 359 files / 2127 dependencies.
- Full API collection only: **2069/2071 tests collected (2 deselected) in 1.02s**, no import errors. Log: `/tmp/onolys-t3d-collection-final.log`.
- Both contract generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`) succeeded. Exact diff against T0 `9267a759` is empty; all **22 public contract blob hashes** match T0 independently.
- Final focused CRUD recheck after docstring cleanup: **35 passed in 0.90s**, exit 0.
- `git diff --check`: exit 0.

## Remaining work

No blocker for this batch. Parent owns Task 3 aggregate bookkeeping/review; subsequent tasks move feature transactions, remove the remaining repository surface, and add the final leaf/ownerless lint contracts. This scoped run does not claim a full test lane, full feature-migration review, coverage gate, hosted CI, or shipping result.
