---
status: draft
summary: Full SP04-style rebuild of the single docs/ tree after audit fixes land - sections onolys/, eval/, shared; every page rewritten against code, Mermaid flowcharts, running examples from real fixtures, who-decides-what tables, Audience lines, README indexes, CI link check; rule 13 un-deferred.
date: 2026-11-30
---
# PRD: 07 Docs rebuild

Repo/branch: Onolys/onolys / new worktree off main after 06 fix PRs merge · Depends on: 06 (audit fixes merged; 01-05 in PR 1; 04 link check live) · Owns: everything under `docs/` except `docs/agent_files/**`; root `README.md`, `AGENTS.md` "Where docs go" table; rule 13 wording in `docs/rules/coding-rules.md`. Does NOT own: code, schemas, prompts, `docs/contracts/public/*.json` (generated), other rules.

## TL;DR
Docs-only. Rebuild the one `docs/` tree as `onolys/`, `eval/` and shared pages. Delete stale pages, rewrite every kept page from current code (not from old pages, not from `agent_files/` history), add the missing MITI and eval concept pages. Same method as SP04 (commit `4139add1`): verify claims, simple Mermaid, running examples with real values, who-decides tables, Audience lines, folder indexes. Must satisfy `docs-rules.md` (05) and pass the CI link check (04).

## Problem
Facts verified 2026-11-30 (re-verify at start; audit fixes change code):
- 31 product pages (~25k words incl. rules) are one tree with no product/eval split; `concepts/` has only `user-rating.md` and no page on how a MITI session is coded, combos, Jev, reflection judge, compare or report tabs [verified: `ls docs/concepts`].
- Eval has 4 pages (`reference/{backend-api,eval-datasets,eval-site}.md`, `implementation/isolated-environments.md`), placed by 01 in `docs/eval/{reference,implementation}/`. No eval concepts, no metrics or compare page.
- `architecture.md` (1,120 words) has no eval section.
- Giant reference pages (`infra.md` 5.9k, `staging-e2e.md` 4k, `public-api.md` 3k words) likely duplicate code, workflows or generated schemas.
- AGENTS.md "Where docs go" table lists 9 paths and links `engine/README.md`; no eval rows.
- 01 only sed-fixed paths in product docs; content is unrewritten.
- Rule 13 (`coding-rules.md`) is tagged Defer: "Not applied during the revamp (docs are frozen)".

## Goals / Non-Goals
**Goals:** every page true to the code at start of the PR; a reader can learn what MITI coding is, how a session is coded, what eval measures, and how to run both; docs-rules 1-9 all hold.
**Non-Goals:** code, schema, prompt or config changes (found bugs go to a fix list, not into this PR); reading `agent_files/` or git history for facts; deploy runbooks beyond what code/workflows state; dataset licensing text; landing repo docs; interactive diagrams.

## Requirements

### R1. Target tree
```
docs/
  README.md  mission.md  architecture.md   (shared; architecture has Product + Eval sections)
  onolys/{concepts,implementation,reference,testing}/   + README.md in each
  eval/{concepts,implementation,reference}/             + README.md in each
  rules/  specs/  contracts/  agent_files/              (kept as is)
```
Split rule: a page lives under `onolys/` or `eval/` by what it describes; both sections may have `testing/`-style pages only if code differs. Cross-cutting pages stay at top level.

### R2. Page mapping (current -> action)
| Current | Action |
|---|---|
| `mission.md` | Keep; check wording against engine protocol (`miti-4.2.1`); owner-owned text, edit only stale facts |
| `architecture.md` | Rewrite: Product section (api, engine, web, infra) + Eval section (core, backend, web, datasets), 2 flowcharts, links down |
| `README.md` | Rewrite as index of the new tree + reading order |
| `concepts/user-rating.md` | Move to `onolys/concepts/`, rewrite |
| `concepts/README.md`, `implementation/README.md`, `reference/README.md`, `testing/README.md`, `specs/README.md` | Rewrite per folder; every file listed |
| `implementation/llm-client.md`, `logging-and-phi.md` | Move to `onolys/implementation/`, rewrite |
| `implementation/infra-staging-first-apply.md` | Merge into `onolys/reference/infra.md` if still true, else delete (runbook of a one-off) |
| `reference/public-api.md` | Rewrite short: endpoints table + link to `contracts/`; delete anything the schemas already say |
| `reference/{configuration,transcript-format,warnings,web-email-actions,logging}.md` | Move to `onolys/reference/`, rewrite; merge `logging.md` + `logging-and-phi.md` if overlapping |
| `reference/infra.md`, `reference/staging-e2e.md`, `reference/testing.md` | Rewrite to what code/Terraform/workflows do; cut by merging into `testing/` where they overlap; delete sections that only repeat workflow files |
| `testing/*` (5 pages) | Move to `onolys/testing/`, rewrite commands against current scripts |
| `contracts/README.md` | Rewrite: pointer, how generated (`gen_contracts.py`), error body table, span/field conventions |
| `specs/README.md` | Keep only if specs exist; else delete folder |
| `rules/*` | Untouched except rule 13 (R6) |
| `eval/reference/{backend-api,eval-datasets,eval-site}.md`, `eval/implementation/isolated-environments.md` | Rewrite in place; keep `backend-api.md` path (a backend test reads it, per 01) |
Counts above are provisional; final list is fixed after the audit (deleted dead features drop their pages).

