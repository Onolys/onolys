# Code run — 2026-11-28 — 06 Task 6c session HTTP use cases

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `8189d89b10749caa54b5713284d9f25c6434463c` (6b), following 6a `245ed3792043cc568e87032454bdac1909005933`. `git pull --ff-only` was already current.
Implementation commit message: `06-api-by-feature: Task 6c — Delegate session routes to the lifecycle feature`.

Read AGENTS, mission, coding rules, 06 PRD R1/R2/Task 6 and both earlier Task 6 artifacts. Used the delegated dev-code method. No new branch/worktree, PR, deployment, sub-agent, tag, force push, main change or live-provider call.

## Changes

- `sessions/creation.py` owns the existing create-request validation and named public creation models, canonical body hashing (excluding client metadata), 24-hour retained idempotency responses, deleted-target renewal, key conflicts, competing-writer cleanup, and interview-link checks. The route passes explicit repository, presets, scenarios, owner, metadata and time, and projects the replay boolean into the existing HTTP header. The public model names, field ordering, operation IDs, response bodies and errors remain unchanged.
- Moved the single atomic `create_session_for_interview` implementation from the repository into creation with explicit `Db`. Its ownership checks, exclusive session/status writes, prefilled draft, ended/refunded/link ordering and transaction behavior remain unchanged. The repository delegates until Task 10 retirement.
- `sessions/lifecycle.py` owns lazy list/get settlement, deleted-session hiding, cursor error translation and the cancellation request use case. These accept explicit repository, settings, owner and clock; cancellation still never settles stale work, and preserves logging, repeated outcomes, exceptions and charging rules. UTC cancellation dates come from the injected clock.
- `sessions/deletion.py` owns the deletion request and cleanup scheduling as well as the shared cleanup implementation. Explicit blobs, repository, queue, clock, owner and request ID replace FastAPI request access. Failed cleanup leaves the existing tombstone, logs the same events, uses the same per-attempt task number and raises the same 503, including when enqueue fails.
- Extracted unchanged report publication and its exclusive helpers into cohesive `sessions/publication.py` so lifecycle remains near the 300-line guidance. AST comparison against `8189d89b` confirms the three moved functions are identical. All session source files are at most 282 lines; creation is 236, lifecycle 258, deletion 168, publication 87. This adds a cohesive publication module rather than a compatibility import.
- Session routes retain HTTP decorators, headers, metadata and response projection. Retry remains explicitly owned by **Task 7**, including `begin_run`, retry-step state/queue handling and the staged-upload helper, because extracting it now would couple sessions back to routing or pipeline startup. No session/data feature imports routes or FastAPI Request. Audio/transcript routes import their existing shared creation response models from their owning feature.
- Moved the session HTTP/integration, cancellation HTTP/logging and interview-link tests into `tests/sessions/`, updating their helper imports. The existing cancellation-staleness monkeypatch and direct publication ownership test target their new owners. Added one direct creation behavior case proving a changed client build replays until exactly the retention boundary and leaves the original metadata intact.

## Test-first evidence

Before creating the module, the existing session test imported the intended creation model and failed collection: `ModuleNotFoundError: No module named 'onolys_api.sessions.creation'`, `/tmp/task6c-red.log`. The final direct feature test covers canonical client exclusion and the exact retention boundary using the real Firestore emulator.

## Verification

Both real local Firebase emulators were started using existing tooling:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

All behavior gates used `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`.

Initial create/cancel/interview-link gate before test relocation: **90 passed in 31.47s**, `/tmp/task6c-initial.log`.

Focused session/create/get/cancel/delete/stale/sweep/interview/public-contract gate:

```bash
uv run --no-sync --package onolys-api pytest api/tests/sessions \
  api/tests/test_public_contract.py api/tests/audio/test_interview_audio_check.py \
  api/tests/test_interviews.py -q --tb=short
```

**329 passed, 1 failed in 72.13s**, `/tmp/task6c-focused.log`. The failure was the pre-existing direct ownership test still calling `lifecycle.publish_report` after its move. Repointing that test to `publication.publish_report` fixed it: all six owner-mirror refusal cases passed in **0.39s**, `/tmp/task6c-publication-final.log`. Thus all 330 focused cases have passing evidence; the unchanged 329 were not needlessly repeated. Final creation/ownership gate after the final import/type tidy:

```bash
uv run --no-sync --package onolys-api pytest api/tests/sessions/test_sessions.py \
  api/tests/sessions/test_lifecycle.py -q --tb=short
```

**43 passed in 5.48s**, `/tmp/task6c-creation-final.log`.

Scoped concurrency/retry/upload gate:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_firestore_cross_instance.py::test_transition_session_cannot_overwrite_a_cancel_from_another_instance \
  api/tests/test_firestore_cross_instance.py::test_publish_report_after_a_cancel_from_another_instance_stores_nothing \
  api/tests/test_firestore_cross_instance.py::test_discard_failed_upload_unlinks_the_interview \
  api/tests/test_firestore_cross_instance.py::test_concurrent_put_idempotency_same_key_one_wins_and_never_raises \
  api/tests/test_retry.py api/tests/audio/test_upload.py -q --tb=short
```

**64 passed in 14.95s**, `/tmp/task6c-concurrency-retry.log`. The focused gate also includes the existing atomic interview-link race and bounded cancel-versus-first-run cases. No unrelated large emulator contention/stress suite was repeated.

- Ruff: `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task6c-ruff.log`.
- Import-linter from `api/`: `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **2 kept, 0 broken**, 348 files/2117 dependencies, `/tmp/task6c-imports.log`.
- Whole API collection only: **1975/1977 collected, 2 deselected**, 0.77s, `/tmp/task6c-collection.log`.
- Both offline generators succeeded (`python -m onolys_api.openapi`, `python -m onolys_api.contracts` via the same uv prefix). All **23** generated files are byte-exact against `51dbd64b`: OpenAPI, 20 public schemas, web API declarations and report declarations. `/tmp/task6c-contracts.log`; no generated files changed.
- `git diff --check` passes. Emulator project isolation, owner enforcement and bounded query/cursor behavior retain the real implementation. No duplicate repository transaction logic or compatibility module was introduced.

## Remaining work and limits

Task 6 is complete across 6a/6b/6c, with the retry exception assigned to Task 7 as above. Repository delegates and other temporary old folders remain until their planned Task 10 cutover. Pipeline/queue/app mode work is next (Task 7), followed by remaining 06 tasks. Independent sub-project review, full lanes/aggregate coverage, hosted under-five-minute timing, tag and shipping remain later gates; none is claimed here. No owner-only blocker was found. The checkpoint may fast-forward push only the existing `refactor/revamp` branch under the recorded handoff authorization.

Final checkpoint verification found one extra trailing blank line in each newly added source file (unstaged `git diff --check` does not inspect untracked files). A follow-up removes those two blank lines only; `git diff 8189d89b --check` then passes. No runtime behavior changed or tests needed repeating. Both emulators shut down cleanly; the implementation and Task 6 checkpoint were fast-forward pushed, and local HEAD/upstream/remote were independently verified.
