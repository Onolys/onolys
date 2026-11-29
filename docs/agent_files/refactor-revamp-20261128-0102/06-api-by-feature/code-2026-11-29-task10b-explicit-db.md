---
status: done
summary: Task 10b replaces the repository interface with explicit Db calls and removes repo/; the unchanged reconnect persistence race remains a separate follow-up.
date: 2026-11-29
---
# Task 10b — Explicit Db cutover

Branch `refactor/revamp`; starting commit `1b22984e`. One coherent caller/interface retirement batch. Task 10 tracking, final test regroup, leaf/ownerless lint enforcement, independent reviews and hosted gates remain with the orchestrator.

## Changes

- Deleted `repo/`, `FirestoreRepo`, `Repo`, `build_repo`, repository type overrides and bound-method test dispatch. Callers now pass `Db` to the 41 named document functions and the 23 existing feature transactions. Module namespaces retain direct, patchable seams; `get_api_key` calls become the explicitly named `docs.lookup_api_key_for_auth`.
- Moved `NotFoundError`, `ConflictError`, `Page` and the unchanged settings/emulator/anonymous-credentials Firestore client builder into `data/store.py`. Session transaction types belong to lifecycle/creation; `StartOutcome` belongs to reservations. `LimitDefaults` remains in usage limits.
- `create_app(settings, db=..., blobs=...)`, app state and task contexts use `Db`; `Db.blobs` is authoritative. Injected clients avoid default construction. An explicit blob override normalizes to a new `Db` with the supplied Firestore client, so routes, authentication and workers share one consistent handle. All four modes retain their provider selection, and a default voice relay still uses local blob storage.
- Pipeline repair starts move from usage limits to pipeline starts; interview reservation starts move to voice interviews. Usage charge imports limits' pure decisions, with local charge imports where needed to avoid a cycle. Transcript storage receives an explicit session-transition callback and retains atomic writes and losing-blob cleanup. No leaf module imports routes, sessions or pipeline.
- Extended the owned `uid_query` seam with additional filters, always adding and validating `uid` first. Auth key revocation and interview creation use that seam; sweep ordering uses a data-owned SDK ordering constant. Direct Firestore SDK imports in production source now exist only in `data/`.
- The central `db_factory` returns a real `Db`; separate clients still use the same isolated per-test project and are closed. Spies patch canonical functions; gate/log state stays separate from the frozen `Db`. The former generic voice failure helper is replaced with an instance-scoped `docs.get_interview` spy that preserves its first-call success and subsequent failure.
- The offline contract tool injects an anonymous-credential SDK client inside `Db`, closes it afterward, and needs no emulator or ADC. Removed the retired repository mutation exclusion. Test paths and spec/task identifiers are left for Task 10c.

## Preservation evidence

Of the 64 canonical implementations, **61 retain their exact AST versus `1b22984e`**. The other three are `voice.interviews.create_interview_reserved` (same state filter through the owned query seam) and the two session sweep scans (same ordering through the data constant). The internal auth revoke helper makes the equivalent query-seam change. No transaction algorithm, schema, provider timing or settlement behavior is changed.

The four source-only checks in deleted `test_repo_uid_filter.py` are covered by retained runtime checks:

| Retired assertion | Retained behavior checks |
|---|---|
| Every repository query function calls a uid helper | `data/test_documents.py::test_owned_crud_rejects_foreign_or_missing_uid`: get/set/update/query for sessions, session status, interviews, API keys and usage; both foreign and missing owners. `test_children_without_owner_fields_require_owned_parent` covers child collections. |
| The synthetic unscoped-query example trips that source checker | This checks only the deleted checker. Actual foreign/missing/invalid callers are rejected by the preceding tests and `test_owned_operations_reject_invalid_caller_uid`. |
| `uid_query` contains the uid field | `auth/test_keys.py::test_rotation_and_revoke_are_owner_scoped_and_atomic` exercises this seam: Alice's rotation/revocation leaves Bob's active key intact. |
| Top-level repository collections use scoped helpers | The per-collection tests above, `test_repo_contract.py::test_list_sessions_newest_first_paged_and_uid_scoped`, `test_two_user_cross_uid_reads_and_writes_are_not_found`, and `voice/test_transactions.py::test_interview_list_open_is_uid_scoped_and_state_filtered`. |

No meaningful ownership or concurrency test was deleted. The unit selector changes from 818 to 814 solely because these four source checks retire. The emulator selector changes from 1198 to 1206 because eight new injection assertions cover four modes with supplied versus overridden blob storage.

## Validation

Baseline before implementation: `uv run --no-sync --package onolys-api pytest api/tests -m 'not firestore and not live and not nightly' -q` — **818 passed, 1201 deselected in 11.76s**.

Final local selectors and coverage results are recorded below after completion. Both emulators use `/tmp/fbt/node_modules/.bin/firebase`, Node 22.23.4 and Java 21; only the emulator lane uses `-n 2 --dist worksteal`. The selector is exactly `firestore and not live and not nightly`, matching current CI.

```sh
COVERAGE_FILE=/tmp/api-t10b-final-unit.cov uv run --no-sync --package onolys-api pytest api/tests -m 'not firestore and not live and not nightly' -q --cov=api/src --cov-report=
PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH COVERAGE_FILE=/tmp/api-t10b-final-emulator.cov /tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests -m "firestore and not live and not nightly" -n 2 --dist worksteal -q --tb=short --cov=api/src --cov-report='
```

- Final unit: **814 passed, 1209 deselected in 34.81s**, exit 0 (`/tmp/db_final_unit.log`).
- Final Firestore/Auth: **1205 passed, 1 failed, 62 existing deprecation warnings in 249.42s**, exit 1 (`/tmp/db_final_emulator.log`). The sole failure is the retained reconnect race: expected duration 600, observed 490 after state `ended`; the close log records elapsed 600. Both emulators shut down cleanly.
- Combined numerical statement coverage: **96.92% (97% displayed), 6812 statements / 210 missed**; the numerical `--fail-under=94` check passes. This metric includes the failing reconnect case and does not imply a green test gate. Combined data: `/tmp/api-t10b-final-combined.cov`, from the two final lane files with `coverage combine --keep`.

The corrective targeted gate exercised both reconnect/gap cases, all service-mode injection checks, data ownership checks and key ownership checks: **58 passed, 1 failed in 8.56s**. The corrected generic voice spy passes; the sole failure is the unchanged reconnect assertion described below. Exact log: `/tmp/db_targeted.log`.

Offline API generation and `--check`, web `npm run gen:api`, Ruff, the existing import-linter contracts (**3 kept, 0 broken**) and `git diff --check` pass. All **23 generated artifacts** (OpenAPI, 20 public schemas and both web declarations) remain byte-identical to `51dbd64b`.

## Separate known race

The initial completed coverage lane reported **1204 passed, 2 failed in 251.89s** (`/tmp/db_emulator2.log`): the now-corrected generic test spy, and the preexisting reconnect checkpoint race. In that run `disconnected_at` was still absent after the test's existing bounded poll. Its targeted rerun reached the original final assertion with state `ended` and duration `490`, while the unchanged relay logged elapsed `600`.

The poll coroutine can be cancelled while its synchronous checkpoint is still running in a thread. That late checkpoint can overwrite the final duration around the separate completion write and settlement. The orchestrator explicitly retained this evidence and assigned a separate real race fix. The original reconnect timing assertions and production timing/settlement are preserved here; no test synchronization or assertion relaxation hides the failure.

No push, PR, deploy, tag, cloud operation or contract change. The known persistence race is the only remaining local behavioral finding; full Task 10 completion is not claimed.
