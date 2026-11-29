---
status: approved
summary: Post-revamp follow-ups — web report tweaks, eval UI cleanup, per-combo run storage with run history and per-run actions, engine changelog, Global view, then a parts splitter with frontier-LLM and Jev coders; built on merged post-revamp main (onolys ab7ef40f, onolys-eval 8ab5703); facts refreshed 2026-11-29.
date: 2026-11-29
---
# Post-revamp follow-ups (brainstorm brief)

## TL;DR
The revamp (PRDs 00-10) is merged: onolys main ab7ef40f (PRs #86-#90); eval now lives in its own repo `Onolys/onolys-eval` (main 8ab5703; dirs `backend/ core/ config/ datasets/ web/ infra/`). Ship four PRs: (1) web report/session tweaks in `Onolys/onolys`; (2) eval UI cleanup in `Onolys/onolys-eval` on top of PRD 10's metrics/chart registries, with ONE nested report YAML per evaluation type; (3) per-combo run storage so any past run can be compared with any other without re-running, plus a run-history picker and re-run guard; (4) engine changelog + version compare, a new Global view, a per-line comparison table, and inline line reasons. No metric maths change; PR 1 makes a small engine change (version bump + changelog). PRD 10 is NOT amended; this builds on top of it. Then PR group 5 adds a punctuation "parts" splitter with two coders (frontier LLM on numbered parts, and TypeSafe's Jev classifier) as eval-only evaluation types, and a final cleanup PR per repo.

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
| Remove `reflection_before_client_speech` warning text, the Moyers citation and the "Not official MITI coding" line (owner; mission.md updated by PR 1, see below) | Keep | Owner request |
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
| Combos table is ONLY a mandatory check: it lists allowed (segment, coder, add-on, model kind) combinations; load fails if a pipeline's combination is not listed. Each pipeline.yaml names its segment step, coder step and add-on (owner, 2026-11-29; reverses "add-on taken from the table") | Table supplies the add-on, never named in pipeline YAML | Matches coding rules 3-4 (pipeline YAML lists steps); no rule amendment needed |
| Failed part fails the whole session (owner) | Skip part as n/a | Visible failure over silently wrong counts |
| Re-run uses current engine version (owner) | Original version | Only the deployed engine can run |
| Runs page: multi-select up to 4 comparable runs, human always the reference (owner) | Human as selectable option | Owner request |
| Keep the word "session" (owner) | Rename to transcript | Owner choice |
| Grey out only hard mismatches (different requested session-id set) (owner) | Grey out partial/failed or differing settings | Soft differences are info, user decides |
| PR 1 is NOT web-only: engine stops emitting `reflection_before_client_speech`, drops `method.citation` and `not_official_miti_coding`; web removes them too; engine version bump + CHANGELOG line (owner, 2026-11-29: "don't worry about version bumps, do it") | Web-only filter, engine/schema untouched | Clean source of truth, no dead fields |
| `CHANGELOG.md` + `core-rules.md` land in PR 1 (owner, follows from above) | Land with PR 3/4 | PR 1 is now the first engine change |
| PR 2 "Show data" tables use the Deep dive "Line-level agreement" table style (`line_detail` in `table.ranked` per_code) (owner, 2026-11-29) | Other table style | Owner chose default |
| Design now, code later; step 0 before coding PR 1 = fix main `web-e2e`, finish PRD 09 Tasks 10-12, deploy prod to main (owner, 2026-11-29) | Wait for deploy-green before designing | Owner chose default |
| onolys-eval owns eval docs (`eval-site.md`, `eval-datasets.md`, `isolated-environments.md`, `backend-api.md`, eval text in `infra.md`); delete onolys copies, fix links (owner, 2026-11-29) | Keep both copies | One owner per doc |
| Report no longer carries the "Not official MITI coding" line or the Moyers citation, and the `reflection_before_client_speech` warning is dropped; the not-official notice and citation live on the landing page/terms. SP01 edits `docs/mission.md` (Non-goals/Limits no longer require them in the report; principle 3 "preserve uncertainty" gets a one-line exception for that warning) (owner, 2026-11-29) | Keep them in the report | Owner: notice and citation live elsewhere |
| Voice package: 3 modules `provider.py`, `service.py`, `relay.py`, each <= 500 raw lines (owner, 2026-11-29) | 2 modules | Fits 500-line guideline without deleting live code |
| Keep the Jev `classifier` block in the product report schema (null in product); coding rule 5 gets a one-line allowed exception for eval-only optional report fields (owner, 2026-11-29) | Separate eval-only schema | One report contract |
| Prod auth emails: custom SMTP sender via Resend (already wired for staging) (owner, 2026-11-29). Owner-only: verify sender domain, provide SMTP credentials | Another SMTP provider | Reuse what exists |

## Design
### PR 1 - Web report/session tweaks + engine warning/field removal (`Onolys/onolys`, `web/src/features/...`, paths verified on main ab7ef40f)
- Remove hint "You can close this tab — we'll keep working": `HINT_BACKGROUND` at `web/src/features/session/timeline.ts:63` (used in `hintFor()`). Tests asserting it: `web/tests/features/session/SessionPage.test.tsx`, `web/tests/features/interview/Interview.test.tsx`, `web/tests/e2e/visual.spec.cjs`.
- Delete session button `web/src/features/session/DeleteSession.tsx` uses `<Button variant="secondary">`. `@onolys/common` (pinned v0.4.2, repo `Onolys/onolys-common`) ALREADY has `variant="destructive"` -> just switch to it; no change to common. (`DeleteDialog.tsx` already uses `confirmVariant="destructive"`.)
- Notes: component `Method` in `web/src/features/report/ReportSections.tsx` (~315-335, titled "Method & limits"), already rendered last in `ReportView.tsx`; its sentences are hardcoded. Rename to "Notes"; bullets = Method sentences (reads against MITI 4.2.1; coded span; tone/pauses unavailable, labels/timestamps/splitting caveat) + all warning texts, including `short_session`.
- Warnings: `warningNotes` (`web/src/features/report/reportText.ts:43`, `WARNING_TEXT` map) render today inside `Feedback` (`ReportSections.tsx` ~158/207); moving them to Notes means changing Feedback's early-return and removing its notices loop. Warnings no longer render elsewhere.
- Citation/flag removal: citation comes from engine `engine/src/onolys_engine/evaluations/miti/report.yaml:16` via `steps/report.py:164`; `not_official_miti_coding` is set in `steps/report.py`, required by `report.schema.json` / `web/src/api/report.d.ts`. Sample report `web/src/features/report/sample.ts:290-295` also holds citation, flag and warnings -> edit too.
- Engine change too (owner, 2026-11-29; NOT web-only): engine stops emitting the `reflection_before_client_speech` warning (`engine/src/onolys_engine/constants.py` ~204, `miti-result.schema.json` enum, `docs/reference/warnings.md`) and drops `method.citation` (`engine/src/onolys_engine/evaluations/miti/report.yaml:16`) and `not_official_miti_coding` (`steps/report.py`, `report.schema.json`, `web/src/api/report.d.ts`). Web removes them too (incl. `sample.ts`).
- Engine change -> engine version bump + `CHANGELOG.md` line per core-rules rule 1 (owner: "don't worry about version bumps, do it"). So `CHANGELOG.md` and `docs/rules/core-rules.md` must exist by PR 1 (their landing moves to PR 1).

### PR 2 - Eval UI cleanup (`Onolys/onolys-eval`, on the merged registries)
- Today: report YAMLs are `backend/src/onolys_eval_backend/reports/{overview,deep-dive,analysis}.yaml`, ONE PER TAB; loader `backend/src/onolys_eval_backend/reports.py` (requires `report:` == file stem); shape `report, title, sections: [{id, title, caption, metrics: [{use, with}|id], chart: {use, with}, collapsed}]`. `collapsed` (default false) and vertical stacking already exist; section `title` is already the collapse header. No per-evaluation selection. Routes in `reports_routes.py`; web tab discovery in `web/src/compare/CompareApp.tsx`.
- Change: one file per evaluation (`reports/miti.yaml`, etc.); needs changes in `reports.py`, `reports_routes.py`, `CompareApp.tsx`:
```yaml
evaluation: miti
tabs:
  - tab: Overview
    sections:
      - {id: leaderboard, title: Leaderboard, metrics: [...], chart: {use: table.ranked}}
      - {id: heatmap, title: Heatmap, metrics: [...], chart: {use: heatmap.grid}, collapsed: true}
```
- Registries: charts in `web/src/compare/report/registerCharts.ts` (`table.ranked, heatmap.grid, bars.grouped, dots.per_item, scatter.xy, stat.tiles, text.clauses`); "Show data" = `web/src/ui/ChartFrame.tsx` + `web/src/ui/DataTable.tsx`. Metrics in `core/src/onolys_eval/metrics/` (`report_metrics.py` incl. `globals_within_1`, `lines.py` `line_detail`, `reliability.py` `head_to_head`).
- Remove (map): "Counts per code" = Deep dive "Counts" section (`bars.grouped` mode counts); Head to head = `analysis.yaml` section `head-to-head`; ±1 = metric `globals_within_1` in the Overview leaderboard + `extra.within_1` in `DotsPerItem.tsx`, `BarsGrouped.tsx`, `TableRanked.tsx`/helpers; fixtures with within_1: `web/src/compare/fixtures/*.json`. Overview already sorts on `count_error` -> set ranking to exact match (owner decision).
- Global ratings: plain numbers, human vs model side by side (table), no dot plots. Dot plots today = Deep dive "Global ratings" `dots.per_item` and "How far off" `bars.grouped` buckets.
- Every chart's auto "Show data" table uses the per-line agreement table style. Decided (owner, 2026-11-29): the Deep dive "Line-level agreement" table — `line_detail` metric in `table.ranked` per_code.
- Model/combo picker: toggle chips, green when selected, multi-select. Deep dive `web/src/compare/charts/ComboSelector.tsx` already uses toggle chips; the LINE VIEW (`web/src/compare/line/LineFilters.tsx`) uses selects + checkboxes. So use the Deep-dive chip pattern everywhere incl. line view. Selected combos shown at the top of every tab incl. More Analysis (today More Analysis uses Deep Dive's selection without showing it).
- MITI code legend (GI, SR, CR, Q, etc. with meanings) available in line view and tabs. `LINE_CODES` is hardcoded in `LineFilters.tsx`; no legend component exists. Line popup: `web/src/compare/line/LinePopup.tsx`.
- Line view session filter gets "All" (all sessions of the selected runs), e.g. to list every gi-vs-none mismatch. Today the session select has no "All".

### PR 3 - Per-combo run storage, run history, re-run guard
- Stored unit: one run = one combo (model + provider, evaluation type, settings incl. repeats/batch/temperature/reasoning effort) x dataset x requested item ids. Stored fields also: engine version + git sha, eval code version, actual serving model if a fallback happened, coded span, status (done/partial/cancelled), failures, date. Launching several combos creates several independent runs. Today: Firestore `eval_cells` (`backend/.../eval_cells.py`) = one session x evaluation x combo_key x repeat x attempt, each tied to a launch via `eval_run_id`; launch doc `eval_runs/{id}` (`eval_group.py` `build_group_doc`) embeds sessions, `saved_config.resolved_combos`, status, cancel flags; `eval_sessions.sid` is already content-hashed (so rule 2 "new id on label/transcript change" is automatic). Existing launch-level routes: POST /v1/runs, /cancel, GET /v1/runs (history), POST /v1/runs/{id}/rerun (`read_runs.py`), POST /v1/runs/{id}/delete (`eval_delete.py`); compare/report keyed by one `eval_run_id` (`compare/source.py` `ServiceEvalRunSource`). Missing: per-combo runs, cross-launch compare, multi-select picker, comparability check, re-run guard, per-combo cancel/delete. Work = split the launch doc into per-combo run docs and make compare load several runs. Web: `web/src/Runs.tsx`, `NewRun.tsx`, `web/src/run/*`, `compare/CompareLink.tsx`. Note: current `engine_versions` field (`runs/create.py:136`) is the MITI protocol version 4.2.1, NOT an engine version; `engine_git_sha` exists.
- Terms: dataset; session (one recorded conversation in a dataset, own id; name kept, no rename); combo (evaluation type + model + settings); run (one combo x chosen sessions of one dataset x engine version; one row on the runs page); launch (one click, may create several runs); repeat (same session coded several times in a run); cell (internal: one run x one session; no UI name needed, "result" if ever needed).
- Runs page (default view): all runs; columns dataset, sessions used, evaluation type, model, settings, repeats, engine version, status (done/partial/cancelled), failures, date. Multi-select up to 4 runs: after the first pick, runs with a different session-id set grey out and become unselectable; pick more; press Compare. Grey-out is only for the hard mismatch (a different requested session-id set); soft differences (failed sessions, partial/cancelled status, settings, repeats, engine version) never grey out and are shown as columns only (owner). Human is always the reference in compare, so "human" is removed as a selectable comparison option.
- Per-run actions: Open (in compare); Re-run (new run row, same dataset, sessions, model, settings, at the CURRENT deployed engine version; no duplicate pop-up since it is deliberate; old row kept); Cancel (while running); Delete. No "re-run failed sessions only" for now (owner); to fix failures, Re-run the whole run.
- Re-run guard at launch (exact duplicate only): popup lists matching existing runs, each linking to it in a new tab; "Run all anyway" / "Cancel".
- Old runs deleted; no migration.

### PR 4 - Changelog/version compare, Global view, per-line table, inline reasons
- Today: no `CHANGELOG.md` exists anywhere. Engine package `onolys-engine` is `0.1.0` in `engine/pyproject.toml`, never bumped; tags `engine-v0` (7b8fbc03) and `engine-v1` (21882c24 = #86) exist. Eval pins `onolys-engine`/`onolys-api` as git-subdirectory deps by commit SHA (6d81bbb1, the #88 merge) in `onolys-eval/pyproject.toml` + `uv.lock`, NOT by tag, so the changelog must ship inside the engine package.
- `CHANGELOG.md` in onolys (shipped inside the engine package): per engine version, lines tagged `[Engine]` or `[Protocol]`. Eval parses it (read via the installed package) and, when selected runs differ in version, shows a side panel with a version dropdown listing every entry between the two versions inclusive of the later one.
- Global view (new, beside line view): pick one session or All, one/several/all models, one or all four globals; shows human vs model scores, each model's reasons and the model's tips.
- Per-line comparison table: rows = sessions + "All" row; columns Human | Model A | Model B...; cell = line-code agreement % with human and line count; click row opens that session in line view. MITI-only, configured in code (little or no YAML config); generalise when another evaluation type (e.g. ADHD) arrives.
- Line view: each line's model reason shown inline (today only in click popup `line/LinePopup.tsx`).

### PR group 5 - Parts splitter, `miti-parts`, `miti-jev` (eval-only)
Order: 5a per-slot metric (per-code per-volley agreement with human; also per-human-utterance agreement) -> 5b `parts` splitter + combos table + load check -> 5c `miti-parts` -> 5d `miti-jev`. After PRs 1-4.
- Today's steps (`engine/src/onolys_engine/steps/*.py`): `segment.volleys`, `segment.split_on_reflection`, `llm.code_batches` (batch, context_turns 6, max_drop_rate), `llm.rate_globals`, `llm.oneshot`, `llm.tips`. Pipelines at `engine/src/onolys_engine/evaluations/<id>/pipeline.yaml`. Evaluation ids today: `miti`, `oneshot-single`, `oneshot-split` (`onolys-eval/core/src/onolys_eval/constants.py` `EVALUATION_IDS`).
- Segment steps: `segment.volleys` (today) and new `segment.parts` (split each clinician turn after `. ? !` and at `; — :`). The "parts" splitter == follow-ups.md section 2 "numbered clinician units" (`segment.units`): `docs/agent_files/refactor-revamp-20261128-0102/follow-ups.md`.
- Coder steps: existing `llm.code_batches` (frontier model; replaces the brief's `code.llm`) and new `code.jev` (or `llm.code_jev`, Claude's call, matching `llm.*` naming) (TypeSafe Jev via LiteLLM's decisions route; upgrade LiteLLM to latest — locked 1.110.2 in onolys / 1.111.0 in eval — which is an engine change -> version bump + changelog). Jev version: newest at build time, pinned in `models.yaml` (`infra/models.yaml` in onolys plus eval copy `config/models.yaml`; no `kind` field yet). `protocol.yaml`: `engine/src/onolys_engine/protocols/miti-4.2.1/protocol.yaml`.
- Combos table = a mandatory check only, read by the pipeline load check: it lists the allowed (segment, coder, add-on, model kind) combinations; load fails if the pipeline's combination is not listed. The pipeline YAML names its segment step, coder step and the prompt add-on (e.g. `with: {addon: segment-parts.md}` on the coder step). No combos.yaml exists yet; proposed new file under `engine/src/onolys_engine/evaluations/` (or a pipelines dir), e.g. `combos.yaml`:

| segment | coder | allowed prompt add-on | model kind |
|---|---|---|---|
| volley | llm.code_batches | none | chat |
| parts | llm.code_batches | segment-parts.md | chat |
| parts | code.jev | none (question template + `protocol.yaml` definitions) | classifier (jev-*) |

- Evaluation types: `miti` (volley + llm), `miti-parts` (parts + llm), `miti-jev` (parts + jev codes + jev globals).
- `miti-parts`: numbered parts, batched by a pipeline setting `batch` (default `{volleys: 25}`, also allows `{parts: 1}`); model returns `{part id, code}`; ids validated. Globals and tips as in `miti`.
- `miti-jev` codes: one Jev `choice` call per part, 11 labels (10 MITI codes + none) described from `protocol.yaml`; context = 4 turns before and 2 turns after (pipeline setting); ~25 calls in parallel through LiteLLM; highest-probability label wins; probabilities stored, not shown. No reasons, no tips. Line view shows only the chosen code.
- `miti-jev` globals: one Jev request with the whole transcript and 4 questions (one per global), each a 1-5 choice with the manual's level definitions; highest-probability level wins; probabilities stored. Sessions are always <= 20 minutes, so no long-context handling.
- Reply reading is owned by each coder step; everything after is shared: one code per part -> merge per volley with MITI rules (once per code, CR beats SR, one persuasion slot) -> for comparison, merge part tags per human-coded utterance (by text overlap) and compare per utterance, plus the per-volley metric.
- Failure: a part that still fails after LiteLLM retries fails the whole session (cell); fixed by Re-running the whole run.
- No cascade, no spike, no frontier-model per-volley/per-global A/B (dropped for now; revisit after results). "Coded-question break" dropped (no one remembers its meaning). Non-English stays out.
- Research (2026-11-28, vendor/secondary sources, nothing run): Jev strong on easy labels (95-99% on simple sentiment), weak on fine-grained/rubric labels (~58%); ~90% vs ~97% frontier on one practitioner test; ~$0.04 per 1M input tokens, output free, ~0.36 s/request; alpha, 1.14 exists. MI coding is hard even for GPT-4.1 (AutoMISC macro-F1 0.42, 0.35 on harder set); SR vs CR hardest; 2-3 volleys of context helps then plateaus. No published Jev MI results.

### PR 6 - Cleanup, one per repo (last)
From `docs/agent_files/refactor-revamp-20261128-0102/follow-ups.md` sections 4 and 3, status checked against main. Skip the optional lint greps. New-dataset converters only when the owner names a dataset.
- DONE, dropped: eval Terraform staging/prod trim; `docs/testing/local-setup.md` rewrite (left: one stale "retired admin frontend" mention, one-liner fix).
- onolys open:
  - `docs/architecture.md` (still describes engines/core, `onolys_engine_core`) + fold ADRs `docs/decisions/0017-0025`.
  - Stale `engines/...` paths in `docs/architecture.md`, `docs/contracts/README.md`, `docs/implementation/llm-client.md`, `docs/implementation/logging-and-phi.md`, `docs/reference/configuration.md`, `docs/reference/eval-datasets.md`.
  - `api/src/onolys_api/voice/` (9 files) merge to 2.
  - `.github/workflows/deploy-prod.yml:18` `resolve` still uses `DEPLOYER_STAGING_SA` (+ `infra/outputs.tf` `deployer_staging_email`, `deployer.tf`).
  - WIF/IAM convergence.
  - `git_sha`/`llm_*` Terraform ownership (`infra/main.tf`, `modules/environment/variables.tf`).
  - Rename `EVAL_CAP_DAY` (product daily cap; new name is Claude's call).
- eval open: stale `docs/reference/eval-site.md` (refers to eval/web, eval/backend, legacy runs); rename `EVAL_*` vars (`EVAL_ALLOWED_EMAILS`, `EVAL_MAX_PER_PROVIDER`, `EVAL_WIF_PROVIDER`, `EVAL_DEPLOYER_SA`, `EVAL_GCP_PROJECT`, `EVAL_HOSTING_SITE`, `EVAL_VITE_FIREBASE_*`); WIF; `git_sha`/`llm_secrets` in eval infra.
- NEW, duplicated docs: `eval-site.md`, `eval-datasets.md`, `isolated-environments.md` exist in both repos; onolys also has `backend-api.md` (eval backend) and eval text in `docs/reference/infra.md`. Decided (owner, 2026-11-29): onolys-eval owns them (`eval-site.md`, `eval-datasets.md`, `isolated-environments.md`, `backend-api.md`, eval text in `infra.md`); delete the onolys copies, fix links.
- NEW, folded revamp leftovers:
  - (a) Prod auth email links still point to `onolys.firebaseapp.com`; fix needs a custom SMTP sender for Firebase Auth emails. Owner-only part: choose/verify sender domain + provide SMTP credentials. Decided (owner, 2026-11-29): custom SMTP sender via Resend (already wired for staging). Owner-only: verify sender domain, provide SMTP credentials.
  - (b) Review follow-ups: move range reads of stored files into the shared product library (onolys api/engine shared lib, used by eval); seed eval test data through the real admission path instead of direct writes; engine exports `MAX_CHANGE_GOAL_CHARS` and eval imports it instead of its own copy (PRD 10 deviation; touches engine public API -> engine version bump + changelog line).

### Rules (`docs/rules/core-rules.md`, onolys; hand-copied to onolys-eval)
Existing: onolys `docs/rules/` has `coding-rules.md`, `design-rules.md`, `infra-rules.md`; eval has `coding-rules.md`, `design-rules.md`. `core-rules.md` is new in both; add an `AGENTS.md` pointer to it in each repo.
1. Any change to engine code or protocol (MITI rules, prompts) bumps the engine version and adds a `CHANGELOG.md` line tagged `[Engine]` or `[Protocol]`.
2. Any change to a dataset item's human labels or transcript gives that item a new id.
Lands with PR 1 (first engine change; owner, 2026-11-29), together with `CHANGELOG.md`.

## Goals, non-goals, anti-goals
- Goals: compare any past run with any other comparable run without re-running; less noise on eval tabs; a new tab/section = YAML edit; clinicians see one clean Notes section.
- Non-goals: engine or metric maths changes; per-slot metrics, Jev, per-volley experiments; non-English; dataset fingerprinting; CI enforcement of version bumps; migration of old runs; side-by-side layout config; Jev in the product; cascades; frontier-model per-volley/per-global A/B; coded-question break; optional lint greps.
- Anti-goals: run history becoming a query builder; custom retry/jitter code beside LiteLLM; comparing runs with different item ids silently.

## Builder check — settled
Owner answers already given and Claude's calls (marked) for questions a builder raised.

| Question | Answer |
|---|---|
| When to start, and on what? | Original owner condition (PRDs 00-10 merged, checked, deployed) is only partly met. Status 2026-11-29: merged (onolys main ab7ef40f, eval main 8ab5703); prod deployed at #87 (d93f7b48), not #88; staging deployed #88; eval deployed and green; onolys main CI failing `web-e2e` on #90 (docs-only commit, cause unknown); PRD 09 Tasks 10-12 (pre-apply gates, Terraform apply staging+prod, moved-block cleanup) todo; PRD 06/08 hosted gates pending; eval live acceptance sweep skipped by owner; open onolys PRs #76, #72. Decided (owner, 2026-11-29): design now, code later; step 0 before coding PR 1 = fix main `web-e2e`, finish PRD 09 Tasks 10-12, deploy prod to main. Merged code re-read and facts above verified against it (Claude's call) |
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
| Red button | `@onolys/common` (v0.4.2) already has `variant="destructive"`; switch `DeleteSession.tsx` to it, no change to common (Claude's call) |
| Acceptance | Tests for changed code only; PR 2-4: PRD 10's snapshot tests still match (no number changes); click-through on deployed eval (Claude's call) |
| Partial/cancelled runs in compare | Matched on requested session ids; sessions with no result show n/a (Claude's call) |
| Cancel | Keeps finished cells, stops queued ones, lets in-flight calls finish (Claude's call) |
| Duplicate pop-up and running runs | Also lists matching runs still running (Claude's call) |
| Human reference | Taken from the dataset's gold, not stored as a run; 1 run vs human works (Claude's call) |
| Delete | Permanent; not allowed while running, cancel first (Claude's call) |
| Splitter edge cases | No split inside numbers ("3.5"), common abbreviations ("Dr."), or "..."; empty parts dropped; part id = turn number + part number, stable across re-runs and repeats (Claude's call) |
| Prompt add-on files | `segment-parts.md` written in 5c, named by the pipeline YAML and checked against the table; volley wording stays in `code.md` (supersedes: both written in 5b) |
| Telling Jev from chat models | `models.yaml` gets `kind: chat | classifier`; combos table checks the kind (Claude's call) |
| Jev input | Code definitions from `protocol.yaml` only, no examples; 4 turns before / 2 after count both speakers (Claude's call) |
| Cleanup infra changes | Agent runs Terraform plan first, then applies, per the revamp rule (Claude's call) |
| Re-run failed sessions only | Not offered for now (owner) |

## Open risks
- Version not bumped on a prompt/protocol change -> different engines compared as same. Mitigation: core-rules rule 1; cheapest test: review a few post-revamp engine PRs for changelog lines.
- Merged shape (cells, report loader) was verified 2026-11-29 against main; re-verify before PR 2/3 design if main has moved.
- Changelog parsing depends on a stable format; define the format with the first entry.

## Open questions
None open (all answered 2026-11-29).

## References
- `docs/agent_files/refactor-revamp-20261128-0102/follow-ups.md`
- `docs/agent_files/owner-follow-ups.md` (untracked in the main checkout; mention only)
