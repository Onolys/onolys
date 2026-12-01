---
status: in-progress
summary: Six tasks (S01-S06) - five section commits (shared, onolys concepts, onolys reference/implementation/testing, eval, indexes/AGENTS) plus final verification for the docs rebuild.
date: 2026-12-01
---
# Tasks: 07 Docs rebuild
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/07-docs-rebuild/PRD.md. Task IDs use the `S` prefix (S01..) to avoid clashing with stage 02's numbering.

**Start gate:** [Audit PR #185](https://github.com/Onolys/onolys/pull/185) merged into `main` at `8598152d`. The docs rebuild branches from that commit and verifies its claims against the merged code.

**Rules for all tasks:** docs-only (no code, schema, prompt or config change; `docs/contracts/public/*.json` untouched). Facts come from code, config, tests and current docs, not `agent_files/` or git history. Follow `docs/rules/docs-rules.md`. One commit per task S01-S05 (the PRD's one-commit-per-section risk note). Keep a claim log (claim -> file:line or command) for the PR description, not committed. **Firebase CLI version:** wherever docs mention the Firebase CLI version, reference `.github/firebase-tools-version` (deploy jobs read that file); never hardcode a firebase-tools version number.

| # | Task | Depends on | Status |
|---|---|---|---|
| S01 | Shared section: architecture, mission check, rule 13, contracts README | none | implemented · CI pending |
| S02 | Onolys concepts | S01 | implemented · CI pending |
| S03 | Onolys reference, implementation, testing | S01 | implemented · CI pending |
| S04 | Eval section | S01 | implemented · CI pending |
| S05 | Indexes, root README, AGENTS.md | S02, S03, S04 | implemented · CI pending |
| S06 | Final verification and claim log | S05 | static checks and diagrams verified · CI pending |

## Task S01 — Shared section
What it is / what it means: The top-level pages every reader hits first (PRD R2, R4, R6). Commit 1 of 5.
What changes at a high level: Rewrite `architecture.md` with Product and Eval sections and two flowcharts, carrying one running real-fixture MITI example. Check `mission.md` against engine protocol `miti-4.2.1` and edit only stale facts. Un-defer rule 13 in `coding-rules.md`: tag `(Flag)`, delete the "docs are frozen" sentence. Rewrite `contracts/README.md` (pointer, `gen_contracts.py`, error body table, span/field conventions). Keep `specs/README.md` only if specs exist, else delete folder.
Done when: `architecture.md` has both sections and only `flowchart` Mermaid blocks (<= ~10 nodes); rule 13 has no "Defer"/"frozen" (grep); each claim is in the claim log; link check passes for touched pages.

## Task S02 — Onolys concepts
What it is / what it means: New and moved concept pages under `docs/onolys/concepts/` (R3). Commit 2 of 5.
What changes at a high level: Write `how-a-session-is-coded.md` (upload to report, who-decides table model vs code, real session example with pasted values) and `miti-protocol-and-combos.md`. Add `reflection-judge.md` only if it exists in code after audit, `transcripts-and-speakers.md` only if `reference/transcript-format.md` does not cover it. Move and rewrite `user-rating.md`. Each page: Audience line, example first, "Not to be confused with" notes.
Done when: Pages exist with Audience lines and real values (never invented, taken from fixtures or run code); no stale link to `concepts/user-rating.md`; link check passes.

## Task S03 — Onolys reference, implementation, testing
What it is / what it means: Move and rewrite the remaining product pages into `docs/onolys/{reference,implementation,testing}/` (R2, Decision 4, OPEN-1/3 defaults). Commit 3 of 5.
What changes at a high level: Rewrite `public-api.md` short (endpoints table plus link to `contracts/`). Move and rewrite configuration, transcript-format, warnings, web-email-actions; merge `logging` with `logging-and-phi` if overlapping; move `llm-client.md`. Collapse `infra.md` into one `onolys/reference/infra.md` of facts verifiable in Terraform/workflows, merging `infra-staging-first-apply.md` only if still true. Fold `staging-e2e.md`/`reference/testing.md` overlap into `onolys/testing/`; rewrite testing commands against current scripts (run or `--help` check). Firebase CLI version is referenced via `.github/firebase-tools-version`, not a literal.
Done when: Every command run or help-checked; env vars read from config; endpoint table diffed against generated OpenAPI; `grep -rIn "firebase-tools" docs --exclude-dir=agent_files` shows no hardcoded version number; old paths gone; link check passes.

## Task S04 — Eval section
What it is / what it means: Eval docs under `docs/eval/` (R3, R4). Commit 4 of 5.
What changes at a high level: New `eval/concepts/`: `what-eval-measures.md`, `datasets.md`, `combos-and-runs.md`, `metrics.md` (formulas with a worked number recomputed by running the metric code on a real item), `compare.md`. Rewrite in place `eval/reference/{backend-api,eval-datasets,eval-site}.md` (keep `backend-api.md` path; a backend test reads it) and `eval/implementation/isolated-environments.md`. Eval test commands go in `eval/implementation/`. Eval deploy/CLI mentions use `.github/firebase-tools-version`. Dataset text quoted only as present in fixtures, per `core-rules.md`.
Done when: All five concept pages exist with Audience lines; metric numbers reproduced by a run recorded in the claim log; the backend test that reads `backend-api.md` still passes (run it); link check passes.

## Task S05 — Indexes, root README, AGENTS.md
What it is / what it means: Navigation and pointers (R7). Commit 5 of 5.
What changes at a high level: Rewrite `docs/README.md` (reading order) and a `README.md` in every folder under `docs/` (except `agent_files/`, `contracts/public/`) listing every file with one line. Replace AGENTS.md "Where docs go" table with the R7 table; fix the engine README link and any "docs frozen" wording; update root `README.md` doc links.
Done when: Script diff of `ls` vs README links is empty for every folder; AGENTS.md table matches R7; no link to a moved or deleted page; link check passes.

## Task S06 — Final verification
What it is / what it means: Prove the PRD acceptance criteria and re-verify facts late audit fixes may have changed.
What changes at a high level: No new content except fixes. Run the PRD acceptance greps (banned terms, stale paths), Audience-line script, folder-index script, Mermaid type/size check, confirm the `diff` contains no code/schema/prompt/config files, confirm the repo link check workflow (`.github/workflows`) exists and passes on the branch (no new CI task needed), and finalise the claim log for the PR description.
Done when: Every acceptance criterion in the PRD passes with command output recorded; fixes land as a follow-up commit; owner review items (eval concepts, MITI wording, `mission.md`) are listed as deferred manual steps.
