# Task 2 — Runtime YAML relocation — 2026-11-29

Branch: `refactor/revamp`; starting checkpoint `00604d52` (Task 1), with the independent Task 4 inventory committed during this work. Scope: R5 only. No TASKS edits, Terraform source/state/provider/cloud operations, deploys, pushes, PRs, tags, or Kane commands.

## Changes

- Moved all seven tracked `config/` YAML files into `infra/models.yaml` and `infra/{prod,staging}/`; their raw bytes match `git show 00604d52:config/<path>` in every case. The old directory is absent.
- API Dockerfile copies the model catalog and each environment YAML slice into the existing `/app/config/` image layout. Terraform `ROUTES_FILE=config/${var.env}/routes.yaml` and `VOICE_PROVIDERS_FILE=config/${var.env}/voice_providers.yaml` remain unchanged.
- `.dockerignore` allows the required parent directories and exactly seven named runtime YAML files under `infra/`; other infrastructure and sensitive env/state/tfvars/backend paths are excluded. An actual Docker context export using `FROM scratch; COPY infra /infra` contained exactly those seven regular files.
- Engine model fallback and the repository LLM validation CLI use `infra/`. API/engine tests each share one `helpers/config.py` path constant. Private temporary test layouts retain their image-like `config/` directory. Mutation-tool copy/ignore paths follow the moved repository directory.
- `check_config.sh` checks the seven repository files, including both voice files, and retains native source checks plus unchanged image paths with `--image`. CI engine paths name `infra/models.yaml` and `infra/*/*.yaml`; API inherits these dependencies. The obsolete preview `config/**` trigger is removed. The broader infra filter remains for Task 9.

## Verification

Test first: repointed tests and a default-loader assertion produced **5 expected failures / 25 passes** while `infra/` files were absent and the fallback still used `config/`. The final default-loader test loads the real repository catalog after clearing path overrides.

Final scoped engine command:

```sh
uv run --no-sync --package onolys-engine pytest -q engine/tests/llm/test_models.py engine/tests/llm/test_model_routes.py engine/tests/llm/test_routes_overrides.py engine/tests/tools/test_staging_llm_preflight.py
```

**90 passed in 13.25s** (`/tmp/infra-t2-engine-final.log`).

Scoped API command, wrapped in fresh local Firebase Auth/Firestore emulators:

```sh
/root/.firebase-tools/node_modules/.bin/firebase emulators:exec --project demo-onolys --config firebase/firebase.json --only firestore,auth 'uv run --no-sync --package onolys-api pytest -q api/tests/pipeline/test_staging_presets.py api/tests/test_config.py api/tests/test_service_modes.py api/tests/voice/test_providers.py'
```

**152 passed in 4.29s** (`/tmp/infra-t2-api.log`). Emulators exited cleanly; ports 8080/9099 are free. No live provider was invoked.

- Scoped API and engine Ruff checks, `actionlint`, `shellcheck scripts/ci/check_config.sh`, `bash -n scripts/ci/check_config.sh`, and `git diff --check`: pass.
- Native guard: pass. A temporary seven-file source copy passes; deleting its prod voice YAML returns exit 1 and identifies the missing file.
- Parsed workflow filter probes: each of the seven YAML paths selects both engine and API; an infrastructure Terraform path alone selects neither package.
- Byte comparisons: **7/7 YAML identical to `00604d52`**, **23/23 generated contract artifacts identical to `51dbd64b`** (OpenAPI, 20 public schemas, both web declarations).
- Repository path sweep finds no old runtime repository paths. Remaining matches are Docker/image paths, Terraform image-relative env values, the explicit temporary loader fixture, personal `~/.config` paths, and frozen documentation.

## Actual API image proof

```sh
docker build --network host -f api/Dockerfile --build-arg GIT_SHA=infra-task2-local -t onolys-api:local-09-task2 .
bash scripts/ci/check_config.sh --image onolys-api:local-09-task2
```

Both pass. Build log `/tmp/infra-t2-docker-build.log`, approximately **49.7s** from creation to final write. Local Docker daemon 29.1.3; ordinary dependency downloads only. Image: `sha256:ff2e9c1feb5da86383fe5b7eb0dd93e40526d0a846f94935cd0c92d28a485334`.

A separate `docker run --network none --entrypoint python` check confirms **all seven image YAML SHA-256 hashes match the repository**, both prod/staging route registries and the shared model catalog load with the installed engine, and `/app/infra` is absent. No image push or deployment occurred.

## Follow-ups

Task 9 owns the final infrastructure-only filter shape. No owner action or Task 2 blocker remains. The principal orchestrator owns aggregate review and task tracking.
