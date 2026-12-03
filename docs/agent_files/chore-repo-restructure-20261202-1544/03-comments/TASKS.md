---
status: draft
summary: 22 tasks, one PR - rule 12 + lint with shrinking baseline, owner sample gate, 19 comment-backfill batches, closing verification
date: 2026-12-03
---

# Tasks: 03-comments (Part 3 of repo restructure)

Source of truth: [PRD.md](PRD.md). One PR on `chore/restructure-03`, branched from `main` after 02 merged. No `[OPEN]` items. Every batch is comment-only: no logic, rename or signature change. CI already runs the test suites and the contracts `git diff --exit-code` gate on push, so there is no CI-wiring task; local checks are ruff and eslint only. Max 2 agents at once, and only on different packages. Commit format for batches: `03-comments: Task N - <batch>`.

**Re-measure at planning time (2026-12-03, post-02 folders).** Python public gaps by `ruff --select D101,D102,D103` on `src/`: engine 126 (80 classes), api 396 (116 classes), eval core 99 (39), eval backend 265 (111); public classes sum 346, matching the PRD. Private functions need an AST count at Task 1. TS counts not re-measured (no `node_modules` in the planning worktree); Task 1 does the eslint dry run. Drift: the PRD's api batches map to post-02 folders as: `external/` 138 (gcs 48, voice 37, stt 16, email 14, firestore 13, other 10), `routes/` 76, `utils/` 46, `sessions/` 40, `voice/` 19, `tasks/` 19, `usage/` 17, rest ~40. Engine is now all under `implementation/` (scoring 29, report 28, llm 28, core 23, steps 16, utils 2). No meaningful change in totals.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Rule 12, lint on with per-folder baseline, re-measure | 02 merged | todo |
| 2 | Owner sample review (MANUAL GATE) | 1 | todo |
| 3 | Backfill E1: engine steps | 2 | todo |
| 4 | Backfill E2: engine llm + scoring | 3 | todo |
| 5 | Backfill E3: engine report + core + utils | 4 | todo |
| 6 | Backfill A1: api external firestore + gcs | 2 | todo |
| 7 | Backfill A2: api external rest incl. voice | 6 | todo |
| 8 | Backfill A3: api routes (contracts regen) | 7 | todo |
| 9 | Backfill A4: api utils + auth + top-level | 8 | todo |
| 10 | Backfill A5: api voice + tasks | 9 | todo |
| 11 | Backfill A6: api sessions, pipeline, audio, usage, rating, runs, reports | 10 | todo |
| 12 | Backfill C1: eval core | 2 | todo |
| 13 | Backfill C2: eval core | 12 | todo |
| 14 | Backfill B1: eval backend | 2 | todo |
| 15 | Backfill B2: eval backend | 14 | todo |
| 16 | Backfill B3: eval backend | 15 | todo |
| 17 | Backfill B4: eval backend | 16 | todo |
| 18 | Backfill W1: onolys web design-system | 2 | todo |
| 19 | Backfill W2: onolys web features + api + top | 18 | todo |
| 20 | Backfill V1: eval web compare | 2 | todo |
| 21 | Backfill V2: eval web rest | 20 | todo |
| 22 | Closing verification | 5, 11, 13, 17, 19, 21 | todo |

Parallelism: after Task 2, up to two package chains run side by side (engine E, api A, eval core C, eval backend B, onolys web W, eval web V). Pair chains that share no files. Tasks 8, and any batch touching route handlers, must finish and commit before the next api batch starts.

## Task 1 — Rule 12, lint on with per-folder baseline, re-measure
What it is / what it means: Put the rule and its enforcement in place first, so CI stays green and new code cannot add gaps in finished folders (PRD decision 5).
What changes at a high level: Replace rule 12 in the coding rules with the R1 text (number unchanged). Add D101/D102/D103 to `select` in the four Python `pyproject` ruff blocks, with tests, tools and scripts ignored (src only). Add `eslint-plugin-jsdoc` 65.6.3, pinned exact, to both web apps with lockfiles updated, and one `jsdoc/require-jsdoc` block in the shared `eslint.base.js` (R3). Add a per-folder baseline (ruff per-file-ignores, eslint ignores) listing every folder with gaps. First, re-measure: ruff statistics per package, AST count of private items, and the eslint dry run; adjust batch boundaries to post-02 folders and record any drift in the PR notes.
Done when: ruff passes in all four packages and `npm run lint` passes in both web apps; baseline has one entry per batch folder; removing a comment from a folder not in the baseline fails lint; rule 12 text matches R1.

