---
status: in-progress
summary: 15 tasks, one PR - R0 re-check vs 02, path sweep, 5 new pages + 5 diagrams, glossary, README index, rules 9/10, comment-only refs in one last commit, closing verification; no CI job
date: 2026-12-03
---

# Tasks: 04-docs (Part 4 of repo restructure)

Source of truth: [PRD.md](PRD.md). One PR on `chore/restructure-04`, branched from `main` after 03 merged. No `[OPEN]` items. Docs and comments only, no behaviour change. Per decision 24 there is no new CI job: existing `repo-docs-links` (lychee, offline + anchors, in `repo-checks.yml`) must stay green, and the PRD's manual/grep checks (AC a-d) are run by the agent and pasted in the PR body (nothing committed). Max 2 agents at once, on different files only. Commit format: `04-docs: Task N - <name>`.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | R0 re-check vs 02 path maps + re-audit | 03 merged | done |
| 2 | Path sweep of `docs/` pages + page rename | 1 | done |
| 3 | Package README path sweep | 1 | done |
| 4 | `container-images.md` fix + `futures.md` note | 2 | done |
| 5 | `session-lifecycle.md` + D3 | 2 | done |
| 6 | `engine-internals.md` + D2 | 2 | done |
| 7 | `release-flow.md` + D4 | 2 | done |
| 8 | D1 in `architecture.md`, D5 in `what-eval-measures.md`, `public-api.md` refresh | 2 | done |
| 9 | `glossary.md` | 5, 6, 7, 8 | done |
| 10 | `troubleshooting.md` | 5, 7 | done |
| 11 | `docs/README.md` walkthrough + index, folder READMEs | 4, 9, 10 | done |
| 12 | Docs rules 9 reworded, 10 added | 11 | done |
| 13 | Pre-final acceptance checks | 3, 12 | done |
| 14 | Comment-only doc refs (ONE last commit) | 13 | done |
| 15 | Closing verification | 14 | in-progress |

The post-03 audit found that eight of the nine planned comment references were already fixed. Task 14 fixed the remaining reference and three additional stale references. Record Task 15 remote CI results in the PR body so the Task 14 comment commit stays last.

Parallelism: after Task 2, Tasks 3 and the page tasks 5-8 touch disjoint files; run at most two at once.

## Task 1 — R0 re-check vs 02 path maps + re-audit
What it is / what it means: The PRD was written before 02 existed. Every post-02 name it uses must be confirmed against what actually merged, or later pages cite wrong paths (R0, decision 21).
What changes at a high level: Diff each name the PRD assumes (`engine-internals`, `eval-infrastructure.md`, `contracts/public/<group>/`, `utils/constants.py` for D3, `utils/log.py`, `external/*`, `AllowedPipeline`/`allowed_pipelines.yaml`, `scripts/ci/tests/`, `SESSION_BUCKET`) against 02's path maps and the merged tree. Re-run the R1 stale audit on post-03 `main` and re-measure all counts. Record the corrected name table and counts as a short note for later tasks (PR notes, not committed to docs). No docs edits yet.
Done when: Every name is marked confirmed or corrected with the real path (`ls`/`grep` evidence); the 9 code-comment refs and the package README line counts are re-measured; any PRD/task drift is recorded.

## Task 2 — Path sweep of `docs/` pages + page rename
What it is / what it means: Part 2 moved code, so ~160 links and prose references in `docs/` point at old locations (R1, 02 rows).
What changes at a high level: Fix moved paths, `AUDIO_BUCKET`/"audio bucket" to `SESSION_BUCKET`/"session bucket", infra secret-pinning text, contracts flat paths, `coding-rules.md` rule 1 examples, `AGENTS.md`/root `README.md` links only. Rename `isolated-environments.md` to `eval-infrastructure.md` (decision 8) and update its inbound links. Rename the concepts page to `miti-protocol-and-allowed-pipelines.md` if 02 did not, and replace "combo" wording with "allowed pipeline" (eval "model combo" stays). Leave `agent_files/` alone.
Done when: Lychee-equivalent link check passes (`repo-docs-links` locally or on push); AC grep for `docs/(reference|implementation)/|AUDIO_BUCKET|secret_versions|isolated-environment|combos\.yaml` over `docs` returns 0; every backticked path under `docs/` exists (AC a, docs part).

