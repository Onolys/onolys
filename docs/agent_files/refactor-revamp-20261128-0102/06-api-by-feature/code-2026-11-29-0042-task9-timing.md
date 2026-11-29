# Task 9 local API verification and timing — 2026-11-29 00:42 UTC

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`. Tested code: `604edf64a51adf5779702d77bfb6a64c81818f4c`; clean starting tree; `git pull --ff-only` returned **Already up to date**. Read project AGENTS, mission, coding rules, 06 PRD R8/Task 9, current CI, T0 baseline, T2 aggregate gate and Task 9d evidence. This is a verification task, with no product/test/workflow edits or TASKS changes; no new branch/worktree, sub-agent, push, PR, deploy, tag or live provider/cloud call.

**Functional and coverage checks pass. The local serial emulator invocation exceeds five minutes: 543.47 s. R8's timing acceptance remains unresolved. Fresh hosted job timing is unavailable until a PR runs CI; this local result neither proves nor measures a hosted job duration.**

## Exact local CI selectors

Environment: Linux, 4 logical CPUs, 7,751 MiB RAM, Python 3.12.3, uv 0.13.4, pytest 9.2.0, pytest-cov 7.1.0, coverage 7.17.3, Node 22.23.4, OpenJDK 21.0.13.1, Firebase CLI 15.37.0 (`/tmp/fbt/node_modules/.bin/firebase`), Firestore emulator 1.22.0, local ffmpeg 6.1.1. CI instead sets up its cached static ffmpeg and hosted runner. `uv sync --frozen --package onolys-api` succeeded. Both pytest invocations set `COVERAGE_CORE=sysmon`; no coverage-core warning was emitted. The commands match current CI markers, workers, duration reporting and coverage flags; only coverage/log output locations are isolated under `/tmp/onolys-task9-timing-604edf64/`.

| Local lane | Result | Pytest time | Complete invocation wall time |
|---|---|---:|---:|
| Unit, xdist 2, coverage | **818 passed** | 13.27 s | **15.51 s** |
| Firestore + Auth, serial, coverage | **1197 passed**, 821 deselected, 62 warnings | 535.31 s | **543.47 s** |
| Fresh dual-emulator `dev.sh --quickstart` regression, separate run | **1 passed**, 9 deselected | 24.82 s | **26.69 s** |

All exit 0. The disjoint CI lanes execute 2015 of 2018 collected tests; the three remaining cases are outside these non-live/non-nightly selections. The separate nightly quickstart is not added to that unique CI count. Emulator warnings are existing WebSockets/Uvicorn deprecations plus Firebase's missing-rules/multiple-database notices; API Admin tests do not exercise client security rules. Firebase stopped its emulators normally. Only local demo namespaces/endpoints were used.

```bash
/usr/bin/time -f 'UNIT wall=%e user=%U sys=%S maxrss_kb=%M exit=%x' \
  -o /tmp/onolys-task9-timing-604edf64/unit.time \
  env COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-task9-timing-604edf64/unit.cov \
  uv run --no-sync --package onolys-api pytest api \
  -m 'not live and not firestore and not nightly' \
  -n 2 --durations=25 --cov=api/src --cov-report=

/usr/bin/time -f 'EMULATOR wall=%e user=%U sys=%S maxrss_kb=%M exit=%x' \
  -o /tmp/onolys-task9-timing-604edf64/emulator.time \
  env COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/onolys-task9-timing-604edf64/emulator.cov \
  /tmp/fbt/node_modules/.bin/firebase emulators:exec \
  --config api/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest api -m "firestore and not live and not nightly" --durations=25 --cov=api/src --cov-report='
```

Unit time record: wall 15.51 s, user 21.69 s, sys 1.71 s, max RSS 324500 KiB. Emulator record: wall 543.47 s, user 316.35 s, sys 45.64 s, max RSS 535164 KiB. Logs: `unit.log`, `emulator.log`, `unit.time`, `emulator.time` in the temporary directory above. The emulator crossed five minutes while still progressing (5m06s observed, approximately 46% complete); no individual test took several minutes.

## Combined coverage

Used pinned coverage 7.17.3, as CI does. `--keep` retains these task-owned input files for audit; it does not change the combined result.

```bash
export COVERAGE_FILE=/tmp/onolys-task9-timing-604edf64/combined.cov
uvx --from coverage==7.17.3 coverage combine --keep \
  /tmp/onolys-task9-timing-604edf64/unit.cov \
  /tmp/onolys-task9-timing-604edf64/emulator.cov
uvx --from coverage==7.17.3 coverage report --fail-under=94
uvx --from coverage==7.17.3 coverage json \
  -o /tmp/onolys-task9-timing-604edf64/coverage.json
