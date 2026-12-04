---
status: draft
summary: Seven tasks to ship the local app+eval launcher, dev.sh overrides, [local] run prefix, skill, docs and CI wiring.
date: 2026-12-04
---

# Tasks: Local dev + local eval launcher

Source of truth: [PRD.md](PRD.md). All [RESOLVED] items are binding. Tests run in CI only (push, let CI run); locally only typecheck/lint.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | dev.sh overrides and reload | none | todo |
| 2 | `[local]` run-name prefix | none | todo |
| 3 | Launcher: preflight and key sourcing | 1 | todo |
| 4 | Launcher: process orchestration and dry-run | 1, 3 | todo |
| 5 | Docs page and index | 4 | todo |
| 6 | Skill | 4, 5 | todo |
| 7 | Launcher and docs tests, CI wiring | 4, 5 | todo |

## Task 1 — dev.sh overrides and reload
What it is: `onolys/api/scripts/dev.sh` is stub-only with no reload; the launcher needs to reuse it without duplicating emulator logic (PRD Decision 1).
What changes at a high level: `ADAPTERS` and `SESSION_BUCKET` become overridable (default stub, unchanged). `RELOAD=1` adds uvicorn `--reload` on api/engine/infra source dirs with `*.yaml` and `*.md` included. Emulator vars stay app-only. Manual `dev.sh` use is unchanged.
Done when: with no env set, `dev.sh` behaves as before; with `ADAPTERS=real RELOAD=1` it builds the real/reload invocation. Proven by the launcher dry-run tests in Task 7 (stubbed tools) plus the existing `dev.sh --check` still passing in CI.

## Task 2 — `[local]` run-name prefix
What it is: Local eval runs must be identifiable in History (Req 7, Decision 4/5).
What changes at a high level: a small helper in the eval backend run-creation path, used by `create_run` and `rerun_saved`. Only when `environment == "local"`: name `None` becomes `[local]`, else `"[local] " + name`, truncated to `MAX_RUN_NAME_CHARS` (200). Not in the dedupe key. `test` and other environments unchanged.
Done when: unit tests under `eval/backend/tests/runs/` prove: local adds the prefix, `None` yields `[local]`, a 200-char name truncates to 200, non-local unchanged, both `create_run` and `rerun_saved` apply it. Runs in the existing `eval-backend` CI job.

## Task 3 — Launcher: preflight and key sourcing
What it is: the first half of `scripts/local-dev.sh [all|app-only|eval-only] [--check] [--dry-run]` (Req 1-3, Decision 6/9).
What changes at a high level: mode parsing; `--check` and pre-start preflight: tools (uv, node, gcloud; java and firebase only when app runs), free ports with override var named in the error, ADC valid, quota project must be `onolys-staging` (hint `gcloud auth application-default set-quota-project onolys-staging`), staging session bucket write access, secret and datasets-bucket access when `.env.local` is not the key source. Key precedence: `.env.local` per group, else Secret Manager into process env only; four key names ANTHROPIC/GEMINI/OPENAI/TYPESAFE `_API_KEY`; eval refuses to start naming whichever of `ALLOWED_EMAILS` / `UID_HMAC_KEY` is missing from both sources. Values never echoed.
Done when: tests (Task 7) with stubbed tools prove non-zero exit with a named reason for each: missing tool, busy port, no ADC, wrong quota project, no key source, no secret access, no bucket access, missing ALLOWED_EMAILS/UID_HMAC_KEY; and exit 0 on a healthy stub setup.

## Task 4 — Launcher: process orchestration and dry-run
What it is: the second half of the launcher: start and stop the four pieces (Req 4-6, Decision 2).
What changes at a high level: app API via `dev.sh` with `ADAPTERS=real`, `RELOAD=1`, `SESSION_BUCKET` set to the staging bucket; eval backend on 8001 with `ENV=local`, no reload, "restart after code changes" banner, emulator vars removed via `env -u`, `CORS_ORIGINS=http://localhost:5174`, the PRD env table; eval web on 5174 with the 7 `VITE_*` values exported (Firebase config fetched via Management API with ADC). Each piece under `setsid`, labeled prefixed logs, trap on INT/TERM/EXIT sends TERM to groups, waits, then KILL. `--dry-run` prints each command and env names with secrets redacted. Verify Vite env precedence vs `eval/web/.env.local` and editable workspace sources (Risks 3, 7) and document the result.
Done when: dry-run tests prove: four processes shown, app has `ADAPTERS=real`, eval has no emulator vars, secrets redacted. Manual check (owner) covers Ctrl-C leaving no listeners.

## Task 5 — Docs page and index
What it is: manual path and own-key setup documentation (Req 9, Decision 7).
What changes at a high level: new `docs/local-run.md` (manual commands per piece, own-key `.env.local` setup including optional overrides, app+eval together, reload behaviour, staging session bucket and quota project, shared-Firestore `[local]` note, skill mention); link from `docs/onolys/testing/local-setup.md`; index entry in `docs/README.md` and any folder READMEs.
Done when: the repo-docs-links Lychee check passes in CI and the docs-consistency test (Task 7) passes.

## Task 6 — Skill
What it is: `.claude/skills/local-dev/SKILL.md` driving the launcher (Req 8).
What changes at a high level: three branches: `.env.local` exists, so run with it; absent, so Secret Manager; user says "run with local key", so print the `.env.local` template (4 LLM keys, optional `ALLOWED_EMAILS`, `UID_HMAC_KEY`), wait, then run. Points at `docs/local-run.md`.
Done when: a skill-structure check in the Task 7 test file confirms the file exists with valid frontmatter and mentions all three branches and the launcher path.

## Task 7 — Launcher and docs tests, CI wiring
What it is: `scripts/ci/tests/test_local_dev.py` (Req 10, Decision 8). CI finding: existing jobs name `scripts/ci/tests` files explicitly (prod-guards, eval-guards, repo-checks), so a new file is NOT picked up automatically. The eval prefix test under `eval/backend/tests/runs/` is already covered by `pytest eval/backend` in eval-backend.
What changes at a high level: test file covers `--check` and `--dry-run` with stubbed tools (cases from Tasks 3-4) and docs-vs-launcher env-name consistency in both directions. Add one step to the `repo-docs-links` job in `.github/workflows/repo-checks.yml` running it (`python3 -m unittest discover -s scripts/ci/tests -p test_local_dev.py`), within the 5-minute job limit.
Done when: CI `repo-docs-links` runs and passes the new step; jscpd (repo-duplicates) passes on the new bash.

## Closing note — owner manual steps
- Confirm Speech-to-Text API/permissions and the `onolys-staging` quota project on the ADC identity.
- Run `gcloud auth application-default login` if ADC is stale.
- First live run: sign in to eval web with an allowlisted account; confirm Ctrl-C leaves no listeners.
