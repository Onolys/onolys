---
status: done
summary: Final API test regroup preserves every collected case and assertion; both CI test lanes pass with 96.92% combined coverage and exact public contracts.
date: 2026-11-29
---
# Task 10 — Feature test ownership and local acceptance gate

Branch `refactor/revamp`; starting checkpoint `76c6018a`. This batch changes API tests and this evidence only. The parent owns Task 9/10 tracking, independent 06 review, checkpoint push, hosted gates and the post-merge dependency spike/tag.

## Changes and preservation

- Root now contains app, configuration, HTTP/contracts, combined wiring, logging and developer-entrypoint tests plus `conftest.py`. Blob/client/emulator and raw vendor cross-instance tests live in `data/`; usage routes in `usage/`; the Google dependency check in `transcription/`; live pipeline mode in `pipeline/`; persisted failure-kind behavior in `sessions/`.
- Deleted `test_repo_contract.py`, `test_t08_hardening.py`, `test_t10_durability.py` and the former `tests/repo` package. Their useful assertions, ownership checks, transaction contention, deletion races, queue and integration behavior remain. The former repository contract contributes **71 parametrized cases**: 51 document lifecycle cases in `data/`, 13 session transaction cases, six usage transaction cases and one vendor transaction error case. Its 885 lines are distributed with shared builders in `helpers/document_builders.py`.
- The former hardening file contributes **17 cases** distributed across session request state/relink/deletion sweep, transcript upload state, interview ending, report versions, API-key activity, upload limits and retry dispatch. The former durability file contributes **nine cases** across transcript event-loop freedom, audio validation/upload races, worker rejection logging and voice frame/lease ownership. Existing module markers and parameter IDs remain intact.
- Moved `cards`, engine data paths, logging and privacy helpers into named `helpers/` modules. `helpers/engine_fixtures.py` replaces the old MITI helper name, reads the engine's packaged fixtures through public `Engine.load`, and uses public `FixtureClient` directly. It retains code/tips call counters and deliberate error injection; no engine fixture JSON is copied. This replaces the former public `make_client(LLMConfig(llm_mode="stub", ...), replies=...)` call, which also built a `FixtureClient`.
- Repointed helper/test imports, corrected the moved source-path lookup, and added package markers where feature module names otherwise collide during pytest collection. Fixtures are bound explicitly from their shared helper module. No pytest selector, marker declaration, coverage exclusion, runner, CI file, dependency, product source, schema or provider changes.

Baseline collection characterized existing behavior before edits. Disposable collection tooling lived only in `/tmp/api_case_parity.py`; no relocation guard or duplicate behavior test was added. Before and final default collection both select **2024 of 2026 cases** (two live cases excluded by the existing default). Membership is identical: **814 unit**, **1209 emulator**, **one nightly**. A separate collect-only live selector confirms the other two cases remain; neither live test was executed.

Every short node suffix, including parameter IDs and the complete marker-name multiset, is identical with multiplicity before and after. SHA-256 of the sorted `(short suffix, marker names)` JSON is `dbacbc1e9c9704d09baa86aba8df4d9e685bf0a6e15501d306262c971b80dc9d` in both snapshots. All **1232 top-level test-function AST instances** match the starting commit after normalizing only relocated helper import paths; no assertion or test body was removed or weakened. Snapshots: `/tmp/api-cases-before.json`, `/tmp/api-cases-final.json`; final collection log `/tmp/api-collect-final.log`; AST comparison `/tmp/api_semantic_parity.py`.

## Full local CI lanes

Used the existing installed dependencies, fresh `/tmp/fbt/node_modules/.bin/firebase`, Node 22.23.4 and Java 21. Unit and emulator data were written separately, with `COVERAGE_CORE=sysmon`, current CI selectors, two workers and `--durations=25`. Wall times include tool startup and emulator shutdown where applicable.

```sh
COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/api-t10-final-unit.cov /usr/bin/time -f 'WALL_SECONDS=%e' uv run --no-sync --package onolys-api pytest api/tests -m 'not live and not firestore and not nightly' -n 2 --durations=25 --cov=api/src --cov-report= -q

PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 COVERAGE_CORE=sysmon COVERAGE_FILE=/tmp/api-t10-final-emulator.cov /usr/bin/time -f 'WALL_SECONDS=%e' /tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests -m "firestore and not live and not nightly" -n 2 --dist worksteal --durations=25 --cov=api/src --cov-report= -q'
```