## Task 3 — Package README path sweep
What it is / what it means: Package READMEs use pre-`onolys/` roots today (30 lines) plus paths 02 moved; 04 owns the whole sweep (decision 11, owner decision 26).
What changes at a high level: Fix commands and paths in the `onolys/{api,engine,web,infra}` READMEs, `onolys/web/tests/e2e/README.md`, `eval/infra/README.md` and any other package README. The engine README's "Layout" section is left for Task 6 to absorb.
Done when: grep for `api/scripts/dev.sh`, `pytest engine`, `cd api`, quickstart and old layout names across package READMEs returns 0; each documented command path exists (`test -e` loop, AC a, README part); no moved path remains.

## Task 4 — `container-images.md` fix + `futures.md` note
What it is / what it means: 01 removes ffmpeg from the eval image, so `container-images.md` is wrong; owner decision 23 gives the fix to 04. `futures.md` gets the feature-flags note (decision 22; 01 already removed the dead links).
What changes at a high level: Remove the eval-ffmpeg claim and the "pins must align" text from `container-images.md` (intro + "Update pins"), describing the image as it is now. Add a short feature-flags note to `futures.md`, stating it is not built.
Done when: grep `ffmpeg` in `container-images.md` shows no eval claim; `futures.md` contains the note and no link to `agent_files/chore-audit-*`; link check passes.

## Task 5 — `session-lifecycle.md` + D3
What it is / what it means: A new concepts page showing session states end to end (R2, R4 D3).
What changes at a high level: Write the page in `onolys/concepts/`: one Mermaid flowchart of the 10 states, caption "delete reachable from all but `deleting`", and a `Source:` line naming `STATES`/`TRANSITIONS` in the post-02 API `utils/constants.py`. Cite code at write time (rule 2); no version history.
Done when: Hand comparison of diagram edges against `TRANSITIONS` (delete edges aside) matches (AC c); 10 nodes max; mermaid renders (preview or `mermaid` CLI parse); link check passes.

## Task 6 — `engine-internals.md` + D2
What it is / what it means: A new implementation page explaining how the engine is configured and laid out (R6, R4 D2).
What changes at a high level: Cover the `config/` vs `implementation/` package map, how a pipeline file becomes steps (loader, registry, run state), where protocol/prompts/fewshot/routes load from, how to add a step or evaluation, and the public surface. Add D2 (YAML to loader to class) with a `Source:` line naming the YAML headers and loader docstrings. Move the engine README's "Layout" here; README keeps usage and test commands and links to the page.
Done when: D2 has at most ~10 nodes and a `Source:` line; every cited path exists (AC a); engine README links to the page and has no Layout duplicate; mermaid renders; link check passes.

## Task 7 — `release-flow.md` + D4
What it is / what it means: A new implementation page for how code reaches staging and prod (R2, R4 D4).
What changes at a high level: Describe PR CI, staging auto-deploy (scope, build, api/worker/voice, rules, web, smoke), prod dispatch (resolve digest, review, deploy, tag) and eval-deploy beside it. D4 follows, with `Source:` naming the four workflow files. Use the post-01 state (no `v*` trigger).
Done when: Every job id in D4 exists in `prod-ci.yml`, `prod-deploy-staging.yml`, `prod-deploy-prod.yml` or `eval-deploy.yml` (grep each); at most ~10 nodes; mermaid renders; link check passes.

## Task 8 — D1, D5 and `public-api.md` refresh
What it is / what it means: Replace the two out-of-date or too-small pictures and refresh the endpoint table (R4 D1/D5, R2, decision 6, 10).
What changes at a high level: In `architecture.md`, replace the product diagram with D1 (upload through report ready) with `Source:` naming `miti/pipeline.yaml` step `use:` names and API `routes/`; the eval diagram stays. In `what-eval-measures.md`, replace the 4-node chart with D5 (launch to compare) with `Source:` naming the eval backend modules. Refresh the `public-api.md` endpoint table (29 operations after 01).
Done when: D1 steps match the `use:` names in the pipeline YAML; D5 modules exist; each diagram at most ~10 nodes with `Source:`; every `METHOD /path` in `public-api.md` appears in `openapi.json` and vice versa (`jq` one-liner, AC d); mermaid renders; link check passes.

## Task 9 — `glossary.md`
What it is / what it means: Define terms that mean different things in product vs eval (`combo`, `pipeline`, `evaluation`, `run`) and every other R5 term (R5, decision 4).
What changes at a high level: Alphabetical, one line each, each linking to the page that explains it, covering the Product, MITI, Engine, Eval and Ops groups in R5. "Allowed pipeline" is used; the old "combo" appears at most once as a changelog-style note; eval "model combo" is distinguished.
Done when: Every R5 term is present (checked against the list in the PRD; behaviour code, global and evaluation ids match `protocol.yaml`, `allowed_pipelines.yaml`, states match `constants.py`); every link target exists; link check passes.

