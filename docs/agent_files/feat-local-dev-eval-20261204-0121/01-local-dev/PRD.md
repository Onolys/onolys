---
status: approved
summary: One launcher, one skill and one doc page to run the app and the eval backend/web on local code with real keys, then measure before pushing.
date: 2026-12-04
---

# PRD: Local dev + local eval launcher, skill, docs

Repo/branch: onolys · `feat/local-dev-eval` · Depends on: none (single sub-project) ·
Owns: `scripts/local-dev.sh`, `onolys/api/scripts/dev.sh` (edit), `eval/backend/src/onolys_eval_backend/runs/create.py` (+ small helper), `.claude/skills/local-dev/SKILL.md`, `docs/local-run.md`, `docs/onolys/testing/local-setup.md`, `docs/README.md` (+ folder READMEs), `scripts/ci/tests/test_local_dev.py`, `eval/backend/tests/runs/` (prefix test), `.github/workflows/repo-checks.yml` (one test step)

## TL;DR

The owner edits a prompt or metric, runs an eval on that exact local code, reads the scores, then pushes. A bash launcher starts app API (reload), app web, eval backend and eval web in one terminal. App keeps Firebase emulators; eval uses the real `onolys-eval` project. Keys come from repo-root `.env.local`, else Secret Manager. Local eval runs are named `[local] ...`. A Claude skill drives it; a docs page covers the manual path.

## Problem

Nothing runs the eval on local code today. `onolys/api/scripts/dev.sh` is stub-only (ADAPTERS=stub, GIT_SHA=dev, no reload). The eval backend needs 14+ env vars and has no launcher or doc. The eval web needs 7 `VITE_*` settings. A prompt change is measured only after push, in CI or deployed eval.

## Goals / Non-Goals

| Goals | Non-Goals |
| --- | --- |
| One command runs app + eval on local code | Eval emulators |
| Real models, real eval data, real STT | Separate local eval worker process |
| Local runs identifiable in History | Deployed infra or CI deploy changes |
| Every piece also startable by hand, documented | Auto-reload of eval backend |
| No secret printed or committed; never silent stub fallback | Legacy/compat code |

## Requirements

1. **Launcher** `scripts/local-dev.sh [all|app-only|eval-only] [--check] [--dry-run]`. Labeled, prefixed logs per piece. Ctrl-C stops everything.
2. **Preflight** (`--check`, also runs before start): tools (uv, node, gcloud; java+firebase only when app runs), free ports, ADC token valid, secret and datasets-bucket access when keys are not from `.env.local`. Port conflict fails with the override variable (`API_PORT`, `WEB_PORT`, `EVAL_PORT`, `EVAL_WEB_PORT`). Eval-only skips Java and emulators.
3. **Keys.** `.env.local` present: load it for app and eval. LLM keys missing from both sources: stop with a named error. Else fetch from `onolys-eval` Secret Manager into process env only. `ALLOWED_EMAILS` and `UID_HMAC_KEY` come from `.env.local` if set, else Secret Manager. Never echo values (`--dry-run` prints names and redacted values).
4. **App API**: `ADAPTERS=real`, uvicorn `--reload` on `onolys/api/src`, `onolys/engine/src` (includes prompts and config), `onolys/infra`, with `--reload-include '*.yaml' '*.md'`. Emulator vars stay app-only.
5. **Eval backend**: port 8001, `ENV=local`, no reload, banner "restart after code changes". `FIRESTORE_EMULATOR_HOST` and `FIREBASE_AUTH_EMULATOR_HOST` unset (`env -u`). `CORS_ORIGINS=http://localhost:5174`.
6. **Eval web**: `npm run dev -- --port 5174`; the 7 `VITE_*` values exported into the process env (not written to disk).
7. **Run marker**: with `ENV=local`, `create_run` and `rerun_saved` prefix the name with `[local] `.
8. **Skill** `.claude/skills/local-dev/SKILL.md`: `.env.local` exists → run with it; else Secret Manager; user says "run with local key" → print the `.env.local` template (4 LLM keys; optional `ALLOWED_EMAILS`, `UID_HMAC_KEY`), wait, then run.
9. **Docs** `docs/local-run.md`: manual commands per piece, own-key setup, app+eval together, reload behaviour, skill mention. Link from `local-setup.md`; index in `docs/README.md`.
10. **Tests** (CI only): launcher `--check`/`--dry-run` with stubbed tools; prefix unit test; docs-vs-launcher env-name consistency.