```

**6775 / 6992 statements covered, 217 missing, 96.89645308924486% (97% displayed)**; gate exit 0. Both upstream pytest selections succeeded, satisfying the local equivalent of the coverage job's explicit upstream-success check. Coverage alone does not satisfy the separate timing requirement.

## Slow tests and bounded follow-ups

The complete `--durations=25` emulator output follows; these top calls sum to 262.35 s, so even removing all of them is not a demonstrated complete five-minute solution after setup/upload costs. No performance experiment or test/workflow change was made.

```text
39.60s tests/usage/test_caps.py::test_parallel_reserve_mixed_kinds_each_capped_independently
27.67s tests/pipeline/test_first_run.py::test_race_over_http_all_orders_repeated
22.59s tests/sessions/test_interview_link.py::test_link_is_atomic_under_a_race
15.05s tests/test_repo_contract.py::test_parallel_reserve_day_cap_3_per_kind[eval]
11.71s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[speaker-transcript-rating]
11.06s tests/usage/test_caps.py::test_parallel_reserve_day_cap_3[interview-interview_cap_reached]
10.95s tests/voice/test_transactions.py::test_concurrent_interview_creates_reserve_exactly_once
10.93s tests/usage/test_caps.py::test_parallel_reserve_day_cap_3[eval-daily_cap_reached]
10.09s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[transcript-speaker-rating]
 9.98s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[speaker-rating-transcript]
 9.95s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[rating-speaker-transcript]
 9.88s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[rating-transcript-speaker]
 9.07s tests/pipeline/test_first_run.py::test_race_all_orders_sequential_and_concurrent[transcript-rating-speaker]
 8.32s tests/pipeline/test_start_run.py::test_two_concurrent_manual_starts_exactly_one_wins[awaiting_input]
 8.20s tests/auth/test_keys.py::test_rotate_api_key_leaves_one_active_even_under_concurrency
 6.92s tests/pipeline/test_start_run.py::test_manual_start_vs_auto_first_run_exactly_one_run
 6.25s tests/usage/test_charge.py::test_double_release_refunds_once_with_another_run_counted
 6.13s tests/usage/test_caps.py::test_concurrent_reservations_never_exceed_the_cap
 6.09s tests/test_repo_contract.py::test_parallel_reserve_mixed_kinds
 4.29s tests/test_repo_contract.py::test_cap_txns_survive_contention[exc0]
 4.09s tests/test_repo_contract.py::test_parallel_reserve_day_cap_3_per_kind[interview]
 4.08s tests/usage/test_caps.py::test_concurrent_attempts_cannot_exceed_the_active_run_limit
 3.52s tests/usage/test_daily_caps.py::test_past_the_old_monthly_count_but_under_the_daily_cap_still_reserves[eval]
 2.98s tests/test_acceptance_flow.py::test_combined_staging_auto_runs_stub_flow_to_report
 2.95s tests/test_firestore_cross_instance.py::test_concurrent_put_idempotency_same_key_one_wins_and_never_raises
