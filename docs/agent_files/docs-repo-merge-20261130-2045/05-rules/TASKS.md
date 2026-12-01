---
status: draft
summary: 8 docs-only tasks - rewrite rule 2, add rules 18/19, new docs-rules.md, core rule 1, rule 15 and path fixes, infra/design headers, AGENTS.md rules seam, final grep sweep.
date: 2026-12-01
---
# Tasks: 05 Rules
Source of truth: /root/projects/onolys/onolys/.worktrees/docs/repo-merge/docs/agent_files/docs-repo-merge-20261130-2045/05-rules/PRD.md. Text-only edits to `docs/rules/*.md` and the Rules section of `AGENTS.md`; code untouched. Rule-text-only tasks (1-3) can go first; tasks using final paths or names wait on 01, 02 or 04. "Tests" are verification checks (grep, link resolution, numbering).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Rule 2 rewrite and coding-rules header | none | done |
| 2 | Append rules 18 and 19 | 1 | done |
| 3 | New docs-rules.md | none | done |
| 4 | Core rule 1 root-lock wording | 01 (move) | done |
| 5 | Rule 15 rewrite and coding path fixes | 01 (move), 02 (drop-common), 2 | done |
| 6 | Design and infra header/rule fixes | 01 (move), 04 (ci-deploy) | done |
| 7 | AGENTS.md Rules section and table row | 01 (move), 3 | done |
| 8 | Final verification sweep | 1-7 | done |

## Task 1 — Rule 2 rewrite and coding-rules header
What it is / what it means: Owner dropped the size number from rule 2, and the "copied per repo" model is dead after the merge (PRD R1, R4).
What changes at a high level: Replace rule 2 with the "split by feature, never by size" text, tag Flag, no line-count limit. Replace the Enforcement and "Copied per repo" lines in the header with the new Enforcement line naming `jscpd`; delete the copied paragraph; change the intro to cover `onolys/` and `eval/`, Python and TypeScript.
Done when: grep of `docs/rules/coding-rules.md` for "500", "Copied per repo", "synced by hand" returns 0; rule 2 contains no digits; rule numbers 1-17 unchanged.

## Task 2 — Append rules 18 and 19
What it is / what it means: Two new rules appended so existing "rule N" citations stay valid (PRD R2, R3, Decisions 1, 2, 4).
What changes at a high level: Add a `## Duplication and config` heading after rule 17 with rule 18 (no duplicated code, Block, jscpd report-only then blocking, reviewer reads until it blocks) and rule 19 (one source of truth for config, Block, product config under `onolys/`, eval reads it). Rule 10 only gets its path fix later in task 5.
Done when: rules 18 and 19 exist verbatim per PRD; rules 1-17 keep their numbers (grep numbered list); rule 18 text mentions `jscpd` and the staging sentence.

## Task 3 — New docs-rules.md
What it is / what it means: A new rules file for everything under `docs/` except `docs/agent_files/` (PRD R5, Decision 5, 8).
What changes at a high level: Create `docs/rules/docs-rules.md` with the title, header paragraph, Enforcement line and nine numbered rules, each with Do/Don't and a tag (1, 2, 3, 8, 9 Block; 4-7 Flag), in the same format as the other rules files.
Done when: file has exactly 9 numbered rules, an Enforcement line, a tag and Do/Don't on each; text matches PRD R5; relative links, if any, resolve.

## Task 4 — Core rule 1 root-lock wording
What it is / what it means: Eval pin bumps no longer exist; one root `uv.lock` covers the repo (PRD R6).
What changes at a high level: Rewrite rule 1's Do to use `onolys/engine/src/onolys_engine/CHANGELOG.md`, and state that each engine version bump relocks the root `uv.lock`, with eval using the engine by local path. Header unchanged. Needs 01's final layout for the path to resolve.
Done when: rule 1 mentions "root `uv.lock`" and no "eval pin"/"pin bump"; the CHANGELOG path exists in the branch after 01; no other core-rules text differs.

## Task 5 — Rule 15 rewrite and coding path fixes
What it is / what it means: Rule 15 must stop naming `@onolys/common`, and remaining old paths in coding-rules need the merged layout (PRD R7, R8, Decision 7).
What changes at a high level: Rewrite rule 15 to point at the shared UI folder of `onolys/web` (use 02's `onolys/web/src/design-system/`, resolved in PRD). Fix rule 6 to `onolys/engine/tools/`, rule 10 to "eval has its own under `eval/`", rule 14 to `onolys/web/src/features/x` and `onolys/web/tests/features/x`.
Done when: grep for `@onolys/common`, `onolys-common`, `onolys-eval` in `docs/rules` returns 0; rule 15 names no package; every path named in coding-rules resolves in the branch after 01 and 02.

## Task 6 — Design and infra header/rule fixes
What it is / what it means: Design and infra rules still use old paths and old workflow names (PRD R8, resolved Risks).
What changes at a high level: Design header becomes "Apply to every UI: `onolys/web/` and `eval/web/`". Infra header and rule 1 take 04's final names (`prod-ci`, `prod-deploy-staging`, `prod-deploy-prod`, `prod-nightly`, `prod-pr-preview`, `eval-ci`, `eval-deploy`, `repo-checks.yml`; jobs `prod-*`, `eval-*`, `repo-duplicates`, `repo-docs-links`) and `onolys/infra/`, `eval/infra/`. Edit last, after 04's names land.
Done when: grep for `.github/workflows/ci.yml`, `nightly.yml` and bare `infra/` in `docs/rules/infra-rules.md` returns 0; each named workflow file exists in the branch; design header contains both web paths.

## Task 7 — AGENTS.md Rules section and table row
What it is / what it means: 05 owns only the "## Rules" section and the `docs/rules/` table row; 01 owns the rest of AGENTS.md (PRD R9).
What changes at a high level: Replace the Rules section with the five-paragraph version (UI paths `onolys/web/`, `eval/web/`; new docs-rules paragraph with the "anyone touching `docs/`" trigger). Update the `docs/rules/` row to mention docs rules. Touch nothing else; apply after 01's merge so no conflict.
Done when: AGENTS.md Rules lists all five rules files; table row mentions "docs rules for `docs/`"; diff outside those two spots is empty; every linked path resolves.

## Task 8 — Final verification sweep
What it is / what it means: Run the PRD acceptance checks across the finished branch state.
What changes at a high level: No edits unless a check fails. Run the combined grep for `onolys-eval|onolys-common|@onolys/common|synced by hand|Copied per repo|500` over `docs/rules` and `AGENTS.md`; confirm numbering (1-19 in coding-rules, 9 in docs-rules); confirm relative links and paths resolve; confirm `git diff` touches only listed files.
Done when: grep returns 0 matches; rule 2 has no digits; rule 15 names no package; core rule 1 mentions one root `uv.lock`; no unlisted file differs.
