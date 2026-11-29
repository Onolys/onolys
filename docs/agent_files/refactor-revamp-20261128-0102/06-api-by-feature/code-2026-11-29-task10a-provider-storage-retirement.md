---
status: done
summary: Task 10a retires adapters, storage and empty jobs; 1024 focused emulator cases pass with unchanged contracts.
date: 2026-11-29
---
# Task 10a — Provider and blob ownership

Branch `refactor/revamp`; starting commit `bd3fe740`. This is one cohesive package-retirement batch, not completion of Task 10 or the hosted Task 9 gates.

- Deleted `adapters/`, `storage/` and empty `jobs/`, without forwarding modules or compatibility exports. Repointed source, tests, measurement script and offline generator.
- `factory.py` owns the `Adapters` composition and builder; STT/voice use their existing feature protocols. App injection and lazy provider selection remain intact.
- `errors.py` owns the unchanged `EngineError`-based `AdapterError` contract. `pipeline/engine.py` owns evaluation types; fixture replay lives in `pipeline/fixtures.py`. Callers import progress/stage types directly from the engine public surface. One engine still runs recorded fixture responses.
- `email/providers.py` owns contracts, implementations and builders; `email/service.py` owns rendering, delivery flow and requests. Its tiny package docstring is not an implementation module.
- `data/blobs.py` owns blob contracts, GCS/client construction and existing JSON pack/unpack; `data/local_blobs.py` owns local signing/storage; `routes/local_blobs.py` serves signed URLs. Upload limits come directly from constants. Existing `FAKE_BLOB_DIR`/`FAKE_BLOB_BASE_URL`, URL path, TTL, signing and GCS mechanics are preserved.
- Removed only retired-directory mutation exclusions. Repository delegates, explicit Db caller migration, final test regroup and remaining lint enforcement belong to Task 10b. Existing direct leaf boundaries remain clean.

## Evidence

Baseline characterization before moving source: provider/engine/email/blob/factory unit scope **145 passed, 44 deselected in 1.82s**; the same scope after relocation **145 passed, 44 deselected in 2.29s**. Existing behavior tests cover the moves; no relocation-only guard test was added.

Focused real Firestore + Auth gate, using `/tmp/fbt/node_modules/.bin/firebase`, Node 22.23.4 and Java 21:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH /tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests/pipeline api/tests/transcription api/tests/voice/test_providers.py api/tests/email api/tests/data api/tests/test_blob_store.py api/tests/test_gcs_blobstore_gaps.py api/tests/test_factory.py api/tests/test_service_modes.py api/tests/test_contracts_cli.py api/tests/test_public_contract.py api/tests/test_combined_integration.py api/tests/test_isolation.py api/tests/test_config.py api/tests/tasks/test_errors.py api/tests/sessions/test_state.py -n 2 --dist worksteal -m "not live and not nightly" -q'
```

**1024 passed in 68.54s**; emulator command exited 0 and both emulators shut down cleanly. Includes core pipeline runs, PR-preview/combined wiring, providers, email, blob contracts/GCS behavior/local signed routes, mode selection and contract tooling. Final focused check after docstring/whitespace cleanup and removing a now-tautological Stage alias identity assertion: **200 passed, 63 deselected in 0.43s**. Stage weights still check the canonical engine stages.

- 26 relocated definitions preserve their AST after import normalization (the final AdapterError docstring was then clarified; its executable body/base remain unchanged).
- `uv run --no-sync --package onolys-api python api/tools/gen_contracts.py` and `--check` pass without emulator/ADC; `npm run gen:api` passes. All **23 tracked artifacts** (OpenAPI, 20 public schemas, both web declarations) are byte-identical to `51dbd64b`.
- Ruff passes; import-linter **3 kept, 0 broken**; API collection **2017/2019 (2 deselected)**; `git diff --check` passes. No source/tool/test references to retired packages remain.

No push, PR, deploy, tag, provider/cloud operation or schema change. No blocker. Full lanes/aggregate coverage, independent sub-project review, hosted timings and Task 10 completion remain pending.