| Lane | Result | Pytest time | Command wall |
|---|---|---|---|
| Unit | 814 passed, exit 0 | 11.12 s | 13.48 s |
| Firestore + Auth | 1209 passed, 62 existing warnings, exit 0 | 161.89 s | 168.45 s |

Logs: `/tmp/api-t10-final-unit.log`, `/tmp/api-t10-final-emulator.log`. Both emulators shut down cleanly. The original reconnect case and the three checkpoint regression cases are included in the successful full lane; no repeat failure occurred. This run did not add timing allowances, retries or skips.

Combined with `coverage combine --keep` into `/tmp/api-t10-final-combined.cov`; `coverage report --fail-under=94` exits 0. Numerical statement coverage is **96.9217238346526%**: 6822 statements, 6612 covered, 210 missed (97% displayed). Reports: `/tmp/api-t10-final-coverage.log` and `.json`.

These are local timings, not hosted job timings or a claim that every hosted `api-*` job has passed. Earlier Task 10b timings used a different coverage core/worker setup and included the separately corrected relay failure; they are not an equivalent performance baseline.

## Contracts, lint and quickstart

- Full `uv run --no-sync --package onolys-api ruff check api` passes.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml --no-cache --no-logo`: **4 contracts kept, 0 broken** (355 files, 2300 dependencies). The deliberate invalid-import and ownerless-symbol probes are already recorded in the independent lint evidence; they were not replaced with custom guard tests.
- Offline `uv run --no-sync --package onolys-api python api/tools/gen_contracts.py` and `--check` pass without emulator/ADC. `git diff --exit-code 51dbd64b -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts web/src/api/report.d.ts` passes: all **23 tracked artifacts** remain byte-identical.
- After the full lane shut down, `dev.sh --quickstart` started a separate fresh Firestore/Auth pair under project `demo-onolys-quickstart`, served combined mode on port 18000, completed the extracted curl workflow and produced a fixture-backed MITI report. Exit 0; wall **25.40 s**; `/tmp/api-t10-quickstart.log`. Both emulator and server processes exited. Exact invocation:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:/tmp/fbt/node_modules/.bin:$PATH JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 PORT=18000 GCP_PROJECT=demo-onolys-quickstart /usr/bin/time -f 'WALL_SECONDS=%e' timeout 90 bash api/scripts/dev.sh --quickstart
```

The existing quickstart-header, developer-script/image, combined integration and PR-preview-settings regression tests are included in the successful full lanes. `git diff --check` passes.

## Acceptance greps and remaining obligations

Actual working-tree greps, including newly moved tests:

- Fake/repository implementation names: **zero** API matches. Production `repo/`, `adapters/`, `storage/`, `jobs/` and the former test files/package are absent.
- Auth/custom verifier/database selector expression: four broad `test:` matches only—two ordinary docstring phrases (`Local/test:` and `but test:`) and two `http://fake.test:9/` blob URL assertions. No fake bearer auth, custom verifier or database-selector setting remains.
- Eval-mode expression: **zero** API matches.
- Vendor Firestore imports: only `data/store.py` and `data/docs.py`; GCS storage import only `data/blobs.py`.
- Literal expression: four definitions in `constants.py`; the other 18 hits are HTTP route templates, URLs and explanatory session-path documentation/comments. No new storage path composer or byte-limit literal was introduced.
- R10 expression outside agent history: only `infra/modules/environment/main.tf:204,207`, the declared **09-owned `email_rate_ttl` removal**. No API/web/reference-doc limiter remnants matched. No proxy-header flags or request-client/IP reads matched the API checks.
- Source layout, existing cohesion/size exceptions and prior ownerless enforcement remain owned by the preceding implementation/review evidence; this batch makes no production layout change. Source lengths still above the approximate guidance include data docs/models/store, constants, HTTP/routes, voice relay/interviews and audio validation; independent 06 review must assess the accumulated final source rather than assume every historical line count is current.

No owner action blocks this test batch. Parent follow-through remains: independent 06 review; Task 9/10 tracking and hosted CI/rules/image plus hosted under-five-minute timing evidence; checkpoint push as authorized; and only after merge, the post-06 git-subdirectory/workspace dependency spike and `engine-v1` tag. No push, PR, deployment, tag, provider/cloud operation or unrelated documentation edit was performed here.