### R3. New pages
**Onolys (`onolys/concepts/`):**
- `how-a-session-is-coded.md`: upload/transcript -> segments -> engine run (combo, protocol `miti-4.2.1`) -> codes, globals, report, tips. Running example one real session. Who-decides table (model vs code): which codes, global scores, tips, report text; what code validates or repairs.
- `miti-protocol-and-combos.md`: what the engine ships (protocol, evaluations such as `miti`/`miti-jev`, combos, segment parts); what a combo is; engine version vs protocol version.
- `reflection-judge.md` only if it exists in code after audit; else folded into the above.
- `transcripts-and-speakers.md` if not covered by `reference/transcript-format.md`.
**Eval (`eval/concepts/`):**
- `what-eval-measures.md`: objective (from the owner-approved 06 eval objective), endpoint (`miti`), run lifecycle.
- `datasets.md`: each dataset under `eval/datasets/` (what it is, label scheme, how adapted, what it can and cannot test).
- `combos-and-runs.md`: how a run pairs dataset + engine version + combo, where results are stored.
- `metrics.md`: every metric, formula, per-line vs global, with a worked number example.
- `compare.md`: how two runs/versions are compared and read; report tabs.
Each concept page: Audience line, example first, one flowchart if it helps, a "Who decides what" table where a model and code both act, "Not to be confused with" notes for confusable terms.

### R4. Running examples and values
- One running MITI example carried through `architecture.md`, `how-a-session-is-coded.md` and the engine page: take a real fixture (engine tests/fixtures, replay data) and paste actual intermediate values.
- Eval example uses a real dataset item and a real or replayed run result; numbers in `metrics.md` recomputed by running the metric code on that item.
- Never invent a value. If no fixture yields the point, change the example, not the code.
- Datasets that are third-party text: quote at most what the fixtures already contain; follow the eval no-copy rules in `core-rules.md`.

### R5. Verification method
- Per page, a claim log in the PR description (not committed): claim -> file:line or command run. Spot-checked by reviewer; docs-rules 2.
- Commands in docs are run (or `--help` checked); paths via `ls`; env vars and defaults read from `config`/`constants`; endpoint tables diffed against the generated OpenAPI/schemas.
- Source of facts: code, config, tests, current docs. Not `agent_files/` and not git history (brief decision).
- Mermaid: plain `flowchart`, <= ~10 nodes; each rendered locally or checked on GitHub preview.

### R6. Rule 13 (frozen)
Recommend: 07 un-defers rule 13 in the same PR. Replace tag `(Defer)` with `(Flag)` and delete "Not applied during the revamp (docs are frozen); this rule takes effect after." Rationale: the "revamp" is this project; no ADRs exist in the tree, and docs-rules 9 now governs updates. Docs are NOT frozen while 01-06 run: audit fix PRs update the pages they touch (docs-rules 9, minimal edits) or leave them for 07 and say so in the PR [OPEN-2].

### R7. Indexes and AGENTS.md
- `docs/README.md` and every folder README list every file with one line (docs-rules 7), including `eval/` and `onolys/` sections.
- AGENTS.md "Where docs go" replaced by:
| Path | Purpose | Audience |
|---|---|---|
| `docs/mission.md` | Governing mission and scope | Everyone |
| `docs/architecture.md` | Product and eval design, how they fit | Everyone |
| `docs/onolys/{concepts,implementation,reference,testing}/` | Product docs by kind | Users, contributors, agents |
| `docs/eval/{concepts,implementation,reference}/` | Eval-site docs by kind | Contributors, agents |
| `docs/specs/`, `docs/contracts/` | Behaviour specs; generated API schemas | Contributors, agents |
| `docs/rules/` | Coding, core, design, infra, docs rules | Contributors, agents |
| `docs/agent_files/` | Branch-scoped agent artifacts | Coding agents |
Also fix the engine README link and any "docs are frozen" wording.

