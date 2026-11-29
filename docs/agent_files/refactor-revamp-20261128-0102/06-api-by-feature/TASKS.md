---
status: implemented
summary: API by feature in 11 tasks (T0-T10 from the PRD) - baseline, eval-mode and one-off test deletion, fakes out, one data layer with vendor retry and pydantic-settings, then one folder per feature (auth on official Firebase tools, email rate limit removed), routes/dev.sh/CI, final cleanup and engine-v1 tag. Merged (#86, #88); hosted gates green; only the `engine-v1` tag and uv git-subdir spike stay deferred (https://github.com/Onolys/onolys/actions/runs/46311752252).
date: 2026-11-28
---
# Tasks: 06 API by feature

Source of truth: /root/projects/onolys/onolys/.worktrees/refactor/revamp/docs/agent_files/refactor-revamp-20261128-0102/06-api-by-feature/PRD.md. Strangler migration: one commit per task, green suite at every commit, no shim survives Task 10. Task numbers match the PRD's T0-T10. `api/openapi.json`, `docs/contracts/public/**` and `web/src/api/schema.d.ts` are never edited by hand (R9); the only allowed diff is the two auth-email description strings (R10), via regeneration. Rule 17 applies throughout: use the library, no custom versions. Tests move with their feature commit and run only the impacted ones; the full suite runs in dev-ship. CI exists (`.github/workflows/ci.yml`); Tasks 4 and 9 update the `api-*` jobs, none is added. No [OPEN] items remain (R10 docs-freeze exception resolved by owner 2026-11-28: delete only the removed-limiter text in `docs/reference/infra.md` and `docs/reference/public-api.md`).

| # | Task | Depends on | Status |
|---|---|---|---|
| 0 | Baseline: job timings, project-id isolation check, contract blob ids, flaky-lane inventory | none | done |
| 1 | Delete eval-mode code (R5) and one-off test harnesses (R7) | 0 | done |
| 2 | Fakes out: all tests on the emulator, stubs per R4 | 1 | done |
| 3 | `constants.py`, `data/` layer, vendor txn retry, pydantic-settings config (R1-R3) | 2 | done |
| 4 | `usage/`, `auth/` (official Firebase verifiers), `email/` (rate limit removed) | 3 | done |
| 5 | `audio/` and `transcription/` | 3 | done |
| 6 | `sessions/` | 4, 5 | done |
| 7 | `pipeline/`, `tasks/`, `app.py` mode table | 6 | done |
| 8 | `voice/` and `rating/` | 7 | done |
| 9 | Slim `routes/`, `http.py`, `gen_contracts.py`, `dev.sh`, CI (R6, R8) | 8 | done; hosted gates green, see [Hosted gates](#hosted-gates-main-ci-2026-11-29) |
| 10 | Delete shims and old folders; ruff leaf guard; regroup tests; engine-v1 tag | 9 | done except deferred `engine-v1` tag and uv git-subdir spike (see [Hosted gates](#hosted-gates-main-ci-2026-11-29)) |

## Baseline completion

Task 0 evidence: [baseline artifact](code-2026-11-28-2033-baseline.md), committed in `b460b84a`. It records historical CI job timings, exact contract blob IDs at `9267a759`, the flaky-lane inventory, 470 emulator tests passing and a separate passing project-isolation probe, with 97% numerical combined coverage. Its original unit run exposed the stale web rating-schema path moved by 07; `a6b0e944` corrects that test reference while preserving schema equality. The artifact's completion addendum records the corrected unit rerun. Vendor-only retry validation remains explicitly assigned to Task 3.

Task 1 completed in `edb57696`: eval-mode code, temporary engine exports and obsolete test harnesses removed. Focused validation: 381 API, 223 Firestore and 182 engine tests passed; public contracts remain exact against T0. Task 2 completed across `c53842d3`, `a0914817`, `0b8b737a`, and `4d29504e`, with offline generator regression corrected in `d98c4ad6`. Final CI selectors with coverage: 868 unit tests and 1147 serial Firestore/Auth emulator tests passed; combined coverage 96.61% (97% displayed), all 22 contract blob IDs exact against T0. Evidence: [Task 2 aggregate gate](code-2026-11-28-task2-gate.md). Task 3 is complete; fresh hosted CI and later full shipping gates remain pending.

## Task 3 completion

Task 3 completed across `1040012d` (pydantic-settings config), `191bd80d` (SDK transaction retry), `b4fb1668` (models, blobs and persisted paths), and `019c95fe` (Db CRUD and document delegation). Exact evidence is in [settings](code-2026-11-28-task3a-settings.md), [transactions](code-2026-11-28-task3b-transactions.md), [paths](code-2026-11-28-task3c-paths.md), and [documents](code-2026-11-28-task3d-documents.md). Those artifacts record targeted checks, including the 356-test retained transaction/cross-instance gate (335.30s), 329 path/storage tests, 301 CRUD/contract checks and 134 follow-up route/CRUD checks. The same 22 public contract files remain exact against T0 `9267a759`; Ruff and import-linter passed. Emulator hot-document contention timings exceed five minutes in the broad retained race selection; the hosted per-job under-five-minute budget remains unverified, rather than being claimed by these local focused gates. Feature transactions and additional constants move with their feature tasks. Task 4 subsequently completed as recorded below.

## Task 4 completion

Task 4 completed across `a1bb1528` (usage), `c66af9be` (supported Firebase/Google verifiers), `65dc1e03` (email consolidation and limiter removal), and `183d1c34` (key identity/rotation grouping). Evidence: [usage](code-2026-11-28-task4a-usage.md), [auth](code-2026-11-28-task4b-auth.md), [email](code-2026-11-28-task4c-email.md), and [keys](code-2026-11-28-task4d-keys.md). Final key/auth/worker/email gate: 149 passed, including the retained six-writer invariant; unit/contracts: 25 passed. Ruff/import-linter and whole-API collection pass. Public contracts are exact against `65dc1e03`; only the approved R10 descriptions differ from T0. Frozen auth documentation and the 09-owned Terraform email TTL remain the declared cross-tree grep exceptions; 09 also retains stale deployment database env exports. Full shipping/coverage and hosted under-five-minute timing gates remain pending. Task 5 subsequently completed as recorded below.

## Task 5 completion

Task 5 completed in `c6229a3c` (audio) and `cb194098` (transcription). Evidence: [audio](code-2026-11-28-task5a-audio.md) and [transcription](code-2026-11-28-task5b-transcription.md). All former source imports are repointed without old-module shims. Chirp's cohesive SDK implementation remains separately in `transcription/google_chirp.py` because combining it with the provider registry would exceed the approximate 300-line guidance. Explicit application hooks preserve the transcription leaf boundary. Targeted provider/worker/app/cancellation gates, Ruff and import-linter passed; all 23 generated contracts/declarations remain exact against `51dbd64b`. Full shipping/coverage and hosted timing remain pending. Task 6 subsequently completed as recorded below.

## Task 6 completion

Task 6 completed across `245ed379` (6a state/progress and sweeps), `8189d89b` (6b lifecycle transactions, guards and deletion), and `06943311` (6c creation and HTTP use cases). Evidence: [state/sweeps](code-2026-11-28-task6a-state-sweep.md), [lifecycle](code-2026-11-28-task6b-lifecycle.md), and [session routes](code-2026-11-28-task6c-routes.md). The feature owns creation/replay/interview linkage, lazy list/get settlement, cancellation, cleanup scheduling and all listed session transactions. Cohesive `creation`, `publication`, `deletion` and `sweep_scan` modules keep every session module at or below 282 lines; no compatibility module was added.

6c focused verification covers all 330 selected session/interview/contract cases: 329 passed in the broad run, with the remaining stale direct publication-test import corrected and all six ownership cases then passing. Final creation/ownership gate: 43 passed; scoped concurrency/retry/upload gate: 64 passed. Ruff, import-linter, whole API collection (1975/1977; two deselected), and both generators pass; all 23 generated contracts/declarations are byte-exact against `51dbd64b`. Emulators were shut down cleanly. The implementation/evidence commit is `0694331130a03f45631fb819a015bd7e2d795a89`.

**Task 6 handoff (historical): Task 7.** The remaining retry HTTP use case explicitly belongs to Task 7: it directly calls `begin_run` and owns retry-step queue/state handling and staged-upload checks, so extracting it in Task 6 would introduce a routing/pipeline dependency into sessions. Task 7 already owns `retry_step`, pipeline startup, queue/worker and the app mode table. Existing repository delegates retire in Task 10. Sub-project review, full lanes/aggregate coverage and hosted under-five-minute CI timing remain pending; this checkpoint does not claim those gates.

## Task 7 completion

Task 7 is complete across five implementation/evidence commits:

| Batch | Commit | Evidence |
|---|---|---|
| 7a queues and error mapping | `e1c72ec7e74e94c43d107320fecafbb905579d1f` | [queues/errors](code-2026-11-28-task7a-queues-errors.md): 368 targeted tests |
| 7b runner, claims and handler table | `11e34b0171e974e7463ce1904af4eba11c464827` | [runner/claims](code-2026-11-28-task7b-runner-claims.md): 913 targeted tests |
| 7c pipeline execution and presets | `bd25df0340abe4c147f3b2fab1634b5b586ac408` | [pipeline execution](code-2026-11-28-task7c-pipeline-run.md): 511 focused API, 114 seam/rating and 94 engine cases |
| 7d automatic/manual starts and retries | `4b5d3e4853d80e8fcda0098ad1fa091d8c962869` | [starts/retries](code-2026-11-28-task7d-pipeline-start.md): 563 focused, 17 extra and 4 direct-creation cases |
| 7e service-mode registration table | `ced813d48fd6c52eac55ea6b5cce8dda543d3f60` | [service modes](code-2026-11-28-task7e-service-modes.md): 492 focused cases; final 11-case matrix also passes against the original app |

The pipeline owns execution/preset wiring, explicit start/retry use cases and their single Db transaction implementations. Tasks owns the queue/error mapping, runner/claims, hidden routes and sole seven-kind handler table; handlers and lifecycle advancement are injected by app composition. One service-mode table preserves the public API/worker/combined routers, voice relay behavior, startup key policy and route/dependency order. The temporary Engine.validate API and adapters/validated.py are removed. The redundant API report.local.schema.json is removed; engine consumers use the canonical output schema and actual engine validator. No replacement schema or validation implementation was added.

Final 7e proof: **492 passed, 62 existing websocket/uvicorn deprecation warnings in 22.04s**; Ruff clean; import-linter **3 kept, 0 broken**; API collection **1999/2001 (2 deselected)**. Both API generators and web generation pass. All **23 generated files are byte-identical to 51dbd64b**, including both TypeScript declarations. Config validation and HTTP middleware implementations retain their previous behavior. The evidence counts above describe overlapping targeted gates, not a full-suite total or coverage claim.

## Task 8 completion

Task 8 completed across three implementation/evidence commits:

| Batch | Commit | Evidence |
|---|---|---|
| 8a rating validation and schema | `485fee64` | [rating](code-2026-11-28-task8a-rating.md) |
| 8b voice providers and configuration | `021b12c6` | [providers](code-2026-11-29-task8b-voice-providers.md) |
| 8c interview lifecycle, sweeps and scenario loading | `31f2fcab9f21e7a30651381c1141cb1cc8716c51` | [interviews](code-2026-11-29-task8c-interviews.md) |

Rating schema construction still comes from `Engine.protocol()` at startup; API ships no rating schema file. Provider selection/configuration, fixture voice, prompt construction and SDK mapping have one owner. The interview feature owns create/end rules, settlement/refunds, delayed sweeps, scenario loading/public projection and explicit Db reservation/transition/connection-guard transactions. Repository delegates remain until Task 10. Routes keep HTTP models/decorators/projection until Task 9; no old interview jobs or scenario forwarding module remains.

Accepted R1/rule-2 layout reconciliation: five implementation files `voice/{interviews,providers,relay,gemini_live_vertex,clock}.py` at 295/268/488/165/41 lines, plus the existing 83-line provider protocol/event `__init__.py`. Scenario loading fits in interviews. Gemini+providers would be 433 lines; clock+relay 529 (clock+providers 309). Shared protocols preserve provider dependency direction. Relay stays cohesive at 488 lines so mutable connection/session state is not spread over helper files. This replaces the literal three-file target with named, justified exceptions, without adding an abstraction or shim.

Final exact-source focused gate: **353 passed, 1 deselected, 62 existing websocket/uvicorn warnings in 80.42s**. Additional refund/interview/cross-instance invariants: **31 passed, 109 deselected in 15.53s**. Direct clock-order/API/sweep gate: **60 passed in 9.66s**. Fourteen moved function bodies match their prior AST after explicit Db/path/constant normalization. Ruff and import-linter pass (**3 kept, 0 broken**); API collection **2004/2006 (2 deselected)**. Both API generators and web generation pass; all **23 contracts/declarations remain byte-identical to 51dbd64b**. The earlier transient reconnect-duration observation did not recur; production relay/clock timing is unchanged. Both reused local emulators shut down gracefully.

**Task 8 handoff (historical): Task 9 HTTP/routes, tooling and CI.** Existing repository delegates and adapter/storage composition retire in Task 10. Full lanes/aggregate coverage, independent whole-sub-project review, hosted under-five-minute timings and final tag remain pending. No owner-only blocker. Continue this existing linked worktree/branch only; the checkpoint fast-forward push to existing refactor/revamp is authorized, with no PR, deploy, new branch/worktree, force push or tag.

## Task 9 implementation and local acceptance

Task 9 implementation is complete locally; its hosted R8 acceptance remains open.

| Batch | Commit | Evidence |
|---|---|---|
| 9a HTTP middleware and documentation routes | `0af61d31` | [HTTP](code-2026-11-29-task9a-http.md) |
| 9b recording and transcript input routes | `cbec53f4` | [input routes](code-2026-11-29-task9b-input-routes.md) |
| 9c rating and email routes | `01da6d6a` | [rating/email](code-2026-11-29-task9c-rating-email.md) |
| 9d offline contract tooling, local dev and CI | `604edf64` | [tooling/CI](code-2026-11-29-task9d-tooling-ci.md) |
| Reduced redundant race stress | `855385ad` | [race load](code-2026-11-29-0052-task9-race-load.md) |
| Auth fixture isolation and bounded emulator workers | `bd3fe740` | [parallel execution](code-2026-11-29-0107-task9-parallel.md) |

Routes delegate to feature use cases; `http.py` owns shared HTTP behavior. The unshipped `api/tools/gen_contracts.py` replaces package generator entrypoints. Combined dev mode starts Firestore/Auth from one configurable Firebase path, mints official emulator tokens and completes upload through report generation. CI retains unit/emulator/rules/coverage/image, coverage gate 94 and the required-job gate; the quarantine lane/marker is gone. Actionlint and four required-gate regression cases passed in the recorded Task 9 gate.

The initial [serial timing](code-2026-11-29-0042-task9-timing.md) was **543.47 s**. Redundant stress rounds/writer counts were reduced while preserving all six deterministic input orders, actual direct/HTTP concurrent calls and stored/queued/counter/owner invariants. Mutable Auth accounts became fixture-owned before enabling **two workers in the same emulator job**. No additional CI job or exclusion was introduced. Subsequent complete local emulator invocations measured **167.46/169.31 s**. The final post-cutover measurement is recorded below. These measurements establish local results only: hosted setup/upload, every `api-*` duration and the required critical path remain unverified until a future PR runs CI.

## Task 10 implementation and independent review

| Batch | Commit | Evidence |
|---|---|---|
| 10a provider/blob package retirement | `1b22984e` | [provider/storage](code-2026-11-29-task10a-provider-storage-retirement.md) |
| 10b explicit Db cutover and repository removal | `4a18eb6e` | [explicit Db](code-2026-11-29-task10b-explicit-db.md) |
| 10c leaf/ownerless vendor lint and API README | `de7aaa59` | [lint/docs](code-2026-11-29-task10c-lint-docs.md) |
| Voice checkpoint/guarded settlement correction | `76c6018a` | [race correction](code-2026-11-29-task10-voice-checkpoint.md) |
| 10d final feature test ownership and full local gate | `9aaea469` | [final gate](code-2026-11-29-task10d-tests-gate.md) |

`repo/`, `adapters/`, `storage/`, `jobs/` and their delegating shims are removed. Source, tooling and tests use explicit `Db` and canonical feature functions. Four import-linter contracts enforce engine/leaf boundaries; Ruff bans ownerless symbols with only the declared narrow sweep/data-test exceptions. Actual invalid-import and symbol probes fail as expected; no custom import-graph test was added. Feature tests replace the old repository/task-number files; exact case/parameter/marker multiset and all **1232** top-level test-function AST instances are preserved after helper-import normalization. `9aaea469` changes tests/evidence only, with production source unchanged from `76c6018a`.

The separately confirmed preexisting relay race is fixed in `76c6018a`: cancellation drains a periodic checkpoint's underlying writer, final progress and settlement share the current-connection transaction, and terminal/stale-lease writes cannot overwrite it. Three real-Firestore cases went **red → green**; **124 impacted cases** passed; the original unchanged reconnect test passed **5/5** repetitions. This resolves the sole failure recorded in the historical 10b artifact without relaxing its assertions or timings.

Final exact local CI selectors at `9aaea469`: **814 unit passed, 13.48 s wall**; **1209 Firestore/Auth passed, 168.45 s wall**; combined statement coverage **96.9217238346526%** (6612/6822; gate 94 passed). A separate fresh dual-emulator quickstart passed in **25.40 s**. Full Ruff and **4 import-linter contracts** pass; offline generation/check passes; all **23 contracts/declarations are byte-identical to R10 baseline `51dbd64b`** (only the approved two email-description changes versus T0 `9267a759`). No live-provider run is claimed.

Independent whole-06 [review](review-2026-11-29-0143.md): **PASS locally**, with Security, Bug Hunter and Architect all PASS on frozen production-scope diff `9267a759...76c6018a`; no must-fix findings or non-blocking notes. The final test regroup is accounted for by exact case/marker and AST parity and the final local gate. This is a sub-project review, not the eventual full integration-branch review or shipping acceptance.

Remaining acceptance stays open: fresh hosted `api-unit`, `api-emulator`, `api-rules`, `api-coverage`, `api-image` and `required` outcomes; all hosted API jobs under five minutes and the required critical-path budget; the **post-merge** uv git-subdirectory/workspace spike and owner report; then `engine-v1` on the merge commit. No tag, publish or production-setting change is authorized by this checkpoint. 09 still owns Firebase/config relocation, stale deployment database exports and Terraform `email_rate_ttl`; preexisting auth/verifier references in frozen architecture/reference/testing docs remain declared cross-ownership exceptions. These do not imply old API implementations remain.

**Next implementation: 08 Web on the real stack, Task 1** (per-test migration checklist, counts and timings). 06's local combined-stack handoff is ready; hosted/post-merge obligations above remain tracked. Continue the existing linked `refactor/revamp` worktree. This checkpoint permits only the authorized fast-forward push to the existing branch; no PR, deployment, new branch/worktree, force push, tag or default-branch change.

## Task 0 — Baseline
What it is / what it means: Record numbers and fixed points later tasks are judged against. The phase-0 spikes (2: Admin SDK with Auth-emulator tokens; 5: CI job merge) already ran and the owner decided (D-A, D-C); this task consumes those decisions, it does not re-run them. PRD T0, O1, O3, D3, R8.
What changes at a high level: Nothing in product code. Time the `api-unit` and `api-emulator` jobs and local runtimes; re-check the unit/emulator split on the new layout as a note for the owner (two jobs stay regardless). Check per-test Firestore-emulator project-id isolation (two projects, same doc path, no cross-visibility). List what the `api-flaky` lane and `flaky` marker contain, so Tasks 3 and 9 know what to delete. Note the git blob ids of `api/openapi.json`, `docs/contracts/public/**`, `web/src/api/schema.d.ts` and the T0 sha.
Done when: findings are recorded and reported to the owner; a throw-away isolation probe test (inside `api/tests/`, deleted afterwards) passes; contract blob ids and the flaky-lane list are recorded.

## Task 1 — Delete eval-mode code and one-off test harnesses
What it is / what it means: Eval left this repo in 03, so its prod-path hooks go first (smallest code, lowest risk). One-off review harnesses and docs-grep tests go with it (audit #3/#4, rule 17). PRD R5, R7, T1.
What changes at a high level: Remove `eval_mode`/`EVAL_MODE`, `RunDoc.eval`, `EvalRunInfo`, `EvalGold/EvalSessionInfo`, `reject_eval_write`, `eval_session_input_sha256`, the `create_run(is_eval, eval_spec)` arguments, `EvalDisabled`, `engines.eval_snapshot/resolve_engine`, the drift guard, the first-run skip, and the run-adapter route override; remove its five temporary engine public exports `EFFORTS`, `combo_routes`, `load_models`, `models_path`, `resolve_preset` from `public.py` (and therefore the package root), with their tests (`test_eval_*`, `test_start_run_eval`, `test_engine_registry`). Also delete `test_fuzz_review.py`, `test_schemathesis_smoke.py`, the `hypothesis` dependency, and the docs-grep tests (`test_logging_docs.py`, `test_engine_errors_doc.py`, `test_usage_limits_docs.py`; `test_internal_docs.py` only if it just greps docs). Prod `params` stay equal to today's.
Done when: the eval grep (`EVAL_MODE|eval_mode|is_eval|EvalRunInfo|EvalDisabled|eval_snapshot`) returns 0 in `api`; the five temporary eval-only names are absent from engine public exports and API imports; impacted run, first-run and start-run tests pass; deleted files and `hypothesis` are gone; contract diff against the T0 sha is empty.

## Task 2 — Fakes out
What it is / what it means: Swap the test backend before touching the data code, so "test on the emulator" and "rewrite the transactions" are separate steps. PRD R4, D2, D3, D7, O2, O4.
What changes at a high level: `tests/conftest` and a new `tests/helpers/` run every data-touching test through the existing `FirestoreRepo` on the emulator, fresh project id per test, with a clear "Needs emulator" message. Delete `FakeRepo`, the parity test, `[fake]` twin params and `FAKE_*` fixtures, `MemoryRateStore`, and the adapter fakes. Add the R4 stubs: `LocalBlobStore` (slimmed `storage/fake.py` plus signed-URL routes), `InProcessQueue`, `RecordingSender`, fixture STT, fixture voice, and the engine `FixtureClient` via public `make_client` (stub mode runs the real engine). `[fail:*]` titles become one `stub_hint`, honoured only when `ADAPTERS=stub`. Delete `test_acceptance_checklist.py`. Add a test that boots the app with the PR-preview settings and runs a session to `report_ready`. Auth is untouched here: tests keep the current fake-auth path until Task 4 replaces it (the custom verifier cannot accept emulator tokens).
Done when: the fake-class grep (`FakeRepo|FakeBlobStore|FakeEvaluation|FakeStt|FakeVoice|FakeEmailSender|FakeAuthLinks|MemoryRateStore`) returns 0 in `api`; the whole api suite passes on the emulator locally and in `api-emulator`; the PR-preview-settings test passes; contract diff empty.

## Task 3 — Constants, data layer, vendor retry, settings
What it is / what it means: Write the data logic once, with the owner check inside, one place for names and paths, and the vendor library for retries and config. PRD R1 (config), R2, R2a, R2b, R3, D1, D8, T3.
What changes at a high level: Add `constants.py` (collection names, blob key templates, 300 MB / 1 s / 500 KB, 20 min fallback, state names, task kinds, retry/lease numbers, header names). Add `data/{store,paths,docs,models,blobs}.py`: `get_doc/set_doc/update_doc/create_doc/query`, `in_transaction` as a thin wrapper over the vendor transaction and `Retry(Aborted)`, `paths.py` as sole path composer, the 42 single-doc wrappers, the 500 KB inline-or-blob rule, and the separately named ownerless functions (`get/set/update_unowned_doc` for eval; `query_unowned` is the one cross-user read, also used by sweeps). `uid` stays required in owned functions. Delete the custom retry rounds, jitter, per-uid locks and contention helpers, plus tests that only exercise them. `config.py` becomes pydantic-settings `BaseSettings`; delete `FIRESTORE_DATABASE`/`firestore_database`; shrink `test_config.py`; one `CONFIG_ROOT`. `FirestoreRepo` delegates to the new layer so no caller changes. `test_repo_contract` and `test_firestore_cross_instance` are the oracle first, then `test_repo_contract` becomes emulator-only `tests/data/` tests.
Done when: `tests/data/` passes, including a foreign-uid `NotFoundError` test per collection, a `create_doc` conflict test, and an ownerless-skips-owner-check test; cross-instance test passes on vendor retry; settings tests cover defaults, one required var, one bad value; `FIRESTORE_DATABASE` grep returns 0; no caller changed; contract diff empty.

## Task 4 — `usage/`, `auth/`, `email/`
What it is / what it means: The three small features go first. Auth moves to official tools (rule 17, owner D-A); the email rate limit is removed entirely (owner, R10). PRD R1, R5b, R10, D5, T4.
What changes at a high level: `usage/{limits,charge}.py` from limits, caps, charging and usage txns. `auth/{verify,deps}.py`: Admin `verify_id_token` for user tokens and `google.oauth2.id_token.verify_oauth2_token` for Cloud Tasks OIDC; delete `IdTokenVerifier`, `OidcVerifier`, the cert cache, `AUTH_MODE` and `Bearer test:<uid>`; `email_verified` is one claim check if required; `deps` holds `current_user`, API-key parse and rotate txn. Test helpers mint real Auth-emulator tokens (REST sign-up), tests set `FIREBASE_AUTH_EMULATOR_HOST` and are emulator-marked; the `api-emulator` job starts `--only firestore,auth` (needs 02's emulator block). `email/service.py` only; delete `rate.py`, `build_email_rate_store`, limiter wiring in `app.py`/`routes/auth_email.py` (reset keeps always-`202`), `client_ip_trusted_hops`, `.env.example` line, the two infra/public-api doc passages (the one owner-approved exception to the docs freeze: delete only the email-rate-limit / client-IP text in `docs/reference/infra.md` and `docs/reference/public-api.md`; no other docs edits), and `--proxy-headers --forwarded-allow-ips` in `docker-entrypoint.sh` if the `request.client` grep finds no other reader. Delete `test_email_rate.py` and trim the affected route and config tests. Regenerate contracts; only the two auth-email description strings may change. Tests move to `tests/{usage,auth,email}/`.
Done when: usage, auth and email tests pass at new paths with real emulator tokens; `git grep -nE "AUTH_MODE|test:|IdTokenVerifier|OidcVerifier"` and the R10 grep (`rate_store|RateStore|EmailRateLimiter|email_rate|client_ip|CLIENT_IP_TRUSTED|check_reset|check_verify`) return 0 in `api`, `docs`, `web`, `infra`; `auth/` and `email/` at most 2 files each; contract diff limited to the R10 strings.

## Task 5 — `audio/` and `transcription/`
What it is / what it means: Audio rules and the speech-to-text path, merged with the STT files 04 moved into `api/`. PRD R1, R2b, T5.
What changes at a high level: `audio/{rules,ffmpeg,validate}.py` from `audio.py`, `audio_child.py`, `jobs/validate.py` and upload-limit rules. `transcription/{transcribe,providers,transcript}.py` (providers = Chirp, fixture, registry, select; transcript store and parsers; languages). `transcription/` is a leaf module: explicit settings and clients, no imports from `routes/`, `sessions/`, `pipeline/`. Byte literals come from `constants.py`. Tests move to `tests/{audio,transcription}/`.
Done when: audio, validate, STT-provider and transcribe tests pass at new paths; the literals grep (300 MB, 500 KB, `uploads/`) no longer hits these folders; contract diff empty.

## Task 6 — `sessions/`
What it is / what it means: The audio-to-report session lifecycle gets one folder, with transactions written once on top of `in_transaction`. PRD R1, R2, T6.
What changes at a high level: `sessions/{state,lifecycle,sweep}.py` from `jobs/machine.py`, `progress.py`, `stale.py`, `sweep.py`, `alive.py`, `delete.py` and the session txns (`cancel`, `fail_stale`, `transition`, `confirm_speaker`, `publish_report`, `discard_failed_upload`). The `FirestoreRepo` versions are the source of truth; business logic in `routes/sessions.py` moves here. Cross-user reads use `query_unowned` only in sweeps. Session state names defined once. Tests move to `tests/sessions/`.
Done when: session, cancel, delete, stale and sweep tests pass at new paths on the emulator; no `sessions/` src file over about 300 lines; contract diff empty.

## Task 7 — `pipeline/`, `tasks/`, app mode table
What it is / what it means: Evaluation runs and the task queue, with the hand-registered 7 task kinds replaced by one table. PRD R1, R2b, D6, T7, hand-off 05.
What changes at a high level: `pipeline/{run,start,presets}.py` calling `Engine.load/run/check_input/protocol` only (`start_run`/`start_first_run`/`retry_step` txns move here; `adapters/validated.py`, `coded_span.py`, `engines.py` deleted; retire the temporary `Engine.validate` API fake-validation seam with the validated adapter and remove its callers). `tasks/{queue,runner,handlers,errors}.py` plus `tasks/routes.py`; `handlers.py` is the kind-to-handler table; `InProcessQueue` ships here; claim logic in the runner. `app.py` becomes the factory plus one mode table. Re-check `schemas/report.local.schema.json` against `Engine.output_schema()` and drop it if redundant. `tasks/` is a leaf module. Tests move to `tests/{pipeline,tasks}/`.
Done when: run, retry, first-run, claim and worker tests pass at new paths; an `InProcessQueue` test passes; stub-mode run uses the real engine with the fixture client; no `Engine.validate` method or API callers remain; mode-table tests pass; contract diff empty.

## Task 8 — `voice/` and `rating/`
What it is / what it means: Interviews and rating validation. PRD R1, O6, D10, T8.
What changes at a high level: `voice/{relay,providers,interviews,gemini_live_vertex,clock}.py` plus shared protocol/event `__init__.py`; interview lifecycle, sweep and scenarios in `interviews.py` (see Task 8 completion for named size/cohesion exceptions). `rating/validate.py` is the moved rating code, which 04 already made build its schema from `Engine.protocol()` at startup (no `rating.schema.json`); 06 adds no new schema logic. Tests move to `tests/{voice,rating}/`.
Done when: voice, interview and rating tests pass at new paths; the existing 04 test showing the rating schema comes from `Engine.protocol()` still passes at the new path; `git ls-files api | grep rating.schema.json` is empty; `voice/` matches the reconciled Task 8 layout and named exceptions above; contract diff empty.

## Task 9 — Routes, `http.py`, `gen_contracts.py`, `dev.sh`, CI
What it is / what it means: Finish the HTTP layer and the local and CI tooling. PRD R1, R6, R8, R9, D4, D9, D11, T9, hand-off 08.
What changes at a high level: `routes/<resource>.py` hold HTTP only; path, method, `operation_id` and model names explicit in decorators. `http.py` takes middleware, request id, body limit, client info and error handlers. `contracts.py`/`openapi.py` move to `api/tools/gen_contracts.py`; CI and README commands updated. `api/scripts/dev.sh` starts Firestore and Auth emulators from one `FIREBASE_CONFIG` path variable, then runs combined mode with `ADAPTERS=stub` and `FIREBASE_AUTH_EMULATOR_HOST` (no `AUTH_MODE`); `--check` and `--quickstart` kept, quickstart mints an emulator token and runs upload to `report_ready`. In `ci.yml`: keep `api-unit`, `api-emulator`, `api-rules`, `api-coverage` (gate 94), `api-image`; regeneration step uses the new tool; drop `api-flaky` and the `flaky` marker (real failures fixed, race-only tests deleted), including its entry in the `required` job `needs:` and in `scripts/ci/required_gate.py`. Each `api-*` job stays under 5 minutes.
Done when: `dev.sh --quickstart` passes with both emulators; `test_combined_integration` and the PR-preview-settings test pass; the CI regeneration diff is empty and contract files differ from the T0 sha only by the R10 strings; `actionlint` passes on `ci.yml`; `git grep api-flaky` is 0; every `api-*` job under 5 minutes.

## Task 10 — Final cleanup, regroup, engine-v1 tag
What it is / what it means: Remove everything transitional, prove the acceptance criteria, hand off to eval (10). PRD T10, AC, R2b, R7, hand-off 10.
What changes at a high level: Delete empty `repo/ adapters/ storage/ jobs/` and every delegating shim. Enforce the leaf rule by extending 04's ruff `banned-api` config with per-file-ignores (or `import-linter` if ruff cannot, recording which): `data/ auth/ tasks/ transcription/` import nothing from `routes/ sessions/ pipeline/`, and the ownerless names are banned in `routes/` and feature folders; no custom import-graph test. Final test regroup: `tests/` mirrors src, no `test_t*`, no task or spec ids in names, root holds only app-level files and `conftest.py`. Update `api/README.md` (emulator prerequisites, `dev.sh`). Run the full gate in dev-ship and record before/after job times for the PR description. After 06 merges, re-run phase-0 spike 3 (uv git-subdirectory deps with `workspace=true`) on the post-06 layout and report to the owner; then create and push git tag `engine-v1` on the merge commit.
Done when: AC greps (fakes, auth/`FIRESTORE_DATABASE`, eval, R10, literals) return 0 or hit only named files; ruff leaf and ownerless checks pass (confirm once by hand that a deliberate violation is flagged; no committed test); in-process queue test and 04 boundary guard pass; ruff clean; coverage at least 94; all `api-*` jobs green; contract files unchanged against the T0 sha except the R10 strings; spike 3 result reported and tag `engine-v1` exists.

Owner-only: read the Task 0 timing note and the Task 10 spike 3 result and decide any fallback. Install `firebase-tools` (Java present) on dev machines to run the emulator tests locally. Optionally delete old `email_rate` docs in Firestore (data may be deleted; TTL policy removal is 09).

## Hosted gates (main CI 2026-11-29)

Green main CI run [https://github.com/Onolys/onolys/actions/runs/46311752252](https://github.com/Onolys/onolys/actions/runs/46311752252) (`bb052d99`, all 12 jobs success). Recorded in 00-readiness Task 9.

| Job | Duration | < 5 min | Link |
|---|---|---|---|
| `api-unit` | 30 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141499517617) |
| `api-emulator` | 2 m 01 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141499517592) |
| `api-rules` | 25 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141499517597) |
| `api-coverage` | 9 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141500123408) |
| `api-image` | 1 m 14 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141499517555) |
| `required` | 5 s | yes | [job](https://github.com/Onolys/onolys/actions/runs/46311752252/job/141500643585) |

Critical path (guards start to `required` end): about 4 m 03 s (21:22:09 to 21:26:12), set by `web-e2e`. The `required` budget check prints only on `pull_request` events (`scripts/ci/required_gate.py`), so the push run prints nothing; the latest PR run with real jobs ([46275178803](https://github.com/Onolys/onolys/actions/runs/46275178803)) printed `PR required path so far: 147.4s + 10s completion reserve (target 270s, limit 300s)`.

Still deferred (not agent-reachable or by decision): `engine-v1` tag (SP05 pins by SHA per eval repo) and the post-merge uv git-subdir spike report stay open.
