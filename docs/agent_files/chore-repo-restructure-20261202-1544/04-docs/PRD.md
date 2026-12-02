---
status: draft
summary: Docs refresh after Parts 1-3 - start-here README with full index, 5 mermaid diagrams, glossary, engine internals, troubleshooting, release-flow and session-lifecycle pages, stale/path sweep, and a small CI docs checker.
date: 2026-12-02
---

# PRD: 04-docs (Part 4 of repo restructure)

Repo/branch: `Onolys/onolys`, new branch off `main` after 03 merges · Depends on: 03 merged (so 01 and 02 too; 02's PRD does not exist yet, so post-02 names below come from brief Part 2 and are re-verified at start) · Owns: `docs/**` (except `docs/agent_files/`), `onolys/{api,engine,web,infra}/README.md` + `onolys/web/tests/e2e/README.md` + `eval/infra/README.md` (path sweep only), `AGENTS.md`/`README.md` (links only), comment-only doc refs in code/workflows, new `scripts/ci/check_docs.py` + test + one `repo-checks.yml` job.

## TL;DR
`docs/` is healthier than the brief implies: every folder README lists its files, every page has an Audience line, no version-history wording [verified: script over docs/ -> 0 gaps]. The real gaps are (a) no end-to-end entry page, glossary, state machine, deploy or engine-config picture, (b) ~40 stale lines outside `docs/` pages (package READMEs, code comments pointing at moved docs), (c) ~160 links into code that Part 2 will move. Part 4 adds 5 pages + 5 diagrams, rewrites `docs/README.md` as walkthrough + full index, sweeps stale/moved paths, and adds a small CI checker so paths, index and diagrams cannot drift again.

## Problem
- No single page explains "what happens to a session" end to end; `docs/README.md` lists 8 guides, not pages. Only 3 diagrams exist (`architecture.md` x2, `what-eval-measures.md` x1).
- `combo`, `pipeline`, `evaluation`, `run` mean different things in product vs eval; nothing defines them.
- Existing CI (`repo-docs-links`, lychee offline + anchors) checks only Markdown links. It misses backticked paths, commands, code/workflow comments that point at docs, index completeness and diagram truth [verified: repo-checks.yml:74-120].

## Goals / Non-Goals
- Goals: one entry page gives a full picture; every page reachable from `docs/README.md`; docs match post-03 code; drift gets caught in CI.
- Non-goals: docs site, API-reference dump, ADRs, specs, examples, per-feature pages, behaviour changes, rewriting pages that are already correct.

## Requirements

**R1 Stale audit** (evidence: script + grep on current tree)

| Class | Items | Evidence | Owner |
|---|---|---|---|
| Stale today, `docs/` | `futures.md:9` links to deleted `agent_files/chore-audit-20261201-0350/report.md` (removed by `ae68bb52`) | `ls docs/agent_files` | 04, but may fail 01's CI link job: [OPEN-2] |
| Stale today, code to docs | 9 refs in 7 files cite non-existent `docs/reference/infra.md`, `docs/reference/web-email-actions.md`, `docs/implementation/isolated-environments.md`: `infra/staging/routes.yaml:2`, both `services.tf:4`, `api constants.py:18`, `eval identity.tf:3`, `prod-deploy-prod.yml:17,391`, `prod-deploy-staging.yml:9,170` | grep `docs/*.md` refs, test each | 04 (comment-only) |
| Stale today, package READMEs | 30 lines in 5 files use pre-`onolys/` roots (`api/scripts/dev.sh`, `pytest engine`, `cd api`): `onolys/api` 9, `onolys/infra` 11, `onolys/engine` 5, `onolys/web` 1, `web/tests/e2e` 4 | grep count | 04 |
| Becomes stale: 01 | `public-api.md:14` account-key row; `infra.md:11` "version-tag triggers"; `container-images.md` (intro + "Update pins") say eval image installs ffmpeg and pins must align (01 removes it); mission/docs have no add-on text | 01 PRD R1,R2,R4 | 01 owns first two; **container-images.md owned by nobody** |
| Becomes stale: 02 | `AUDIO_BUCKET` (configuration.md:13, isolated-environments.md:12, backend-api.md:79); `infra.md` secret-pinning section + `TF_VAR_secret_versions`; `eval/infra/isolated-environment/` links (isolated-environments.md x4); 30 engine + 9 api `src` links; `docs/contracts/public/` flat paths (contracts README links); `coding-rules.md` rule 1 + examples (`audio/validate.py`, `repo/fake.py`, `evaluations/shared/`); `AGENTS.md:21` engine folders | brief Part 2 | 02 keeps lychee green (minimal link fixes); 04 re-audits prose |
| Becomes stale: 03 | rule 12 text only (03 owns it) | 03 PRD | 03 |

Brief's "~12 known" is not reproducible; the table is the measured list. At start, 04 re-runs the audit on post-03 `main` (all counts re-measured).

**R2 New and changed pages** (final tree)
```
docs/
  README.md            REWRITE: start-here walkthrough + index of every page
  glossary.md          NEW
  troubleshooting.md   NEW
  architecture.md      D1 replaces product diagram; eval diagram stays
  futures.md           drop dead links; add feature-flags note
  onolys/concepts/       how-a-session-is-coded, session-lifecycle (NEW, D3), miti-protocol-and-combos, reflection-judge, user-rating
  onolys/implementation/ engine-internals (NEW, D2), release-flow (NEW, D4), llm-client, logging-and-phi, container-images
  onolys/reference/      public-api (endpoint table refreshed), transcript-format, warnings, configuration, infra, web-email-actions
  onolys/testing/        unchanged (paths only)
  eval/concepts/         what-eval-measures (D5 replaces its 4-node chart), others unchanged
  eval/implementation/   isolated-environments.md -> eval-infrastructure.md (RENAMED)
  contracts/, rules/     paths; docs-rules.md (R3)
```
No page deleted, none merged: each is short and single-purpose (largest non-rule page 1,058 words). Folder READMEs (`onolys/{concepts,implementation}`, `eval/implementation`) updated per rule 7. Endpoint table = existing `public-api.md` table, refreshed (29 operations after 01).

**R3 Rules** (`docs-rules.md`; numbers are cited, so no renumbering): existing rule 9 ("docs change in the same PR") is reworded to name paths, pipeline and diagrams; new rule 10 (Block): every page is listed in `docs/README.md`, and every diagram is followed by a `Source:` line naming the code/config file it mirrors. Brief's "R9" = these two edits.

**R4 Diagrams** (Mermaid `flowchart`, <=~10 nodes, rule 6; each followed by `Source:`)

| # | Diagram | Page | Source of truth | Check |
|---|---|---|---|---|
| D1 | End-to-end: upload, validate, transcribe, confirm speaker+goal, queue, engine prepare/segment/code/score/tips/report, report ready | `architecture.md` | `miti/pipeline.yaml` step `use:` names + API `routes/` | review |
| D2 | Engine config graph: YAML -> loader -> class (`pipeline.yaml`, `protocol.yaml`, `allowed_pipelines.yaml`, routes/models/prices) | `engine-internals.md` | YAML headers (02 R5) + loader docstrings | review |
| D3 | Session states, 10 nodes; "delete reachable from all but `deleting`" in caption | `session-lifecycle.md` | `STATES`/`TRANSITIONS` in API `constants.py` (post-02 `utils/`) | `check_docs.py` |
| D4 | Release: PR CI -> staging auto-deploy (scope, build, api/worker/voice, rules, web, smoke) -> prod dispatch (resolve digest, review, deploy, tag); eval-deploy beside | `release-flow.md` | `.github/workflows/{prod-ci,prod-deploy-staging,prod-deploy-prod,eval-deploy}.yml` job ids | review |
| D5 | Eval: launch, pin inputs, matrix, scheduler, cell worker, engine, saved output, compare | `what-eval-measures.md` | `eval/backend/.../{matrix,scheduler,cell_worker,compare}` | review |

**R5 Glossary** (`glossary.md`, alphabetical, one line each, link to the page that explains it): *Product* session, session state, status document, run, report, report version, change goal, rating card, coded span, clinician/subject role, speaker map, practice interview, relay, worker, task kind, STT provider. *MITI* MITI 4.2.1, behaviour code (10: `gi persuade persuade_permission question sr cr affirm seek_collab emphasize_autonomy confront`), global (4: `cct sst partnership empathy`), summary score, instance, evidence, tip, warning, turn, volley, part, reflection judge, Jev. *Engine* evaluation (`miti`, `miti-parts`, `miti-jev`, `oneshot-single`, `oneshot-split`), protocol, pipeline (YAML) vs allowed pipeline (was `combos`), step, stage, preset, route, model catalog, tier/effort, engine version (`engine-vN`). *Eval* launch, cell, repeat, model combo (model+tier+effort; not an allowed pipeline), dataset, gold, compare, metric. *Ops* session bucket, `prod-YYYY-MM-DD.N` tag, environment (local/staging/prod/eval). [verified: protocol.yaml item ids; constants.py states; combos.yaml]

**R6 `engine-internals.md`**: package map (`config/` vs `implementation/`), how a pipeline file becomes steps (loader, registry, run state), where protocol/prompts/fewshot/routes load from, how to add a step or evaluation, public surface (`public.py`, `support`). Absorbs the engine README's "Layout"; README keeps usage + test commands and links here.

**R7 `troubleshooting.md`**: symptom -> cause -> fix tables for (a) local setup (emulator ports 8080/9099, Java 21, ffmpeg, Firebase CLI pin), (b) session stuck/failed (state + error `code`; codes from `ERROR_CODES`, 37, contracts schema), (c) CI/deploy (link check, contracts diff, staging scope skip, prod digest), (d) eval (allowlist, `duplicate_runs`, `model_kind_mismatch`). Only user-actionable codes; full list stays in contracts.

**R8 `docs/README.md`**: (1) what Onolys does, 3 sentences, (2) how a session flows, 6 numbered lines + link to D1, (3) where each part lives (web/api/engine/infra/eval -> folder -> doc), (4) "I want to..." routing (use, contribute, operate, evaluate), (5) index of every page, one line each, grouped by folder.

**R9 `scripts/ci/check_docs.py`** (stdlib, offline; test beside it in the post-02 `tests/` folder; new job `repo-docs-checks` added to `repo-required` needs):
1. Backticked/linked paths that start with `onolys/ eval/ scripts/ .github/ docs/` exist (docs, root `*.md`, package READMEs); also `docs/**.md` refs inside code, YAML, TF, workflow comments.
2. Every `docs/**/*.md` (not `agent_files`) is linked from `docs/README.md`.
3. D3 edges equal `TRANSITIONS` (delete edges aside).
4. Every `METHOD /path` in `public-api.md` exists in `openapi.json`, and every operation is listed.

## Architecture
Order inside the PR: re-audit (R1) -> path sweep -> new pages -> diagrams -> README/index -> checker + rule 10 -> final grep. Pages cite code at write time (rule 2); each batch of pages = one commit.

```mermaid
flowchart LR
    Code["Code and config"] -->|"Source: line"| Page["Docs page + diagram"]
    Page --> Index["docs/README.md index"]
    Page --> Lychee["lychee: md links, anchors"]
    Page --> Check["check_docs.py: paths, index, D3, endpoints"]
    Lychee --> Gate["repo-required"]
    Check --> Gate
```
Source: `.github/workflows/repo-checks.yml`

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Drift control | Small stdlib `check_docs.py`, 4 checks | Rely on grep in AC only; extend lychee | Lychee skips code spans and comments; 9 broken refs found today |
| 2 | Index | `docs/README.md` lists every page; folder READMEs stay | Index only in folder READMEs | Brief + owner: one entry page; CI enforces both |
| 3 | Rule numbers | Reword rule 9, add rule 10 | Renumber; a new rule 9 | Rules are cited by number; 9 already exists |
| 4 | Glossary location | `docs/glossary.md` top level | Per-area glossaries | Terms cross product/eval; rule 1 allows shared top-level pages |
| 5 | Troubleshooting | One top-level page | One per area | Readers search by symptom, not area |
| 6 | Endpoint table | Refresh `public-api.md` table + check vs `openapi.json` | New reference page; generated dump | Owner: no API-reference doc |
| 7 | State diagram | `flowchart`, 10 nodes, delete in caption | `stateDiagram` | Rule 6 allows flowcharts only |
| 8 | Page rename | `isolated-environments.md` -> `eval-infrastructure.md` | Keep | Folder is no longer `isolated-environment`; 4 inbound links + 1 code comment |
| 9 | Merge/delete | None | Merge `latency`/`container-images` | All short, single topic; fewer link changes |
| 10 | D1 home | Replaces `architecture.md` product chart | New page; keep both | One end-to-end picture, no duplicate |
| 11 | Package READMEs | Path sweep only, in 04 | Leave to 02 | 30 lines are stale today, independent of moves |
| 12 | Version history | Each page describes now (rule 3) | Changelog notes | Existing rule |

## Manual steps
- Owner read-through of `docs/README.md` + glossary: "full understanding from one page?" (the goal is subjective).

## Risks / Open Questions
- [OPEN-1] 02 PRD absent: assumed names (`onolys_engine/config|implementation`, API `routes|utils|external`, `contracts/public/<group>/`, `eval/infra/`, `SESSION_BUCKET`). Default: re-audit and adapt at start; PRD tables list classes, not final paths.
- [OPEN-2] `futures.md` dead link may already fail `repo-docs-links` on 01's PR (branch deleted `agent_files`; unsure if lychee `--exclude-path` also skips link targets). Default: 01 fixes it (remove 2 links), 04 adds the feature-flags note.
- [OPEN-3] `container-images.md` goes stale from 01 (eval ffmpeg) and is in nobody's Owns list. Default: 04, unless 01 adds it.
- [OPEN-4] New CI job (R9) is not in the brief. Default: add; fallback = AC greps only.
- [OPEN-5] Comment-only edits in workflows/`*.tf` (9 refs) trip path filters and CI/staging scope. Default: accept, one commit.
- [OPEN-6] Does 02 rewrite package READMEs it moves? Default: 04 sweeps whatever remains.
- [DEFERRED] Feature flags are a note in `futures.md`, not built; docs site, ADRs.
- Risk: pages written from memory. Mitigation: rule 2 + `Source:` lines + R9.

## Acceptance Criteria
- `check_docs.py` and lychee pass in CI; test covers a missing path, an unlisted page, a changed D3 edge, an unknown endpoint.
- `grep -rIE 'docs/(reference|implementation)/|AUDIO_BUCKET|secret_versions|api[-_ ]key|X-API-Key|isolated-environment|combos\.yaml' docs onolys eval scripts .github` (excl. `agent_files`, `resend_api_key`) -> 0.
- Every non-`agent_files` page appears in `docs/README.md`; 5 diagrams exist, each <=~10 nodes with a `Source:` line.
- Package READMEs: no command with a pre-`onolys/` root.
- Glossary covers every term in R5 and each links to a page that exists; troubleshooting covers local, failed-session, CI/deploy, eval.
- Rule 9 reworded, rule 10 added; folder READMEs list the new/renamed pages.
- Owner read-through done.
