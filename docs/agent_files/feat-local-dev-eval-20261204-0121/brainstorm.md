---
status: approved
summary: One-command local run of the product app and eval (real keys, real eval project) via a Claude skill, plus a manual-run README
date: 2026-12-04
---

# Local dev + eval run

## TL;DR

Owner edits prompts/metrics, runs an eval on that local code, reads scores, then pushes. One skill (`.claude/skills/local-dev/SKILL.md`) preflights and starts app API, app web, eval backend and eval web in one terminal. Eval hits the **real `onolys-eval` project** (Firebase sign-in, Firestore, datasets bucket); app keeps Firebase emulators. Model keys come from a git-ignored repo-root `.env.local`, else Secret Manager via gcloud ADC. A docs README covers the same by hand.

## Problem

| Piece | Today |
| --- | --- |
| Product API | `onolys/api/scripts/dev.sh`: ENV=local, ADAPTERS=stub, emulators 9099/8080, uvicorn :8000, no `--reload` |
| Product web | `npm run dev:local` (Vite, `onolys/web/.env.stack`), doc `docs/onolys/testing/local-setup.md` |
| Eval backend | No launcher, no doc. 14 required env vars (see Design) |
| Eval web | `npm run dev`, 7 `VITE_*` settings, no auth bypass (`eval/web/README.md`) |
| Result | Prompt/metric change cannot be measured before push. Only CI/deployed eval runs it |

## Decision log

| Decision | Alternative rejected | Why | Owner |
| --- | --- | --- | --- |
| Local eval uses real `onolys-eval` (Auth, Firestore, datasets bucket) | Eval emulators | Real datasets + allowlist; no seeding | human |
| Tag local runs by prefixing the run name with `[local] ` (ENV=local only); `GIT_SHA` left unset | `GIT_SHA=local-<sha>` (invalid: `runs/versions.py` requires 40-hex) | Distinguishable in History, no provenance break | human |
| App STT is real Google STT via owner's gcloud ADC (staging project); clear error if perms missing | Fixture STT | Realistic app run | human |
| Keys: repo-root `.env.local` if present, else Secret Manager (ADC) | Stub/fake models | Stub scores meaningless | human |
| "Run with local key": skill prints `.env.local` template, waits, then runs | Silent prompt / fail | Explicit, no guessing | human |
| One `.env.local` shared by app and eval | Per-package env files | One place for keys | human |
| App keeps Auth/Firestore emulators, real model keys, `uvicorn --reload` on source + prompt/config dirs | Cloud app backend | Fast loop, no cloud writes from app | human |
| Eval backend: no auto-reload; launcher/README warn to restart | `--reload` | Reload kills in-process runs | human |
| Skill in `.claude/skills/local-dev/` | Shell-only / Makefile | Owner uses only Claude Code | human |
| One launcher, labeled logs, Ctrl-C stops all; modes default / `app-only` / `eval-only`; each piece also manual | Per-piece terminals only | Single command | human |
| README for manual start + update `local-setup.md` | Skill-only knowledge | Skill-independent | human |
| Cut: eval emulators, separate local worker, infra/deploy changes | - | Scope | human |

## Design

Verified facts drive the table. No secret values recorded.