## Task 10 — `troubleshooting.md`
What it is / what it means: A symptom-to-fix page, one top-level file (R7, decision 5).
What changes at a high level: Four symptom, cause, fix tables: local setup (ports 8080/9099, Java 21, ffmpeg, Firebase CLI pin), stuck/failed session (state + error `code`, user-actionable codes from `ERROR_CODES` only, linking contracts for the full list), CI/deploy (link check, contracts diff, staging scope skip, prod digest), eval (allowlist, `duplicate_runs`, `model_kind_mismatch`). Every table row cites its source.
Done when: Each error code named exists in `ERROR_CODES` (grep); each pin, port and command is verified against the current files; four sections present; link check passes.

## Task 11 — `docs/README.md` walkthrough + index, folder READMEs
What it is / what it means: The single entry page that gives "full understanding from one page" (R8, decision 2).
What changes at a high level: Rewrite `docs/README.md`: what Onolys does (3 sentences), 6 numbered session-flow lines linking D1, where each part lives (web/api/engine/infra/eval to folder to doc), "I want to..." routing (use, contribute, operate, evaluate), and a one-line index of every page grouped by folder. Update the `onolys/{concepts,implementation}` and `eval/implementation` folder READMEs for the new and renamed pages (rule 7).
Done when: `git ls-files 'docs/**/*.md'` minus `agent_files` equals the set linked from `docs/README.md` (AC b); folder READMEs list `eval-infrastructure.md`, `miti-protocol-and-allowed-pipelines.md` and the new pages; link check passes.

## Task 12 — Docs rules 9 reworded, 10 added
What it is / what it means: Drift control without a CI job (R3, decisions 1, 3). Rule numbers are cited, so no renumbering.
What changes at a high level: In `docs-rules.md`, reword rule 9 ("docs change in the same PR") to name paths, pipeline and diagrams; append rule 10: every page is listed in `docs/README.md`, every diagram is followed by a `Source:` line naming the code or config file it mirrors; enforced by review and the acceptance checks.
Done when: Rule count is 10 and no earlier rule number changed; all 5 diagrams satisfy rule 10 (grep `Source:` after each mermaid block); link check passes.

## Task 13 — Pre-final acceptance checks
What it is / what it means: Run every AC check before the last commit, so nothing leaks into it (AC list; R9 says no README or `docs/` edits go in the final commit).
What changes at a high level: Run the stale grep from the AC across `docs onolys eval scripts .github` (excluding `agent_files`, `resend_api_key`); the path-existence check for backticked paths in docs, root `*.md`, package READMEs; the "combo" check; the index check; the D3 and `openapi.json` comparisons. Fix only docs-side findings, as small commits.
Done when: Stale grep returns 0 except the 9 known code-comment refs awaiting Task 14; path-existence has no misses outside those 9; "combo" appears only as eval "model combo" plus at most one note; outputs saved for the PR body.

## Task 14 — Comment-only doc refs (ONE last commit)
What it is / what it means: The 9 comment refs in workflows, `*.tf`, YAML and code point at non-existent docs; owner decision 25 puts them all in a single final commit so path-filtered infra/CI runs once (R9, decision 13).
What changes at a high level: Repoint the refs in `infra/staging/routes.yaml`, both `services.tf`, API `constants.py`, eval `identity.tf`, `prod-deploy-prod.yml` (2) and `prod-deploy-staging.yml` (2) to the pages that now exist (post-02 paths from Task 1). Comments only; no package README or `docs/` change here.
Done when: `git diff` shows only comment lines in exactly these files in one commit; `actionlint`/`repo-actionlint` and `terraform fmt -check` clean for touched files; the stale grep returns 0 repo-wide; this is the last commit of the PR.

## Task 15 — Closing verification
What it is / what it means: Prove the PR meets the acceptance criteria. No new content.
What changes at a high level: Re-run the full AC grep and path checks on the final tree, confirm lychee (`repo-docs-links`) and `repo-required` pass in CI after push, and paste the one-off check outputs in the PR body. Walk the PRD acceptance list.
Done when: All AC items pass; `repo-docs-links`, `repo-actionlint` and `repo-required` are green on the PR; the PR body carries checks (a)-(d) output; Task 14 is confirmed as the last commit.

## Testing note
Docs-only work, so no unit tests. Coverage is the existing `repo-docs-links` job plus the manual/grep checks (a)-(d), rule-10 `Source:` lines, and mermaid render checks. No new CI job (decision 24; `check_docs.py` is a deferred idea).

## Manual steps (owner)
- Read through `docs/README.md` and `glossary.md` and answer: "full understanding from one page?" (the goal is subjective). Run after Task 11, before merge.
- Merge the PR after CI is green.
