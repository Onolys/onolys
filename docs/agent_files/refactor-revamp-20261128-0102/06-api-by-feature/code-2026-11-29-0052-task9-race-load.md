# Task 9 redundant emulator race load — 2026-11-29 00:52 UTC

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`; clean starting commit `827a14de`. Scoped test-only batch. Read project AGENTS, mission, coding rules, 06 PRD/TASKS and Task 9 timing evidence; followed dev-code as the implementing worker. Parent owns review, tracking and any later shipping. No branch/worktree creation, push, PR, deploy, tags, hosted CI, cloud/provider calls, product timing changes, schema changes, fixture changes or CI changes.

## Preserved behavior and reduced work

| Cases | Before | After and retained assertions |
|---|---|---|
| First-run input order | Six permutations × four rounds × sequential/concurrent = 48 sessions | All six deterministic sequential orders once, plus one separate barrier-synchronized three-input race. Every case keeps exactly one stored/queued run, matching run IDs, running state and `(active_runs, daily_runs) == (1, 1)`. Scheduler-driven completion order is not determined by submission permutations. |
| First-run HTTP race | Six submission permutations × two rounds; up to 200 immediate requests per HTTP participant | One true three-way barrier race with real Auth-emulator credentials and real HTTP rating/speaker requests alongside transcription completion. Every initial rating response must be 202. Speaker 409 must be `invalid_state`; retry it once after all initial participants complete, when the committed transcript is visible. Final speaker response must be 202. Keep all stored/queued run and counter assertions; add a post-response identical-confirm replay and assert those invariants again. No polling or sleeps. |
| Feature/repository per-kind daily caps | Six competing reservations at cap three, independently for eval/interview | Seed two reservations, then synchronize two competing writers for the final slot. Preserve cap-three boundary, one success/one refusal and stored count three at both layers. Feature tests retain distinct `daily_cap_reached` and `interview_cap_reached`; repository tests retain `day_cap`. |
| Mixed-kind quotas | Eight feature or six repository attempts | Four synchronized writers: two eval and two interview attempts, each kind capped at one. Preserve independent per-kind success/refusal and stored counters; feature test now explicitly requires both outward refusal codes, and both layers assert only eval occupies an active slot. |
| `reserve_run` daily/active limits | Six competing writers each | Seed up to one remaining slot and synchronize two competing writers. Preserve daily cap three / active cap two, successful/refused outcomes and stored counters; add stored active/daily count equality in the active-limit test. |
| Interview linkage | Six writer threads | Two synchronized writers, retaining one `linked`, one `already_linked` and one stored session; also assert the interview points at that session. Future results propagate worker exceptions to pytest. |
| API-key rotation | Six writers | Two synchronized writers; keep exactly one active key, matching active-key lookup, and revoke assertion. Owner/collision assertions remain in adjacent unmodified tests. |
| Interview creation | Eight writers | Two synchronized writers; keep one success/one `open_exists`, one open interview, one reservation, and capped-user/no-write assertions. |
| Concurrent release (first-run and charging) | Six/four writers | Two synchronized writers targeting the same run while another run remains counted. Keep exactly-once refund/slot invariants and the charging test's stored return answers. |
| Cross-instance idempotency | Sixteen writers round-robin over three clients | One simultaneous writer per each of the three independent Firestore clients, same key/document. Keep one true winner, remaining false losers and exception propagation. |

All modified races still perform real concurrent calls against shared Firestore records. Barriers synchronize initial attempts; they do not replace transactions or serialize calls. These tests assert outcomes/invariants, not probabilistic stress coverage. Test markers and CI selections remain unchanged; no guarantee moves to nightly. Existing two-writer manual/automatic starts, quota boundaries, owner/error tests and low-level transaction-retry tests remain intact.

## Test-first baseline and commands

There is no product behavior change or new failing functional requirement. Before editing tests, ran their existing high-load cases successfully on the real Firestore and Auth emulators, reproducing the excessive runtime. No synthetic failing assertion or replacement mock backend was added.

Environment matches the preceding timing artifact: Python 3.12.3, uv 0.13.4, pytest 9.2.0, pytest-cov 7.1.0, coverage 7.17.3, Node 22.23.4, Java 21, Firebase CLI 15.37.0, Firestore emulator 1.22.0. Existing synced dependencies were reused. Every run uses `COVERAGE_CORE=sysmon`, `--durations=25 --cov=api/src --cov-report=`. All logs, `/usr/bin/time` records and coverage files are namespaced under `/tmp/onolys-task9-redundant-827a14de/`.

The baseline selection covers seven files (all changed files except charging), selecting:

```text
race_all_orders or race_over_http or parallel_reserve or concurrent_reservations or concurrent_attempts or link_is_atomic_under_a_race or leaves_one_active_even_under_concurrency or concurrent_interview_creates or concurrent_put_idempotency
```

It also selects the unchanged cross-instance quota invariant. A second pre-edit run covers `pipeline/test_first_run.py::test_concurrent_release_hands_the_slot_back_once` and `usage/test_charge.py::test_double_release_refunds_once_with_another_run_counted`. The post-edit focused run covers all eight changed files with the same selector extended by `race_inputs or concurrent_release_hands or double_release_refunds_once`.

```bash
export PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64

