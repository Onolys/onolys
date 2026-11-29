# Code run — 2026-11-29 — 06 Task 9d contract tooling and API checks

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `01da6d6a`; `git pull --ff-only`: **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 9d — Consolidate contract tooling and API checks`.

Read project AGENTS, mission, coding rules, dev-code, and 06 PRD R6/R8/R9 / Task 9. No TASKS edit, branch/worktree creation, sub-agent, push, PR, deploy, tag, live provider or cloud service call. Review and the separate remaining timing gate belong to the orchestrator.

## Changes

- Moved only developer generation from shipped `onolys_api/openapi.py` and `contracts.py` into `api/tools/gen_contracts.py`. Default writes OpenAPI plus the 19 generated public schemas; the hand-written error schema remains untouched. `--check` checks both sets without writes and reports missing/changed files. Explicit `--out PATH` or `--out -` preserves OpenAPI temporary-file/stdout consumers without writing committed public schemas; `--contracts-dir DIR` also supports temporary public-schema output. There are no old package entrypoints or forwarding aliases. Runtime app/docs code is unchanged.
- Kept the existing real Firestore Client with AnonymousCredentials and explicit injected repository/blob clients. Generation performs schema inspection, no repository RPC. Tests block ADC lookup and socket connect while rendering, and command-line generation succeeded with both emulator variables absent and a nonexistent credential-file path.
- Repointed CI, API README and tests; pytest adds the unshipped tools directory to its path, and mutation runs copy that directory. Removed obsolete mutation globs for the deleted shipped tools.
- Removed the empty quarantine lane, marker, selection filters, required-job dependency and required-gate mapping/PR exception. No feature/race test was deleted. Existing failure-injection functions named flaky remain real coverage. API unit/emulator split, official Auth+Firestore startup, coverage gate 94, rules, runtime image, routing, auth and five-minute aggregate gate remain intact.
- `dev.sh --check` validates the explicit/default FIREBASE_CONFIG path and Java/Firebase CLI before startup. Fresh quickstart tests supply a real temporary Firebase config and separate unused Auth/Firestore ports, then mint an official emulator token and run upload through report_ready. Preflight tests verify both environments with and without installed emulator tools. Nightly now installs Java 21 / Node 22 / the same pinned Firebase CLI needed for this real combined baseline. README records prerequisites, config, web integration and actual dual-emulator/unit commands.

## Test-first and corrections

After repointing tests before moving implementation, generator collection failed with two `ModuleNotFoundError: gen_contracts` errors (`/tmp/task9d-red.log`). Then 12 generator tests passed. The first edit command used unavailable `python`; it made no edits and was rerun with python3. The first full unit run exposed that its host lacked firebase on PATH; preflight assertions now test the real missing-tool failure as well as successful preflight when installed, without installing Firebase in api-unit. A mechanical test import rename briefly changed a local Path assertion; corrected it and reran the focused tests and full unit lane. Import-linter was initially invoked at repository root (no config there); the documented api/ invocation passes. No runtime workaround or coverage deletion was introduced.

## Commands and evidence

All pytest commands use `uv run --no-sync --package onolys-api` below.

```bash
uv run --no-sync --package onolys-api pytest api -m 'not live and not firestore and not nightly' -n 2 --durations=15
```

**818 passed in 11.83s**, `/tmp/task9d-unit-final.log`. This runs the actual CI unit selection without Firebase CLI on PATH.

```bash
PATH=/root/.firebase-tools/node_modules/.bin:$PATH uv run --no-sync --package onolys-api pytest api/tests/test_dev_script_and_image.py -q -m nightly --durations=5
```

**1 passed, 9 deselected in 24.94s** (quickstart call 24.90s), `/tmp/task9d-quickstart.log`. The test boots both emulators from its custom config, not an existing service, and owns their cleanup. The non-nightly dev/image selection also passed **9 tests in 0.16s** with the installed CLI on PATH (`/tmp/task9d-dev-unit.log`).

```bash
PATH=/root/.firebase-tools/node_modules/.bin:$PATH /root/.firebase-tools/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests/test_combined_integration.py api/tests/tasks/test_worker.py api/tests/test_public_contract.py api/tests/test_public_bodies_forbid.py api/tests/test_quickstart.py api/tests/test_config.py -q --durations=10'
```

**147 passed in 10.97s**, `/tmp/task9d-emulator-focused.log`. Includes combined app, PR-preview staging settings, real token verification, public docs/contract models, quickstart headers and worker behavior. Standard emulator warnings: no client security rules in API config (Admin tests), multiple-database support notice. CLI exits 0 and gracefully stops both emulators.

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_openapi.py api/tests/test_contracts_cli.py -q
uv run --no-sync --package onolys-api pytest -c api/pyproject.toml scripts/ci/test_required_gate.py -q
actionlint .github/workflows/ci.yml .github/workflows/nightly.yml
uv run --no-sync --package onolys-api ruff check api
(cd api && uv run --no-sync --package onolys-api lint-imports pyproject.toml)
git diff --check
```

Respectively: **12 passed in 3.45s** (`/tmp/task9d-generator-final.log`); **4 passed in 0.02s** (`/tmp/task9d-required-final.log`); actionlint exit 0 (empty `/tmp/task9d-actionlint.log`); ruff all checks passed (`/tmp/task9d-ruff.log`); **3 contracts kept, 0 broken**, 355 files / 2199 dependencies (`/tmp/task9d-imports.log`); whitespace check passes. Required-gate cases exercise selected core API failures, the image-only PR exception, 290s plus 10s reserve boundary, and incomplete timing data rejection. Case totals overlap; they are not a unique total.

## Exact contract bytes and offline timing

```bash
/usr/bin/time -f 'generator write wall=%e s' env -u FIRESTORE_EMULATOR_HOST -u FIREBASE_AUTH_EMULATOR_HOST GOOGLE_APPLICATION_CREDENTIALS=/nonexistent/task9d.json uv run --no-sync --package onolys-api python api/tools/gen_contracts.py
/usr/bin/time -f 'generator check wall=%e s' env -u FIRESTORE_EMULATOR_HOST -u FIREBASE_AUTH_EMULATOR_HOST GOOGLE_APPLICATION_CREDENTIALS=/nonexistent/task9d.json uv run --no-sync --package onolys-api python api/tools/gen_contracts.py --check
npm --prefix web run gen:api
git diff --exit-code api/openapi.json docs/contracts/public web/src/api/schema.d.ts web/src/api/report.d.ts
```

All exit 0. Generator write **1.54s**, check **1.65s** (`/tmp/task9d-generation.log`); TypeScript regeneration `/tmp/task9d-webgen.log`. Exact proof (`/tmp/task9d-bytes.log`): enumerate `git ls-files api/openapi.json docs/contracts/public 'web/src/api/*.d.ts'`, assert length 23, and for each path assert `Path(path).read_bytes() == subprocess.check_output(['git', 'show', f'51dbd64b:{path}'])`. **23/23 artifacts byte-identical**: OpenAPI, 20 public schemas (including the hand-written error schema), both TypeScript declarations. Generated-file diff is empty.

Active-tree grep in api/, scripts/ and .github/ finds no old generator package names, quarantine job name, marker registration/use or selection filter. Historical planning/evidence under docs/ is retained.

## Remaining limits / handoff

Hosted under-five-minute verification is unavailable without a PR; no claim is made that local focused timings prove hosted job duration. No further parallel-emulator performance experiment was run in this batch. The separate local timing gate is next. Full aggregate coverage / final whole-sub-project review and Task 10 cleanup remain with the orchestrator. No owner-only blocker for this batch.