## Task 2 — Owner sample review (MANUAL GATE)
What it is / what it means: A manual gate. The owner approves what a "good" comment looks like before any agent writes ~1,600 of them. It blocks every batch (Tasks 3-21).
What changes at a high level: An agent writes a 20-item sample, mixed across packages: 8 Python (7 functions and 1 class), 8 TS, 4 route handlers. Present it as a table (file, signature, comment), written to the R5 standard and shown in a note, not committed to source. The owner approves or gives corrections; corrections are folded into the batch instructions.
Done when: Owner has replied "approved" (or approved with edits recorded). Agents do not start Task 3 or any later batch before this.

## Task 3 — Backfill E1: engine steps
What it is / what it means: Add 1-2 line plain-words docstrings to every named function and class in the engine `implementation/steps` folder (about 80 items including private ones and classes).
What changes at a high level: Comment lines only, in the R5 style. Remove this folder's baseline entry.
Done when: (a) the R5 self-check (throwaway script, not committed) flags 0 comments; (b) `git diff` shows only added comment lines; (c) ruff passes for the engine; (d) the folder's baseline entry is gone; (e) dev-review samples 10 comments against R5. One commit.

## Task 4 — Backfill E2: engine llm + scoring
What it is / what it means: Same as Task 3 for `implementation/llm` and `implementation/scoring` (about 75 items).
What changes at a high level: Comment lines only; remove both baseline entries.
Done when: Same five checks as Task 3 (self-check 0 flags, diff only comments, engine ruff passes, entries removed, dev-review sample of 10). One commit.

## Task 5 — Backfill E3: engine report + core + utils
What it is / what it means: Last engine batch: `implementation/report`, `core` and `utils` (about 76 items). It also removes the final engine baseline entry.
What changes at a high level: Comment lines only; engine baseline becomes empty.
Done when: Same five checks as Task 3, plus zero D101/D102/D103 hits across engine `src/`. One commit.

## Task 6 — Backfill A1: api external firestore + gcs
What it is / what it means: Comment the API's storage adapters (about 100 items; gcs alone has 48 public gaps).
What changes at a high level: Comment lines only in `external/firestore` and `external/gcs`; remove their baseline entries.
Done when: Same five checks as Task 3, with ruff run for the API package. One commit.

## Task 7 — Backfill A2: api external rest incl. voice
What it is / what it means: The rest of the API `external/` folder: voice, stt, email, cloud_tasks, firebase_auth and the others (about 90 items).
What changes at a high level: Comment lines only; remove the remaining `external/` baseline entries.
Done when: Same five checks as Task 3, with ruff run for the API package. One commit.

## Task 8 — Backfill A3: api routes (contracts regen)
What it is / what it means: Route handlers in `routes/` (about 90 items; 76 public gaps). FastAPI publishes a handler's docstring as the OpenAPI `description`, so these comments are consumer-facing text, which the owner accepted.
What changes at a high level: Comment lines only in `routes/`, written for API consumers. In the same commit, regenerate `openapi.json`, `docs/contracts/public` and the web `schema.d.ts` so the CI `git diff --exit-code` gate passes. Remove the `routes/` baseline entry.
Done when: Same five checks as Task 3, plus the regenerated contract files are the only non-comment diff and a second regeneration produces no change. One commit.

## Task 9 — Backfill A4: api utils + auth + top-level
What it is / what it means: `utils/`, `auth/` and top-level modules such as `app.py` and `factory.py` (about 85 items; utils has 46 public gaps).
What changes at a high level: Comment lines only; remove those baseline entries.
Done when: Same five checks as Task 3, with ruff run for the API package. One commit.

## Task 10 — Backfill A5: api voice + tasks
What it is / what it means: The `voice/` and `tasks/` feature folders (about 90 items).
What changes at a high level: Comment lines only; remove their baseline entries. If any route handler is touched, regenerate the contracts in the same commit.
Done when: Same five checks as Task 3, with ruff run for the API package. One commit.

## Task 11 — Backfill A6: api sessions, pipeline, audio, usage, rating, runs, reports
What it is / what it means: The remaining API feature folders (about 95 items; sessions has 40 public gaps). Last API batch, so it also removes the final API baseline entry.
What changes at a high level: Comment lines only; API baseline becomes empty. Regenerate contracts only if a route handler is touched.
Done when: Same five checks as Task 3, plus zero D101/D102/D103 hits across API `src/`. One commit.

## Task 12 — Backfill C1: eval core
What it is / what it means: First half of eval core (about 75 items; `convert/` has most of the gaps).
What changes at a high level: Comment lines only; remove the matching baseline entries.
Done when: Same five checks as Task 3, with ruff run for eval core. One commit.

