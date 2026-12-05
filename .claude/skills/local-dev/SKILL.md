---
name: local-dev
description: Run the Onolys app and the eval site on local code with real model keys, using scripts/local-dev.sh. Use when the user says "run locally", "local eval", "run the app and eval on local code", "run with local key", or wants code edits to show up without a deploy.
---

# Run the app and eval on local code

Launcher: `scripts/local-dev.sh [all|app-only|eval-only] [--check] [--dry-run]`. Full reference: `docs/local-run.md`. Read it for anything not covered here.

Run from the repo root. Default mode is `all`. Use `app-only` or `eval-only` when the user wants just one side (`eval-only` needs no Java and no emulators).

## Never print secrets

- Never print, echo, cat or paste the contents of `.env.local` or any key value. Not in commands, not in replies.
- The launcher redacts key values itself. `--dry-run` is safe to show.

## Pick a branch

1. User says "run with local key": go to **Branch C**.
2. Else if `.env.local` exists at the repo root (`test -f .env.local`, do not read it): **Branch A**.
3. Else: **Branch B**.

### Branch A: `.env.local` exists

Keys come from `.env.local`. If it sets any of the four LLM keys it must set all four (a partial set is an error, no merge with Secret Manager). `ALLOWED_EMAILS` and `UID_HMAC_KEY` not in the file fall back to Secret Manager.

1. `scripts/local-dev.sh --check [mode]`. Fix failures (see below), rerun until `preflight ok`.
2. Start it (see **Start it**).

### Branch B: no `.env.local`, use Secret Manager

Keys come from Secret Manager in project `onolys-eval` through Application Default Credentials (ADC). Values stay in the process environment only.

1. `scripts/local-dev.sh --check [mode]`. Secret Manager needs working ADC and read access to the secrets, so expect ADC failures here first.
2. If it fails for missing secret access and the user has their own keys, offer Branch C.
3. Start it.

### Branch C: "run with local key"

1. If `.env.local` already exists, do not overwrite it. Tell the user and ask whether to reuse it (Branch A).
2. Otherwise print this template, placeholders only, and ask the user to create `.env.local` at the repo root and fill it in themselves. It is git-ignored.

```sh
ANTHROPIC_API_KEY=
GEMINI_API_KEY=
OPENAI_API_KEY=
TYPESAFE_API_KEY=
# Optional, eval backend only. Left out: taken from Secret Manager.
ALLOWED_EMAILS=
UID_HMAC_KEY=
```

3. The four LLM keys are required together. `ALLOWED_EMAILS` (comma-separated emails) and `UID_HMAC_KEY` (any long random string) are optional.
4. Wait for the user to confirm the file is filled. Do not read it back. Do not write real values yourself.
5. Then go through Branch A.

## Preflight failures

`--check` prints `preflight: ...` lines to stderr. Common ones:

| Message | Fix |
| --- | --- |
| `no valid ADC` | `gcloud auth application-default login` (the user does this) |
| `ADC quota project is '...', need onolys-staging` | `gcloud auth application-default set-quota-project onolys-staging` |
| `no write access to session bucket gs://onolys-staging-sessions` | get object-create access, or set `SESSION_BUCKET` to a bucket the user can write |
| `cannot sign as service account ...` | get `roles/iam.serviceAccountTokenCreator` on that service account, or set `BLOB_SIGNER_EMAIL` to one the user can sign as (app modes only) |
| `no read access to datasets bucket gs://onolys-eval-datasets` | get read access, or set `DATASETS_BUCKET` (checked only when Secret Manager is used) |
| `no access to Secret Manager secret ...` | get access, or use Branch C |
| `no key source for ... missing from .env.local` | add every one of the four LLM keys to `.env.local` |
| `port N is in use (set X=<free port>)` | free the port or set the named variable |
| `'tool' not found on PATH` | install it (`uv`, `node`, `npm`, `gcloud`, `curl`; app modes also need Java and the Firebase CLI) |

Only the user can do `gcloud ... login` and grant access. Report those as blockers.

## Start it

The launcher runs until Ctrl-C, so never run it in the foreground. Start it with `run_in_background`, then watch the output for readiness lines (use Monitor) instead of sleeping or polling. Lines are prefixed `[app-api]`, `[app-web]`, `[eval-backend]`, `[eval-web]`. Wait for `local-dev: running ...`, then the servers' own ready lines.

Ports (override with `API_PORT`, `WEB_PORT`, `EVAL_PORT`, `EVAL_WEB_PORT`):

| Piece | Port |
| --- | --- |
| App API | 8000 |
| App web | 5173 (`http://localhost:5173`) |
| Eval backend | 8001 |
| Eval web | 5174 (`http://localhost:5174`) |

If one piece exits, the launcher stops the rest and reports which one. Ctrl-C (or stopping the background task) stops all.

## Tell the user

- App API reloads on its own. The eval backend does not: restart the launcher after eval, prompt or metric code changes. A restart ends any eval run still in progress.
- Eval runs from local land in the shared `onolys-eval` Firestore and show as `[local] ...` in History. The user may want to delete them later.
- Local app and eval use separate databases (app: emulators, eval: real Firestore).