## Architecture (docs flow)
`README -> mission -> architecture -> onolys/concepts or eval/concepts -> reference -> implementation -> testing`. Concepts explain why and how to think; reference is lookup; implementation is private detail. Code refs to doc paths (e.g. `docs/contracts/public`, eval test reading `backend-api.md`) must not break: keep or update in the same commit.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Tree shape | `docs/onolys/`, `docs/eval/`, shared top level | Flat with name prefixes; per-folder docs | Brief; one index, one link check |
| 2 | Source of facts | Code + current docs | Old agent_files | Brief; clean slate |
| 3 | Rewrite vs patch | Rewrite every page | Patch stale lines | Owner wants SP04 repeat; 01 only sed-fixed paths |
| 4 | Giant reference pages | Cut to what code does not already say; link to code/schemas | Keep as is | Duplicates drift (rule 9 cost) |
| 5 | Rule 13 | Un-defer in this PR, tag Flag | Leave Defer; delete rule | Revamp ends here; rule text must not say frozen |
| 6 | Examples | Real fixture/replay values | Invented | docs-rules 2; SP04 decision 8 |
| 7 | Contracts JSON | Untouched (generated) | Hand-edit | gen_contracts owns them |
| 8 | Timing | After audit fixes | Before | Docs written once |

## Manual steps
The owner will review the eval concept pages (objective and dataset descriptions), MITI wording and clinical examples, and confirm any stale-fact edits to `mission.md`. These reviews are deferred follow-ups and do not gate implementation or merge. The governing mission wording and scope still apply, and edits to `mission.md` are limited to stale facts.

## Risks / Open Questions
- [RESOLVED: auto default - keep one page] [OPEN-1] Delete vs keep `infra.md` / `staging-e2e.md` detail. Default: keep one `onolys/reference/infra.md` of facts verifiable in Terraform/workflows; drop procedures that only repeat workflow files.
- [RESOLVED: auto default - yes] [OPEN-2] Doc edits in audit fix PRs. Default: yes, minimal, per docs-rules 9; 07 rewrites anyway.
- [RESOLVED: auto default - onolys/testing only] [OPEN-3] Page split for shared vs per-section `testing/`. Default: `onolys/testing/` only; eval test commands live in `eval/implementation/`.
- [RESOLVED: auto default] Rule 13 handled in R6.
- [DEFERRED] Interactive diagrams; docs for the landing repo.
- Risk: audit fixes change code late -> re-verify claim log at PR time; run grep checks last.
- Risk: dataset text quoted wrongly or beyond fixtures -> use fixtures only.
- Risk: PR large -> one commit per section (shared, onolys concepts, onolys ref, eval, indexes/AGENTS).

## Acceptance Criteria
- CI link check passes; every relative link under `docs/` (excluding `agent_files/`) resolves; no link to a moved or deleted page.
- `grep -rInE "onolys-eval|onolys-common|@onolys/common|rev *= *\"?[0-9a-f]{7,}|pinned to (commit|rev)|formerly|added in|was renamed|[Vv]ersion history|synced by hand" docs AGENTS.md README.md --exclude-dir=agent_files` returns nothing relevant (matches allowed only inside rules that forbid them).
- No stale path: `grep -rInE "(^|[^/a-z])(engine|web|api|infra)/" docs --exclude-dir=agent_files` shows only `onolys/`-prefixed or `eval/`-prefixed references.
- Every page outside `agent_files/` has an `Audience:` line (script: file lacks the string -> fail).
- Every folder under `docs/` (except `agent_files/`, `contracts/public/`) has a README listing every file in it (script diff of `ls` vs README links).
- Mermaid blocks all `flowchart`, <= ~10 nodes, none other types.
- Present: MITI how-coded page with who-decides table and a real-value example; eval pages for datasets, combos/runs, metrics, compare, objective; `architecture.md` with Product and Eval sections.
- Rule 13 no longer says "Defer" or "frozen".
- AGENTS.md "Where docs go" matches R7; no code, schema, prompt or config changes in the diff; claim log present in PR description.