## Task 13 — Backfill C2: eval core
What it is / what it means: Second half of eval core (about 76 items): gold, manifest, metrics, summary and the rest. Final eval core batch.
What changes at a high level: Comment lines only; eval core baseline becomes empty.
Done when: Same five checks as Task 3, plus zero D101/D102/D103 hits across eval core `src/`. One commit.

## Task 14 — Backfill B1: eval backend
What it is / what it means: First eval backend batch (about 80 items), starting with the biggest folders: `compare/` (64 public gaps) and `runs/responses`.
What changes at a high level: Comment lines only; remove the matching baseline entries. Route handlers get consumer-facing text; if the eval backend publishes a contract or generated web types, regenerate them in the same commit.
Done when: Same five checks as Task 3, with ruff run for eval backend. One commit.

## Task 15 — Backfill B2: eval backend
What it is / what it means: Second eval backend batch (about 80 items): uploads, eval_cells and `app`.
What changes at a high level: Comment lines only; remove the matching baseline entries; regenerate any generated contract if a route handler is touched.
Done when: Same five checks as Task 3, with ruff run for eval backend. One commit.

## Task 16 — Backfill B3: eval backend
What it is / what it means: Third eval backend batch (about 80 items): catalog, reports, reports_routes, eval_sessions and eval_group.
What changes at a high level: Comment lines only; remove the matching baseline entries; regenerate any generated contract if a route handler is touched.
Done when: Same five checks as Task 3, with ruff run for eval backend. One commit.

## Task 17 — Backfill B4: eval backend
What it is / what it means: Last eval backend batch (about 80 items): scheduler, access, config, auth and the small modules. Also removes the final baseline entry.
What changes at a high level: Comment lines only; eval backend baseline becomes empty.
Done when: Same five checks as Task 3, plus zero D101/D102/D103 hits across eval backend `src/`. One commit.

## Task 18 — Backfill W1: onolys web design-system
What it is / what it means: JSDoc one-liners on top-level functions, components and classes in `onolys/web/src/design-system` (about 117 items: ui 51, auth 48, lib 10, components 7).
What changes at a high level: `/** ... */` comment lines only; remove the design-system baseline entry in the shared eslint config.
Done when: Same five checks as Task 3, with `npm run lint` and typecheck for onolys web instead of ruff. One commit.

## Task 19 — Backfill W2: onolys web features + api + top
What it is / what it means: The rest of onolys web `src/`: features, api, app and top-level files (about 98 items). Final onolys web batch.
What changes at a high level: JSDoc comment lines only; onolys web baseline becomes empty. The generated `schema.d.ts` is excluded from the rule and stays untouched here.
Done when: Same five checks as Task 3, plus zero `jsdoc/require-jsdoc` hits in onolys web. One commit.

## Task 20 — Backfill V1: eval web compare
What it is / what it means: JSDoc one-liners across `eval/web/src/compare` (about 80 items; compare has the most gaps).
What changes at a high level: `/** ... */` comment lines only; remove the matching baseline entry.
Done when: Same five checks as Task 3, with `npm run lint` and typecheck for eval web. One commit.

## Task 21 — Backfill V2: eval web rest
What it is / what it means: The rest of eval web: new-run, history, run, ui and top-level files (about 80 items). Final eval web batch.
What changes at a high level: JSDoc comment lines only; eval web baseline becomes empty. `src/generated/**` stays excluded.
Done when: Same five checks as Task 3, plus zero `jsdoc/require-jsdoc` hits in eval web. One commit.

## Task 22 — Closing verification
What it is / what it means: Prove the lint is real and the baseline is gone. No new code.
What changes at a high level: Confirm no baseline entries remain in any ruff config or eslint config. Run the deliberate-removal check once: delete the comment from one public Python function, one public Python class and one top-level TS function, confirm each fails lint, then revert. Walk the PRD acceptance criteria. The backfill diff contains only comment lines plus regenerated `openapi.json`, `docs/contracts`, `schema.d.ts`; tests/tools/scripts untouched.
Done when: Zero baseline entries; ruff and `npm run lint` pass everywhere; all three removal checks failed lint and are reverted (clean tree); R5 self-check over the whole tree flags 0; CI green, including the contracts diff gate.

## Testing note
This is comment and lint work, so there are no new unit tests. Coverage is the lint checks (ruff D101/D102/D103, `jsdoc/require-jsdoc`), the deliberate-removal negative check in Task 22, and the existing CI test suites and contracts gate on the PR. Local runs are ruff, eslint and typecheck only.

## Manual steps (owner)
- Task 2: review the 20-item sample table (8 Python, 8 TS, 4 route handlers) and reply "approved" or send corrections. Nothing else starts before that.
- Merge the PR after CI is green.
