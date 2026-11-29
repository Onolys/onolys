---
status: draft
summary: Post-revamp follow-ups — web report tweaks, eval UI cleanup, per-combo run storage with run history and per-run actions, engine changelog, Global view, then a parts splitter with frontier-LLM and Jev coders; built after refactor/revamp fully merges and deploys.
date: 2026-11-28
---
# Post-revamp follow-ups (brainstorm brief)

## TL;DR
After `refactor/revamp` (PRDs 00-10) is fully merged, checked and deployed, ship four PRs: (1) web report/session tweaks in `Onolys/onolys`; (2) eval UI cleanup in `Onolys/onolys-eval` on top of PRD 10's metrics/chart registries, with ONE nested report YAML per evaluation type; (3) per-combo run storage so any past run can be compared with any other without re-running, plus a run-history picker and re-run guard; (4) engine changelog + version compare, a new Global view, a per-line comparison table, and inline line reasons. No engine or metric maths change. PRD 10 is NOT amended; this builds on top of it. Then PR group 5 adds a punctuation "parts" splitter with two coders (frontier LLM on numbered parts, and TypeSafe's Jev classifier) as eval-only evaluation types, and a final cleanup PR per repo.

## Problem
- Eval only compares combos launched together: to compare a past oneshot run with a new miti run you must re-run both. Wasted cost and time.
- The eval site (as seen on `main` today) shows noise (Counts per code, Head to head, ±1 rankings, dot plots), hides useful things (session globals collapsed, line reasons only in a click popup, no tips), and the model picker is unclear.
- Report page carries notes/citations the owner does not want and the delete action is not visually dangerous.
- Users: the owner (eval site), clinicians (report page).