# Each invocation is wrapped by /usr/bin/time -f '... wall=%e user=%U sys=%S maxrss_kb=%M exit=%x'
# with its -o path under the task directory; stdout/stderr go to the matching .log.
env COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/focused.cov \
  /tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest api/tests/pipeline/test_first_run.py api/tests/usage/test_caps.py api/tests/usage/test_charge.py api/tests/test_repo_contract.py api/tests/sessions/test_interview_link.py api/tests/auth/test_keys.py api/tests/voice/test_transactions.py api/tests/test_firestore_cross_instance.py -k "race_all_orders or race_inputs or race_over_http or parallel_reserve or concurrent_reservations or concurrent_attempts or link_is_atomic_under_a_race or leaves_one_active_even_under_concurrency or concurrent_interview_creates or concurrent_put_idempotency or concurrent_release_hands or double_release_refunds_once" --durations=25 --cov=api/src --cov-report='

# Exact serial CI emulator lane; only output locations differ from CI.
env COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/emulator.cov \
  /tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest api -m "firestore and not live and not nightly" --durations=25 --cov=api/src --cov-report='
```

| Run | Result | Pytest | Complete wall |
|---|---|---:|---:|
| Pre-edit main focused cases | 20 passed, 171 deselected | 219.74 s | 226.42 s |
| Pre-edit release cases | 2 passed | 12.41 s | 18.99 s |
| Post-edit focused cases | 23 passed, 182 deselected | 54.71 s | 61.22 s |

The extra post-edit collected test separates direct concurrency from the six sequential orders. The pre-edit focused pytest totals sum to 232.15 s versus 54.71 s after (177.44 s / 76.4% lower). Baselines used two fresh emulator invocations while the combined after run uses one, so summed wall totals include different startup costs; neither is a hosted CI measurement. Actual timings vary with emulator transaction lock/retry scheduling.

## Exact full-lane result and remaining gate

The explicitly requested full serial CI emulator selector passes: **1198 passed, 821 deselected, 62 existing warnings in 338.22 s**, complete wall **346.35 s**, user 303.87 s, sys 42.53 s, max RSS 528308 KiB, exit 0. The extra collected case accounts for the increase from 1197; exclusions are unchanged. It covers every modified file, existing combined integration and the preview-settings flow. Normal emulator shutdown completed; the pre-existing ignored `firestore-debug.log` was restored. No coverage-core warning occurred.

Compared with the prior exact lane at `604edf64` (recorded at starting commit `827a14de`): pytest **535.31 → 338.22 s**; complete wall **543.47 → 346.35 s**, a **197.12 s / 36.3%** wall reduction. This is two local measurements, with transaction scheduling variability, rather than a hosted performance guarantee.

The local invocation remains **46.35 s over five minutes**, before hosted setup/upload costs. This batch is complete as a verified test-load reduction; **Task 9 and R8 timing remain unresolved**. No TASKS status is changed. Within this scope the serial lane does not meet the gate. A separate authorized, measured isolation-aware parallel execution experiment (xdist or independent emulator shards) remains a candidate; neither is established safe or fast by this batch. Shared Auth-account clearing and fixed emulator ports described in the preceding timing artifact still require care. Keep the fixed two top-level test jobs and all real emulator guarantees; no hosted timing is claimed.

Full-lane slowest calls:

```text
6.77s pipeline/test_start_run.py::test_manual_start_vs_auto_first_run_exactly_one_run
6.31s pipeline/test_start_run.py::test_two_concurrent_manual_starts_exactly_one_wins[awaiting_input]
4.39s pipeline/test_first_run.py::test_race_over_http
4.28s pipeline/test_start_run.py::test_two_concurrent_manual_starts_exactly_one_wins[failed]
4.06s usage/test_caps.py::test_parallel_reserve_mixed_kinds_each_capped_independently
4.04s test_repo_contract.py::test_parallel_reserve_mixed_kinds
4.04s test_repo_contract.py::test_cap_txns_survive_contention[exc0]
3.69s usage/test_daily_caps.py::test_past_the_old_monthly_count_but_under_the_daily_cap_still_reserves[eval]
3.00s pipeline/test_run.py::test_post_runs_state_and_input_checks
2.59s audio/test_integration.py::test_real_ffmpeg_transcode_to_16k_mono_flac_and_stt_gets_audioref
2.42s pipeline/test_first_run.py::test_race_inputs_concurrent
```

The complete 25-call report is in `emulator.log`. Remaining two-writer races carry distinct behavior, rather than redundant high writer counts. No product retry/backoff, timeout or timing value was shortened.

## Fresh unit lane, coverage and static validation

Ran the unchanged exact CI unit selector after the emulator measurement (no competing test process during measured emulator runs): **818 passed in 13.29 s**, complete wall **15.56 s**, user 22.06 s, sys 1.69 s, max RSS 324608 KiB, exit 0.

```bash
env COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/unit.cov \
  uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=

env COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/combined.cov \
  uvx --from coverage==7.17.3 coverage combine --keep \
  /tmp/onolys-task9-redundant-827a14de/unit.cov \
  /tmp/onolys-task9-redundant-827a14de/emulator.cov
env COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/combined.cov \
  uvx --from coverage==7.17.3 coverage report --fail-under=94
env COVERAGE_FILE=/tmp/onolys-task9-redundant-827a14de/combined.cov \
  uvx --from coverage==7.17.3 coverage json \
  -o /tmp/onolys-task9-redundant-827a14de/coverage.json
```

Fresh combined coverage: **6775 / 6992 statements, 217 missing, 96.89645308924486%**, identical to the preceding baseline and above 94%; gate exit 0. The disjoint lanes execute 2016 tests, up one from 2015 solely because direct concurrency now has its own collected case. The same three tests remain outside the non-live/non-nightly CI selections.

Scoped Ruff check for all eight edited test files: **All checks passed!** `git diff --check` passes. Product source, contracts, configuration, fixtures and workflow paths have zero diff against starting commit `827a14de`; consequently no generator outputs are edited. Existing warnings remain the same 62 websocket/Uvicorn deprecations; Firebase prints its pre-existing missing-rules/multiple-database notices. No rules, image, engine, web, live-provider or hosted CI run is claimed.

Remaining parent work: independent review and any later authorized push; Task 9 timing/Task 10 remain open. No owner-only access is needed for this completed local batch.