## Architecture

```mermaid
flowchart LR
  S[skill] --> L[scripts/local-dev.sh]
  L --> K{.env.local?}
  K -->|yes| E[process env]
  K -->|no| SM[Secret Manager via ADC]
  SM --> E
  L --> D[dev.sh: emulators + uvicorn reload]
  L --> EB[eval backend :8001]
  L --> EW[eval web :5174]
  EB --> F[(onolys-eval Firestore + datasets bucket)]
```

Source: [dev.sh](../../../../onolys/api/scripts/dev.sh) · [eval config](../../../../eval/backend/src/onolys_eval_backend/config.py)

The launcher owns the shared env (keys, mode, ports). It starts each piece with `setsid` so each gets its own process group. The trap on INT/TERM/EXIT sends TERM to every group, waits, then KILL. `dev.sh` keeps the emulator start and app env, so no logic is duplicated (jscpd covers bash). `dev.sh` changes: `ADAPTERS` and `SESSION_BUCKET` become overridable (`${ADAPTERS:-stub}`), and `RELOAD=1` adds the reload flags. Manual `dev.sh` use is unchanged.

Eval env (deployed values copied; unused-locally ones are placeholders; validators only strip slashes):

| Var | Local value |
| --- | --- |
| `ENV` / `GCP_PROJECT` / `AUTH_PROJECT` / `REGION` | `local` / `onolys-eval` / `onolys-eval` / `us-central1` |
| `DATASETS_BUCKET` / `MAX_PER_PROVIDER` / `DEFAULT_PRESET` | `onolys-eval-datasets` / 2 / `default` |
| `ROUTES_FILE` / `PROD_ROUTES_FILE` / `PRICES_FILE` | repo paths under `onolys/infra/` (staging, prod, `prices.yaml`) |
| `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL`, `TASKS_OIDC_AUDIENCE` | placeholders; unused under in-process queue |
| `FAKE_BLOB_DIR` / `FAKE_BLOB_BASE_URL` | temp dir / `http://127.0.0.1:8001`; `SESSION_BUCKET` unset |
| `LITELLM_LOCAL_MODEL_COST_MAP` | `True`; `GIT_SHA` unset (falls back to `git rev-parse HEAD`) |

Eval web `VITE_*`: API URL `http://127.0.0.1:8001`, log project `onolys-eval`, worker service `onolys-worker-eval`; the Firebase API key, auth domain, project ID and app ID are fetched at start from the Firebase Management API (`webApps getConfig`) with ADC (public values, may be printed).

Run-name prefix: applied in the run-creation path (`create_run` and `rerun_saved`) so the stored name carries it. Name `None` becomes `[local]`. Otherwise `"[local] " + name`, truncated to `MAX_RUN_NAME_CHARS` (200, from `constants.py`) so stored data stays inside the response schema. It is not in the dedupe key (name is excluded), so it does not change dedup. Only `environment == "local"` applies it, not `test`, so existing tests keep passing.

## Decisions

| # | Decision | Choice | Alternatives considered | Why |
| --- | --- | --- | --- | --- |
| 1 | Env ownership | Launcher owns keys/mode; `dev.sh` keeps emulators + app env, gains overrides + `RELOAD` | Launcher re-implements dev.sh; fork dev.sh | No duplicated emulator logic; jscpd |
| 2 | Process cleanup | `setsid` per piece, trap kills groups | `kill $!` only | vite, uvicorn reload and firebase spawn children |
| 3 | Eval web Firebase config | Fetch via Management API per start, pass as env | Persist `.env.local` in `eval/web`; `terraform output` | No stale files, no terraform needed |
| 4 | Run marker | `[local] ` name prefix at creation, ENV=local only | `GIT_SHA=local-<sha>` | Invalid (40-hex); owner decision |
| 5 | Prefix vs length | Truncate to 200 | Reject; raise limit | No schema or contract change |
| 6 | Key precedence | `.env.local` over Secret Manager, per variable group | Merge per variable | Predictable; one source for LLM keys |
| 7 | Doc location | `docs/local-run.md` shared page | `docs/eval/` or `docs/onolys/testing/` | Covers both trees; `local-setup.md` links to it |
| 8 | CI test home | `scripts/ci/tests/test_local_dev.py`, new step in `repo-docs-links` job | New job | Fast (<5 min), existing doc-consistency job |
| 9 | Mode flags | Positional `all/app-only/eval-only` + `--check`/`--dry-run` | Env flags only | Matches `dev.sh --check` style |

