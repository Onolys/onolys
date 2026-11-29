---
status: done
summary: Restore historical production rollback source and default-database rules selection
date: 2026-11-29
---

# Production rollback regression fix

The trusted current config guard rejected supported production rollback commit
`78fc3371`: its seven runtime YAML files live in `config/`, while the guard now
requires `infra/`. Its image still uses `/app/config/`. Production rules deployment
also requested absent `firebase/firebase.json`; the historical root `firebase.json`
lists `(default)`, staging and eval databases.

## Changes

- Production resolve selects the source directory from the immutable fetched
  target's tracked paths before checkout. Any tracked current YAML retains the
  strict `infra/` selection. Only absence of all seven current paths plus presence
  of all seven historical paths permits `config/`.
- The trusted guard accepts only `infra` or `config`; its default remains `infra`.
  Both production guard invocations receive the same selected directory through
  `env -i`. Scripts are still copied before checkout. Target code is never run in
  resolve. Image checks remain at the seven `/app/config/` paths.
- Production rules independently select the tracked Firebase layout. Current
  `firebase/` uses `firebase/firebase.json` and `--only firestore`; historical root
  config uses `firebase.json` and `--only 'firestore:(default)'`. Both pass
  `--project "$PROJECT"`. A missing/empty current config fails before invoking CLI.
- Added a portable shell regression to the existing CI guards step. It exercises
  strict default behavior, explicit historical selection, rejected empty/arbitrary
  directory choices, empty historical YAML, damaged current trees, and poisoned
  target scripts. No new dependency or CI job.

## Test-first evidence

Created `scripts/ci/test_prod_rollback.sh` before editing the guard. Running
`bash scripts/ci/test_prod_rollback.sh` against the original trusted guard exited
**1**: after the normal current fixture passed, explicit historical selection
reported all seven missing `infra/...` files. This is the reported rollback failure.
After the fix the same command exits **0**, ending with
`production rollback config guard: ok`.

## Offline workflow and image evidence

An inline Python harness used locally installed PyYAML 6.0.1 to extract the actual
new workflow Bash. The permanent shell regression does not require PyYAML.
The harness extracted target files using `git archive`; used temporary indexes
with `git read-tree` to query each target's tracked Firebase files; ran the actual
layout-selection Bash and actual rules-step Bash; and substituted an argv-recording
`npx` executable. No target scripts, network, Firebase CLI, credentials or cloud
services were used. No project checkout or real Git index was changed.

| Target | Selected YAML source | Rules config | Exact `--only` value |
|---|---|---|---|
| `78fc3371` | `config` | `firebase.json` | `firestore:(default)` |
| `00604d52` (Firebase moved, YAML not yet moved) | `config` | `firebase/firebase.json` | `firestore` |
| Current `HEAD` | `infra` | `firebase/firebase.json` | `firestore` |

For each row, captured argv exactly matched:

```text
--yes
firebase-tools@15.37.0
deploy
--config
<rules config from table>
--only
<only value from table>
--project
production-project
--non-interactive
```

All three trusted source guards passed. Historical and current trusted guards
also passed with `--image onolys-api:local-09-task2`, using the same selected
source layout for source and image invocations. The existing image ID was
`sha256:ff2e9c1feb5da86383fe5b7eb0dd93e40526d0a846f94935cd0c92d28a485334`.
The historical image check confirms the unchanged image filesystem contract; this
local image is not evidence of historical registry provenance.

Damaging current `firebase/firebase.json` while providing a root config failed
with `missing or empty firebase/firebase.json`, before the mock CLI ran. Removing
current `infra/models.yaml` failed the guard. Harness result:
`offline production rollback workflow probes: 3 layouts + 2 damaged trees passed`.

Final commands all exited **0**:

```sh
bash scripts/ci/test_prod_rollback.sh
bash scripts/ci/check_config.sh
shellcheck scripts/ci/check_config.sh scripts/ci/test_prod_rollback.sh
bash -n scripts/ci/check_config.sh scripts/ci/test_prod_rollback.sh
actionlint .github/workflows/deploy-prod.yml .github/workflows/ci.yml
git diff --check
```

No further release-path regression identified during this scoped fix. No staging,
preview, named production input, approval, provenance or deploy identity changes.
No TASKS/handoff edits, app/infra source changes, push, PR, tags, deploy, new
branch/worktree, Kane invocation or cloud access. Review remains with the parent
orchestrator before the branch ships.