```

Concrete candidates to review under the existing R2a direction (delete rare-race/custom-retry-only coverage, preserve real behavior assertions):

- `pipeline/test_first_run.py:405` repeats each of six input orders four times, both sequentially and behind a three-thread barrier: 48 scenarios. The six sequential orders cover distinct order behavior; repeating each four times adds stress rather than a new outcome. Barrier-synchronized concurrent submission permutations do not guarantee those completion orders, so those repeated concurrent rounds are redundant stress samples. The HTTP variant at line 428 repeats six orders twice and polls up to 200 times without a delay. Together these tests consumed **88.35 s**; preserving deterministic order cases and one concurrency invariant is a concrete reduction candidate, subject to review.
- `usage/test_caps.py:280,289` and `test_repo_contract.py:720,728` both race six workers against daily caps and mixed-kind reservations, asserting successful/refused totals and stored counters. The feature tests also verify public error translation; the repository tests verify lower-level outcomes. Consolidate the duplicated contention workload while retaining those distinct assertions. The slowest case submits eight mixed-kind attempts through six workers. Its 39.60 s is emulator contention evidence, not proof of a product defect.
- Six-way interview-link and API-key rotation races, eight-way interview creation, and sixteen-way cross-instance idempotency are stress multipliers. Their winner/loser, owner, atomicity and stored-state assertions remain meaningful; high writer counts are candidates for reduction or an explicit stress lane, not wholesale deletion of behavior coverage.
- An isolated-runner shard split can preserve the exact selection and serial execution within each shard, with its own Firestore/Auth pair and separate coverage artifact, then combine every shard. That avoids shared-emulator transaction pressure; balance using these durations and prove complete/disjoint collection plus coverage. This is a possible follow-up, not a measured speedup or approved workflow change.
- Unrestricted xdist on the existing single emulator pair is not established safe. `helpers/firestore.py` gives each test a project ID, but `helpers/auth.py` clears accounts in shared `demo-onolys` before/after Auth-fixture tests, and tests mint tokens in that project. Concurrent Auth cases can interfere. Existing fixtures also require fixed 8080/9099 ports, so multiple local emulator pairs need fixture/config work; separate CI runners avoid those port collisions.

Slowest unit calls: structured-logging subprocess 3.64 s, configure-without-litellm 0.81 s, contracts check 0.52 s, deterministic OpenAPI 0.51 s, CLI write 0.49 s. Full unit top 25 remain in `unit.log`.

## Contracts, required gate and quickstart

- Ran the exact CI generator command `uv run --no-sync --package onolys-api python api/tools/gen_contracts.py`, with both emulator variables absent and `GOOGLE_APPLICATION_CREDENTIALS=/nonexistent/task9-timing.json`: exit 0, **1.57 s**. `git diff --exit-code api/openapi.json docs/contracts/public` passes. No schema-inspection RPC is needed.
- Enumerated 23 tracked artifacts (`api/openapi.json`, 20 public schemas including the hand-written error schema, both `web/src/api/*.d.ts`) and compared each working file's raw bytes with `git show 51dbd64b:<path>`: **23/23 exact**. Against T0 `9267a759`, the diff contains only the two allowed R10 auth-email description edits in OpenAPI and generated TypeScript. Independently parsed T0/current OpenAPI, normalized only those two description fields and asserted entire JSON equality: methods, paths, operation IDs and model definitions are unchanged.
- `uv run --no-sync --package onolys-api pytest -c api/pyproject.toml scripts/ci/test_required_gate.py -q`: **4 passed in 0.02 s**. Cases cover selected API jobs requiring success, only the image PR exception, the 290 s + 10 s boundary and incomplete timing data failing closed. Current `api-coverage` requires successful unit/emulator jobs and 94%; `required` includes unit/emulator/coverage/rules/image and calls the gate. `git grep api-flaky -- .github scripts api` returns no matches. This is local logic verification, not a real hosted `required` result.
- Fresh `PATH=/tmp/fbt/node_modules/.bin:$PATH uv run --no-sync --package onolys-api pytest api/tests/test_dev_script_and_image.py -q -m nightly --durations=5`: **1 passed**, 9 deselected, 24.82 s pytest / **26.69 s wall**, quickstart call 24.78 s. This boots fresh Firestore/Auth emulators using the test's temporary config/unused ports, mints an official emulator token and runs upload through a version-1 report with scorecard. It confirms Task 9d's prior 24.94 s quickstart evidence. The exact full emulator lane also passes `test_combined_integration` and `test_combined_staging_auto_runs_stub_flow_to_report` (latter 2.98 s).
- Ruff passes; import-linter from `api/` keeps **3 contracts, 0 broken** (355 files / 2199 dependencies); `actionlint .github/workflows/ci.yml` passes. No fresh rules/image/engine/web/live-provider suite is claimed.

## Timing comparison and remaining gate

T0's historical hosted evidence is [main run 46090306764](https://github.com/Onolys/onolys/actions/runs/46090306764), code `78fc3371`, created 2026-11-28: unit **69 s** whole job / 43.50 s pytest, emulator **113 s** whole job / 88.51 s pytest. This evidence is inherited from the T0 artifact, not re-fetched or a run of this branch.

Local T0 at `9267a759`: unit 73.82 s (initial stale-path failure; later corrected selector passed), emulator 137.33 s / 470 tests, coverage 97%. Final T2 at `d98c4ad6`: unit 15.59 s / 868 tests, emulator **265.94 s** / 1147 tests, coverage 96.60895%. Current: unit 15.51 s / 818 tests, emulator **543.47 s** / 1197 tests, coverage 96.89645%. Fixtures/auth/transactions/test layout changed between checkpoints; these are measurements, not a controlled causal performance comparison.

The current local emulator invocation alone is **243.47 s over five minutes**, before hosted setup/upload costs. Workflow API job timeouts are 10 minutes; that timeout is not the PRD's five-minute acceptance target. The PR `required` gate separately rejects an overall execution path over 290 s plus its 10 s reserve. R8/Task 9 timing must remain open. Next: review redundant race stress and/or a safe isolated shard design, measure the exact selectors again after any authorized changes, then obtain fresh hosted job/critical-path timings when a PR exists. Opening a PR, shipping and product/performance changes are outside this verification task.

All task-owned local emulator processes finished. Restored the pre-existing ignored `firestore-debug.log`; quickstart cleaned its own temporary outputs. No pre-existing coverage files were overwritten; task logs and coverage stay under the named `/tmp` directory. Only this artifact is committed.