## Manual steps (owner)

- Confirm Speech-to-Text API/permissions and quota project on the ADC identity (see Risks 1).
- Run `gcloud auth application-default login` if ADC is stale.
- First live run: sign in to eval web with an allowlisted account.

## Risks

| Risk | Mitigation |
| --- | --- |
| Local runs write to shared eval Firestore | `[local]` prefix; README notes it; no delete tooling added |
| Restart kills in-process eval run | Banner + docs; no reload |
| Editable vs installed package (stale prompts) | Verify `uv run` uses workspace sources; document restart |
| Firestore emulator vars leak into eval | `env -u` plus a dry-run test asserting absence |
| Launcher bash clones trip jscpd | Reuse `dev.sh --check`; shared helpers in one file |
| Port 8080/9099 busy from other emulators | Reuse if healthy (existing dev.sh behaviour) |
| Vite precedence: process env vs `eval/web/.env.local` | Check `loadEnv` behaviour; document |

## Open Questions

- [RESOLVED: real STT uses the staging session bucket as SESSION_BUCKET; preflight checks write access with a clear error] 1. Real STT needs `gs://` audio (`google_chirp.py` rejects other URIs) but local mode uses a fake blob store whose `gs://` URIs Google cannot read. Real STT therefore requires a real `SESSION_BUCKET` (cloud writes from the app). Recommended default: `SESSION_BUCKET` = the staging session bucket (name from `onolys/infra` output), preflight checks write access, clear error otherwise. Alternative: documented limitation that real STT needs `--stt-bucket`.
- [RESOLVED: ADC quota project must be onolys-staging; launcher preflight hints `gcloud auth application-default set-quota-project onolys-staging`] 2. Which GCP project does STT bill/use? `RealStt` takes it from ADC (or quota project). Default: preflight reads the ADC quota project; require `onolys-staging`, hint `gcloud auth application-default set-quota-project onolys-staging`.
- [RESOLVED: eval refuses to start, naming whichever of ALLOWED_EMAILS / UID_HMAC_KEY is missing from both .env.local and Secret Manager; the .env.local template lists them as optional overrides] 3. `ALLOWED_EMAILS` or `UID_HMAC_KEY` absent in both sources. Default: eval refuses to start with a named error (a made-up HMAC would change owner UIDs in shared data); app side uses none locally.
- [RESOLVED: same four key names for app and eval — ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY, TYPESAFE_API_KEY per onolys/infra/models.yaml] 4. App LLM key env names vs eval names (`ANTHROPIC_API_KEY` etc.). Default: same four names for both; verify against engine routes during implementation.
- [DEFERRED] Dirty-tree marker (`-dirty` in run name). Revisit if History gets confusing.
- [RESOLVED: owner] Localhost authorized Firebase domain; ADC reads Firestore, secrets, bucket.

## Acceptance Criteria

- `scripts/local-dev.sh --check` exits 0 with a working setup; non-zero with a named reason for each of: missing tool, busy port, no ADC, no key source, no secret access.
- `all` starts four labeled processes; Ctrl-C leaves no listener on 8000/8001/5173/5174 and no orphan uvicorn/vite/java.
- `--dry-run` shows each process's command and env names (secrets redacted); eval has no emulator vars; app has `ADAPTERS=real`.
- Eval web on 5174 signs in, creates a run on local code; History shows `[local] ...`; a prompt edit in the app is picked up without restart, an eval edit after restart.
- Prefix unit test: local adds it, `None` yields `[local]`, 200-char name truncates, non-local unchanged.
- Docs test: every env name in `docs/local-run.md` appears in the launcher dry-run and vice versa; docs link check and jscpd pass; `docs/README.md` indexes the page.
- Skill covers the three branches (`.env.local`, Secret Manager, "run with local key").