| Part | Plan | Edges / verified facts |
| --- | --- | --- |
| Preflight | tools (uv, node, java, firebase, gcloud), ports free, ADC valid, `.env.local` present? | `dev.sh --check` already does tools+port for app. Reuse |
| Keys | Load `.env.local`; else `gcloud secrets versions access latest --secret=<name> --project=onolys-eval` into process env only | Secrets (project `onolys-eval`): `anthropic-api-key-eval`, `gemini-api-key-eval`, `openai-api-key-eval`, `typesafe-api-key-eval` -> `ANTHROPIC_/GEMINI_/OPENAI_/TYPESAFE_API_KEY` (map: `eval/infra/variables.tf` `llm_secrets`). Also `eval-allowed-emails-eval` (ALLOWED_EMAILS), `uid-hmac-key-eval` (UID_HMAC_KEY). Never echo values |
| Eval backend | `uvicorn --factory onolys_eval_backend.app:create_app` ENV=local, no reload | Deployed values (Cloud Run `onolys-eval-backend-eval`, us-central1): AUTH_PROJECT=GCP_PROJECT=`onolys-eval`, REGION=`us-central1`, DATASETS_BUCKET=`onolys-eval-datasets`, MAX_PER_PROVIDER=2, DEFAULT_PRESET=`default`, TASKS_QUEUE=`steps-eval`, TASKS_SA=`tasks-invoker-eval@onolys-eval.iam.gserviceaccount.com`, WORKER_URL / TASKS_OIDC_AUDIENCE=worker `onolys-worker-eval` URL (unused locally but required by config), ROUTES_FILE=`config/staging/routes.yaml` (local: `onolys/infra/staging/routes.yaml`), ENV=staging (local: `local`). SESSION_BUCKET and BLOB_SIGNER_EMAIL not needed locally. Dockerfile also sets `PRICES_FILE=/app/config/prices.yaml` (local: `onolys/infra/prices.yaml`), `LITELLM_LOCAL_MODEL_COST_MAP=True` |
| Local-mode behaviour | ENV=local: in-process queue auto-dispatch; local blob folder (`FAKE_BLOB_DIR`/`FAKE_BLOB_BASE_URL`) for session blobs | Firestore is `firestore.Client(project=...)` real via ADC (`app.py:125`); datasets use real bucket. `FIRESTORE_EMULATOR_HOST` must be unset in eval process (app sets it) |
| Auth | Real `FirebaseVerifier(AUTH_PROJECT)`; sign in to eval web with allowlisted real account | Needs `localhost` in Firebase Auth authorized domains for `onolys-eval` (see risks) |
| Eval web | `npm run dev`, env from `eval/infra` output `web_env` / GitHub vars `EVAL_VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` | Public SDK values: read via `gcloud` Firebase apps API or `terraform output web_env`. `VITE_EVAL_API_URL=http://127.0.0.1:<port>`, `VITE_EVAL_LOG_PROJECT=onolys-eval`, `VITE_EVAL_WORKER_SERVICE=onolys-worker-eval` |
| Ports | app API 8000, app web 5173, eval backend 8001, eval web 5174 | Deployed CORS_ORIGINS has only `localhost:5173`; local eval backend CORS must include eval web origin (set `CORS_ORIGINS`) |
| App API real adapters | `ADAPTERS=real` needs STT (`GoogleChirp3`, GCP creds) in addition to LLM keys | `ENV=local` defaults `adapters=stub`; `check()` allows real in local. LLM only needs keys; STT needs ADC + project. Possible split: real LLM, fixture STT (needs code, see risks) |
| Launcher | One script (bash) run by the skill; labeled prefixed logs; `trap` kills children | Modes: default, `app-only`, `eval-only`. Prints "restart eval after code changes" banner |
| Docs | New local-run README (manual start per piece, own key, app+eval together, reload behaviour, skill mention); `local-setup.md` links/updates | Follow `docs/rules/docs-rules.md` |
| Git hygiene | `.env.*` already git-ignored (`.gitignore`); `.env.local` covered | |

## Goals / Non-goals / Anti-goals

| Goals | Non-goals | Anti-goals |
| --- | --- | --- |
| One command runs app + eval on local code | Eval emulators | Local runs pollute or break shared eval data in ways hard to tell apart |
| Real models, real eval data | Separate local eval worker process | Any secret value committed or printed |
| Prompt/metric edit -> run -> score -> push | Changes to deployed setup/infra | Launcher silently falling back to stub models |
| Manual start documented | Auto-reload of eval backend | Legacy/compat code |

## Open risks

| Risk | Cheapest test |
| --- | --- |
| Owner ADC lacks Firestore/bucket/secret access on `onolys-eval` | `gcloud secrets versions access latest --secret=anthropic-api-key-eval --project onolys-eval >/dev/null`; `gcloud storage ls gs://onolys-eval-datasets \| head -1` |
| `localhost` not an authorized Firebase Auth domain for `onolys-eval`; API key referrer restrictions | Start eval web, attempt sign-in |
| Real STT locally needs GCP creds/Chirp quota; app web uses emulator auth so STT bucket (`SESSION_BUCKET`) absent | Run API with `ADAPTERS=real`, upload one sample |
| Local runs share Firestore with deployed eval; no isolation beyond tag; concurrent cells hit same provider limits | Start run, confirm `local-<sha>` in History |
| Eval backend config validation needs WORKER_URL/TASKS_* though unused | Boot backend with deployed values copied; confirm starts |
| Prompts/metrics read from installed vs editable package (stale code) | Edit a prompt, restart, check change in run |
| Edits mid-run: restart kills in-process local run | Documented; test by restarting during a run |
| Short git SHA of dirty tree misleading | Append `-dirty` when worktree dirty |