## Decision log
| Decision | Alternative rejected | Why |
|---|---|---|
| Start only after the whole revamp merges and deploys (owner) | Branch now off main or refactor/revamp | Revamp moves files (PRD 07) and rebuilds eval (PRD 10); avoid double work |
| One branch per repo, created then off the new main (owner) | One branch now | Two repos involved |
| Do not amend PRD 10; build on top (owner) | Amend PRD 10 before coding | Owner choice |
| Drop the 0-2 s pre-request jitter (owner, rule 17) | Custom jitter wrapper | LiteLLM already retries 429s with retry-after or exponential backoff 0.5->8 s plus up to 0.75 s jitter (verified `litellm/utils.py` `calculate_retry_after`); it has no pre-request jitter, and we do not build our own |
| Report: "Method & limits" becomes "Notes" at bottom, all bullets, containing Method sentences + all warnings (owner) | Keep separate | Owner request |
| Remove `reflection_before_client_speech` warning text, the Moyers citation and the "Not official MITI coding" line (owner) | Keep | Owner request |
| One report YAML per evaluation type, nested tabs -> blocks, optional `collapsed` (default false), title = collapse header, blocks stacked vertically (owner) | PRD 10's one YAML per tab; side-by-side layout config | Simpler, one place per evaluation |
| All "Show data" tables use the per-line agreement table style (owner) | Per-chart styles | Owner liked that one |
| Overview ranks on exact match; ±1 removed (owner) | Keep within-1 | Owner request |
| Run = one combo x dataset run, stored on its own regardless of launch (owner) | Runs grouped by launch | Reuse past runs; combos are independent data |
| Comparable = exactly the same requested item ids (owner) | Overlap / intersection | Simple and safe for now |
| Failed items do not break comparability; they show n/a and a failures column (owner) | Exclude such runs | User decides with the info shown |
| Settings/repeats/failures shown as columns only, never block comparison (owner) | Require match | Owner wants info, not gates |
| Re-run guard fires only on exact duplicate (dataset, item ids, engine version, model, evaluation type, settings incl. repeats) (Claude's call) | Fire on looser match | Avoid nagging |
| Re-run guard = popup listing each matching existing run with link opening in new tab; buttons "Run all anyway" / "Cancel" (owner) | Also "Run only new ones"; auto-skip | Owner cut "run only new" |
| No dataset fingerprint; changing labels/transcript = new item id, as a rule (owner) | Hash of transcript+labels | Owner will manage ids |
| Version on each run = engine version (e.g. `engine-vN`) + git sha; staging tag optional extra (owner) | Staging deploy tag | Engine version changes only when the engine changes |
| Changelog tags `[Engine]` and `[Protocol]`; comparing v1 vs v5 shows all entries v2..v5 (owner) | Show endpoints only | Changes accumulate across versions |
| Version-bump discipline enforced by a written rule, no CI check (owner) | CI check | Owner choice |
| New rules file `docs/rules/core-rules.md` in onolys, copied by hand to onolys-eval (owner; name is Claude's call to match existing files) | Put in coding-rules.md | Groups core/engine/protocol/dataset rules |
| Old runs deleted at the switch to per-combo storage; no migration code (owner) | Convert | Same as revamp |
| Partial/cancelled runs listed and selectable with a Status column (owner) | Hide | Info over gates |
| "All" in session pickers = every session in the selected runs (they share item ids), not the whole dataset (owner) | Whole dataset | Owner clarified |
| Jev is eval-only, pure (no cascade), no spike (owner) | Product use; cascade to frontier model; spike first | Owner choice; decide product after numbers |
| Jev codes: one `choice` per part, 11 labels (owner) | 10 yes/no calls per part | 10x fewer calls; MITI codes each utterance once |
| Jev globals: whole transcript, 4 questions, 1-5 choice with level definitions (owner) | Keep frontier-model globals | Owner choice |
| Compare per human-coded utterance by merging part tags (owner) | Per-part comparison | Tags are per utterance |
| Combos table is the single source read by the load check (owner + Claude) | Types-only check; separate table plus code copy | Humans read it, code enforces the same file, no drift |
| Failed part fails the whole session (owner) | Skip part as n/a | Visible failure over silently wrong counts |
| Re-run uses current engine version (owner) | Original version | Only the deployed engine can run |
| Runs page: multi-select up to 4 comparable runs, human always the reference (owner) | Human as selectable option | Owner request |
| Keep the word "session" (owner) | Rename to transcript | Owner choice |
| Grey out only hard mismatches (different requested session-id set) (owner) | Grey out partial/failed or differing settings | Soft differences are info, user decides |

## Design
### PR 1 - Web report/session tweaks (`Onolys/onolys`, `web/src/features/...`, paths as of today; re-locate after PRD 07)
- Remove hint "You can close this tab — we'll keep working" (`session/timeline.ts` `HINT_BACKGROUND`) and its usages/tests.
- Delete session button (`session/DeleteSession.tsx`) red: use a destructive Button variant from `@onolys/common` if it exists, else add one there (design rule: UI pieces come from `@onolys/common`).
- `report/ReportView.tsx`: `Method` section renamed "Notes", placed at bottom; bullets = Method sentences (reads against MITI 4.2.1; coded span; tone/pauses unavailable, labels/timestamps/splitting caveat) + all warning texts (`warningNotes`), including `short_session`. Delete `reflection_before_client_speech` text, the citation line and the `not_official_miti_coding` line. Warnings no longer render elsewhere.

### PR 2 - Eval UI cleanup (`Onolys/onolys-eval`, on PRD 10 registries)
- Report YAML: one file per evaluation (`reports/miti.yaml`, etc.):
```yaml
evaluation: miti
tabs:
  - tab: Overview
    blocks:
      - {title: Leaderboard, metrics: [...], chart: table.ranked}
      - {title: Heatmap, metrics: [...], chart: heatmap.grid, collapsed: true}
```
- Remove: Counts per code, Head to head, globals within-1 (±1) and ranking on it; Overview ranks on exact match.
- Global ratings: plain numbers, human vs model side by side (table), no dot plots.
- Every chart's auto "Show data" table uses the per-line agreement table style.
- Model/combo picker: toggle boxes, green when selected, multi-select, same pattern as the line view; selected combos shown at the top of every tab incl. More Analysis (today More Analysis uses Deep Dive's selection without showing it).
- MITI code legend (GI, SR, CR, Q, etc. with meanings) available in line view and tabs.
- Line view session filter gets "All" (all sessions of the selected runs), e.g. to list every gi-vs-none mismatch.

### PR 3 - Per-combo run storage, run history, re-run guard
- Stored unit: one run = one combo (model + provider, evaluation type, settings incl. repeats/batch/temperature/reasoning effort) x dataset x requested item ids. Stored fields also: engine version + git sha, eval code version, actual serving model if a fallback happened, coded span, status (done/partial/cancelled), failures, date. Launching several combos creates several independent runs. Builds on PRD 10's `eval_cells` (cells grouped per combo run).
- Terms: dataset; session (one recorded conversation in a dataset, own id; name kept, no rename); combo (evaluation type + model + settings); run (one combo x chosen sessions of one dataset x engine version; one row on the runs page); launch (one click, may create several runs); repeat (same session coded several times in a run); cell (internal: one run x one session; no UI name needed, "result" if ever needed).
- Runs page (default view): all runs; columns dataset, sessions used, evaluation type, model, settings, repeats, engine version, status (done/partial/cancelled), failures, date. Multi-select up to 4 runs: after the first pick, runs with a different session-id set grey out and become unselectable; pick more; press Compare. Grey-out is only for the hard mismatch (a different requested session-id set); soft differences (failed sessions, partial/cancelled status, settings, repeats, engine version) never grey out and are shown as columns only (owner). Human is always the reference in compare, so "human" is removed as a selectable comparison option.
- Per-run actions: Open (in compare); Re-run (new run row, same dataset, sessions, model, settings, at the CURRENT deployed engine version; no duplicate pop-up since it is deliberate; old row kept); Cancel (while running); Delete. No "re-run failed sessions only" for now (owner); to fix failures, Re-run the whole run.
- Re-run guard at launch (exact duplicate only): popup lists matching existing runs, each linking to it in a new tab; "Run all anyway" / "Cancel".
- Old runs deleted; no migration.

### PR 4 - Changelog/version compare, Global view, per-line table, inline reasons
- `CHANGELOG.md` in onolys: per engine version, lines tagged `[Engine]` or `[Protocol]`. Eval parses it (from the pinned tag) and, when selected runs differ in version, shows a side panel with a version dropdown listing every entry between the two versions inclusive of the later one.
- Global view (new, beside line view): pick one session or All, one/several/all models, one or all four globals; shows human vs model scores, each model's reasons and the model's tips.
- Per-line comparison table: rows = sessions + "All" row; columns Human | Model A | Model B...; cell = line-code agreement % with human and line count; click row opens that session in line view. MITI-only, configured in code (little or no YAML config); generalise when another evaluation type (e.g. ADHD) arrives.
- Line view: each line's model reason shown inline (today only in click popup `line/LinePopup.tsx`).

### PR group 5 - Parts splitter, `miti-parts`, `miti-jev` (eval-only)
Order: 5a per-slot metric (per-code per-volley agreement with human; also per-human-utterance agreement) -> 5b `parts` splitter + combos table + load check -> 5c `miti-parts` -> 5d `miti-jev`. After PRs 1-4.
- Segment step kinds: `volley` (today) and `parts` (split each clinician turn after `. ? !` and at `; — :`). Same splitter is the former "numbered units" follow-up.
- Coder steps: `code.llm` (frontier model) and `code.jev` (TypeSafe Jev via LiteLLM's decisions route; upgrade LiteLLM to latest, which is an engine change -> version bump + changelog). Jev version: newest at build time, pinned in `models.yaml`.
- Combos table, the ONE source, read by the pipeline load check (load fails on a disallowed combination; the prompt add-on is taken from the table, never named in pipeline YAML), e.g. `engine/.../pipelines/combos.yaml`:

| segment | coder | prompt add-on | models |
|---|---|---|---|
| volley | code.llm | segment-volley.md | any chat model |
| parts | code.llm | segment-parts.md | any chat model |
| parts | code.jev | none (question template + `protocol.yaml` definitions) | jev-* only |

- Evaluation types: `miti` (volley + llm), `miti-parts` (parts + llm), `miti-jev` (parts + jev codes + jev globals).
- `miti-parts`: numbered parts, batched by a pipeline setting `batch` (default `{volleys: 25}`, also allows `{parts: 1}`); model returns `{part id, code}`; ids validated. Globals and tips as in `miti`.
- `miti-jev` codes: one Jev `choice` call per part, 11 labels (10 MITI codes + none) described from `protocol.yaml`; context = 4 turns before and 2 turns after (pipeline setting); ~25 calls in parallel through LiteLLM; highest-probability label wins; probabilities stored, not shown. No reasons, no tips. Line view shows only the chosen code.
- `miti-jev` globals: one Jev request with the whole transcript and 4 questions (one per global), each a 1-5 choice with the manual's level definitions; highest-probability level wins; probabilities stored. Sessions are always <= 20 minutes, so no long-context handling.
- Reply reading is owned by each coder step; everything after is shared: one code per part -> merge per volley with MITI rules (once per code, CR beats SR, one persuasion slot) -> for comparison, merge part tags per human-coded utterance (by text overlap) and compare per utterance, plus the per-volley metric.
- Failure: a part that still fails after LiteLLM retries fails the whole session (cell); fixed by Re-running the whole run.
- No cascade, no spike, no frontier-model per-volley/per-global A/B (dropped for now; revisit after results). "Coded-question break" dropped (no one remembers its meaning). Non-English stays out.
- Research (2026-11-28, vendor/secondary sources, nothing run): Jev strong on easy labels (95-99% on simple sentiment), weak on fine-grained/rubric labels (~58%); ~90% vs ~97% frontier on one practitioner test; ~$0.04 per 1M input tokens, output free, ~0.36 s/request; alpha, 1.14 exists. MI coding is hard even for GPT-4.1 (AutoMISC macro-F1 0.42, 0.35 on harder set); SR vs CR hardest; 2-3 volleys of context helps then plateaus. No published Jev MI results.

### PR 6 - Cleanup, one per repo (last)
From refactor follow-ups section 4 and 3: `architecture.md` + ADR fold-in; fix stale `engines/...` paths; rewrite `docs/testing/local-setup.md` and stale eval docs; rename `EVAL_*` vars; merge `voice/` to 2 files; deploy-prod `resolve` off `deployer_staging`; WIF/IAM convergence; `git_sha`/`llm_*` Terraform ownership; trim staging/prod branches from eval Terraform. Skip the optional lint greps. New-dataset converters only when the owner names a dataset.

### Rules (`docs/rules/core-rules.md`, onolys; hand-copied to onolys-eval)
1. Any change to engine code or protocol (MITI rules, prompts) bumps the engine version and adds a `CHANGELOG.md` line tagged `[Engine]` or `[Protocol]`.
2. Any change to a dataset item's human labels or transcript gives that item a new id.
Lands with PR 3 or 4 (whichever first needs it).

## Goals, non-goals, anti-goals
- Goals: compare any past run with any other comparable run without re-running; less noise on eval tabs; a new tab/section = YAML edit; clinicians see one clean Notes section.
- Non-goals: engine or metric maths changes; per-slot metrics, Jev, per-volley experiments; non-English; dataset fingerprinting; CI enforcement of version bumps; migration of old runs; side-by-side layout config; Jev in the product; cascades; frontier-model per-volley/per-global A/B; coded-question break; optional lint greps.
- Anti-goals: run history becoming a query builder; custom retry/jitter code beside LiteLLM; comparing runs with different item ids silently.

## Builder check — settled
Owner answers already given and Claude's calls (marked) for questions a builder raised.

| Question | Answer |
|---|---|
| When to start, and on what? | After all of PRDs 00-10 incl. PRD 10 P4 and tag `engine-v1` are merged, checked and deployed (owner). Re-read the merged code before designing PR 2/3; it may differ from the PRDs (Claude's call) |
| Branches / order | One branch per repo off the then-current main; PRs 1-4 in order; PR 1 also waits for the revamp (owner) |
| "Same requested item ids" | The unordered set of requested item ids; a subset is not comparable (Claude's call) |
| Where engine version lives | The engine package version, bumped together with its `CHANGELOG.md` entry; git sha comes from the deployed image build, never a dirty tree (Claude's call) |
| Changelog format and access | `## engine-vN — YYYY-MM-DD` heading, then `- [Engine] ...` / `- [Protocol] ...` lines; shipped inside the engine package so eval reads it from its installed pin, which holds all earlier entries (Claude's call) |
| Duplicate-guard keys | dataset, item-id set, engine version, model + provider, evaluation type, all combo settings after defaults are filled; compares against done runs only, not partial/cancelled (Claude's call) |
| Actual serving model | Record it only if the LLM response already reports it (LiteLLM returns the model name); no engine change for this (Claude's call) |
| Old-run deletion | Done by the agent as a cloud action at PR 3 deploy; no migration (owner + revamp rule that agents do cloud actions) |
| Global view data | From each run's stored report (global scores, global rationale, tips); four MITI globals; MITI-only for now (Claude's call) |
| Per-line agreement % | Exact code match with human per clinician line, over lines the human coded; reuse PRD 10's line metrics, no new maths (Claude's call) |
| Report YAML migration | PRD 10's per-tab files are rewritten by hand into one nested file per evaluation; Overview, Deep Dive and More Analysis become `tab:` entries (Claude's call) |
| MITI code meanings | From the engine's `protocol.yaml`; no hand-written copy in eval (Claude's call, rule 17 spirit) |
| Red button | Use `@onolys/common` destructive Button variant if present after the revamp, else add one there (Claude's call) |
| Acceptance | Tests for changed code only; PR 2-4: PRD 10's snapshot tests still match (no number changes); click-through on deployed eval (Claude's call) |
| Partial/cancelled runs in compare | Matched on requested session ids; sessions with no result show n/a (Claude's call) |
| Cancel | Keeps finished cells, stops queued ones, lets in-flight calls finish (Claude's call) |
| Duplicate pop-up and running runs | Also lists matching runs still running (Claude's call) |
| Human reference | Taken from the dataset's gold, not stored as a run; 1 run vs human works (Claude's call) |
| Delete | Permanent; not allowed while running, cancel first (Claude's call) |
| Splitter edge cases | No split inside numbers ("3.5"), common abbreviations ("Dr."), or "..."; empty parts dropped; part id = turn number + part number, stable across re-runs and repeats (Claude's call) |
| Prompt add-on files | `segment-volley.md` and `segment-parts.md` written in 5b (Claude's call) |
| Telling Jev from chat models | `models.yaml` gets `kind: chat | classifier`; combos table restricts by kind (Claude's call) |
| Jev input | Code definitions from `protocol.yaml` only, no examples; 4 turns before / 2 after count both speakers (Claude's call) |
| Cleanup infra changes | Agent runs Terraform plan first, then applies, per the revamp rule (Claude's call) |
| Re-run failed sessions only | Not offered for now (owner) |

## Open risks
- Version not bumped on a prompt/protocol change -> different engines compared as same. Mitigation: core-rules rule 1; cheapest test: review a few post-revamp engine PRs for changelog lines.
- PRD 10's final shape (cells, report loader) may differ from its PRD; re-read the merged code before PR 2/3 design.
- Changelog parsing depends on a stable format; define the format with the first entry.
