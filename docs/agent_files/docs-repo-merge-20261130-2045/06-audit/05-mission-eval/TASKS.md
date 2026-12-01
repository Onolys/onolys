---
status: draft
summary: Scoped stage 05 PRs covering all 10 mission and eval objective findings, none closed yet
date: 2026-12-01
---
# Tasks for 05 Mission and eval objective

Use [06 Audit](../PRD.md), the [master tasks](../TASKS.md), the [ranked report and approved defaults](../../../chore-audit-20261201-0350/report.md) (owner decisions [OD-3](../../../chore-audit-20261201-0350/report.md#od-3), [OD-5](../../../chore-audit-20261201-0350/report.md#od-5), [OD-7](../../../chore-audit-20261201-0350/report.md#od-7)), the [approved objective](../../../chore-audit-20261201-0350/objective.md), [mission](../../../../mission.md) and `docs/rules/*.md`. Start after stage 04 merges. Each row is a scoped PR. Branch each PR off current main, and merge the prerequisite and any PR that touches the same files before starting the dependent PR. Use the existing product, eval and repository CI gates. Local runs are typecheck and lint only; push and let CI run the tests.

Source recheck on main at `d9d53f0a` (stages 01 to 02 merged, stage 03 U01 to U10 merged, U09 in #157 and U10 in #156). Findings are the 10 with fix group "05 Mission and eval objective": F-005, F-086, F-112, F-115, F-116, F-125, F-186, F-191, F-196, F-198. None is closed by stages 01 to 03; each is still open at its cited lines (line numbers may have drifted). F-006 is listed under OD-5 but belongs to stage 04 (R15) and is not in this stage. For every task, re-read the cited lines first and drop any part an earlier PR already changed. Core rules apply: an engine or protocol change bumps the engine version, the changelog and the root `uv.lock` in the same PR (rule 1); a change to a dataset item's labels or transcript gives it a new id (rule 2). Comparison identity changes (M01) can invalidate stored fingerprints; record that in the PR.

## Findings already closed

| Finding | Status | PR and evidence |
| --- | --- | --- |
| None | none of the 10 closed | Rechecked on `d9d53f0a`: F-005 (`runs/create.py` `_session_set` still hashes only source, transcript and gold sha), F-086 (no manual citation in `Terms.tsx`), F-112 (`miti-jev` still 20 min; oneshot pipelines still lack the checks), F-115 (`catalog.py` still labels `miti` "(prod)" by name and eval infra pins staging), F-116 (`goal.ts` still says the span is never sent), F-125 (`mission.md` still silent on the 20-minute audio cap, `onolys/infra/stt_providers.yaml:7`), F-186 (`quality_label` only in `compareApi.ts` and fixtures), F-191 (Notes line at `ReportSections.tsx:310` and header at `ReportView.tsx:85`), F-196 (`lines.py` aggregate calls `no_line_output(runs)` without the engine; drill-down passes it), F-198 (`reportText.ts` still maps the two codes to the generic line). |

## Tasks

| Task | Scope | Findings | Depends on | Status |
| --- | --- | --- | --- | --- |
| M01 | Eval backend: canonical comparison identity | F-005 | R03, R15, R16, R18, R20 | done (fix/audit-final) |
| M02 | Eval core: one per-engine scoring and evidence capability | F-196 | R18, R20 | done (fix/audit-final) |
| M03 | Engine: one input-check block for every evaluation | F-112 | R13 | done (fix/audit-final) |
| M04 | Eval backend: prod label from canonical route inputs | F-115 | R15, R19, R20, R27 | done (fix/audit-final) |
| M05 | Product API and web: optional coded span at session input | F-116 | R05, R09, R21, R22, R24 | done (fix/audit-final) |
| M06 | Mission: state the audio ingestion cap | F-125 | M05, R21 | todo |
| M07 | Product web: specific report caveats and span meta line | F-191, F-198 | R24, M03 | todo |
| M08 | Product web: manual citation in Terms | F-086 | R24 | todo |
| M09 | Eval web: show the quality label in the Line view | F-186 | R28, R30 | todo |

Task count: 9. Finding count: 10 (0 closed, 10 open).

Order and pairs (two at a time, different areas, no shared files or prerequisite): M01+M03, M02+M08, M04+M05, M06+M09, M07 alone. M03 bumps the engine version, so it runs before any other engine change in this stage. M05 changes the API contract and web together and M06 states its result, so M06 follows. Stage 04 file overlap: R03, R15, R16 and R18 with M01 (`eval_sessions.py`, `compare/loader.py`, `runs/create.py`); R18 and R20 with M02 (`constants.py`, metrics layout); R12 and R13 with M03 (engine pipelines, version series); R15, R19 and R27 with M04 (`catalog.py`, backend image, eval Firebase and boot config); R05, R09, R21, R22 and R24 with M05 and M07 (rating schema, API data models, upload limits, web wording); R28 and R30 with M09 (eval web display and layout). All of these are merged before this stage starts, so the entries matter only if the gate is relaxed or a rebase is needed.

## M01 — Eval backend: canonical comparison identity

Fix: `runs/create.py:73-81` (`_session_set`) and `compare/loader.py:135-149` decide run equivalence from source, transcript and gold identity only, without the selected span, language, clinician or change goal, though those enter the session fingerprint at `eval_sessions.py:119-131` (F-005). Hash the canonical comparison-relevant inputs per session (the pinned inputs the cells actually use) into `session_set_hash`, and test equivalence across runs. List which treatment differences are intentional experiment inputs (engine, combo, repeats) and have compare disclose them rather than reject.

Single source: one canonical comparison-input projection used by both run creation and the compare loader.

Preserve: transcript-only runs, run creation response, current compare output for runs over identical inputs. Verify with eval backend tests using synthetic sessions: equal inputs compare, a different span, language, clinician or change goal gives `runs_not_comparable`, and a disclosed experiment difference compares. Note old fingerprints may no longer match.

## M02 — Eval core: one per-engine scoring and evidence capability

Fix: oneshot parsers populate per-turn predictions (`summary/run_report.py:150-154`), so aggregate line scoring (`metrics/lines.py:83-87,139-146`) scores by output presence alone, while drill-down also checks the engine capability that excludes oneshot (`constants.py:4-8`, `metrics/line_drilldown.py:18-21,58-76`) (F-196). Define per-engine scoring and evidence capabilities once in `constants.py` and enforce them in both paths. The line-evaluation set already exists; the aggregate path must pass the combo's engine.

Single source: one capability definition read by metrics and drill-down.

Preserve: scores for supported line engines, oneshot count and globals metrics, report shapes. Verify with eval core tests over oneshot and supported line engines across aggregate metrics and drill-down: a scored line metric always has inspectable predictions, and unsupported engines show the same unavailable reason in both.

## M03 — Engine: one input-check block for every evaluation

Fix: `evaluations/miti-jev/pipeline.yaml:8` caps duration at 20 minutes while mission and `miti/pipeline.yaml:9` say 25; `oneshot-single` and `oneshot-split` omit `duration_min`, both `min_turns` checks and `checks.language`; `miti-jev` has no `globals.cap` and no tips step; jev globals carry `reason=""` and `evidence=[]` (`steps/jev.py:130-132`) (F-112). Use one shared input-check block with the mission limits in every evaluation. Where an engine must differ (for example jev context size), record it in the changelog and the eval catalog. Decide the jev globals and cap question in the PR and record it.

Single source: one input-check block referenced by every `pipeline.yaml`.

Preserve: the `miti` production behavior and its thresholds, report schema. Core rule 1: bump the engine version, add the changelog entry (`[Engine]` or `[Protocol]`) and relock root `uv.lock` in this PR. Verify with engine tests that one synthetic session passes or fails identically in all five evaluations, and with eval backend tests of the catalog.

## M04 — Eval backend: prod label from canonical route inputs

Fix: `catalog.py:146-156` labels the default combo "(prod)" from the `mid` route of `ROUTES_FILE`, but the image ships staging routes (`backend/Dockerfile`) and infra pins `product_env = "staging"` (`eval/infra/modules/environment/services.tf:9,14`). The staging `mid` route is an Anthropic model, the prod `mid` route (`onolys/infra/prod/routes.yaml`) is a Gemini model, so the wrong combo is labeled prod (F-115). Default per OD-3: resolve the prod label from `onolys/infra/prod/routes.yaml`, copied into the image. If the file cannot ship, drop the "(prod)" label.

Single source: the prod routes file, shared with product deploy.

Preserve: staging routes for execution, catalog response shape, eval objective 8 (choose and track the prod combo). Verify with eval backend catalog tests using a synthetic prod routes file that differs from staging, and the eval backend image build in CI. Record the effective cloud check as owner check OC-2.

## M05 — Product API and web: optional coded span at session input

Fix: no UI sets `coded_span` (`onolys/web/src/features/rating/SetupFields.tsx`, `goal.ts:3` "The coded span is never sent"), and `session_too_long` copy (`src/api/errors.ts:15`) only says upload something shorter (F-116). Default per OD-5: add an optional coded-span field (start and end, mm:ss) on New session, send it as `coded_span` in milliseconds, validate it against the mission limits (25 minutes, 6,000 words, half-open range) and make the `session_too_long` message point at the field. Confirm the API accepts the span at the session input, and keep the rating card free of `coded_span` (R05).

Single source: the API session input schema; the web form derives its limits and error text from it.

Preserve: whole-session coding when the field is blank, existing upload and retry flow, error codes. Verify with product API tests for a valid, an inverted and an over-limit span, and web component and browser CI tests of the field and its messages. Engine untouched, so no version bump.

## M06 — Mission: state the audio ingestion cap

Fix: `docs/mission.md:18` allows a coded portion up to 25 minutes and says longer portions need a narrower `coded_span`, but uploaded recordings over 20 minutes are rejected before any span applies (`max_audio_s: 1200` in `onolys/infra/stt_providers.yaml:7`, `audio_too_long` in `onolys/api/README.md:17`), so for audio the 20 to 25 minute range and narrowing a long recording are unreachable; `docs/reference/warnings.md:17` adds a third rule, a 20-minute `coded_window` (F-125). Default per OD-5: state the recording ingestion cap separately from the MITI coded-portion limits in the mission, and reconcile the `warnings.md` rule and the web `audio_too_long` copy with it. Do not raise the cap; live capacity for longer audio stays an owner check.

Single source: the mission states both limits; README, warnings reference and copy point to the STT map value.

Preserve: all other mission principles and non-goals. Follow `docs/rules/docs-rules.md`. Verify with the docs link and index checks in CI and by grep that no doc contradicts the stated numbers. The docs rebuild (07) reuses this wording.

## M07 — Product web: specific report caveats and span meta line

Fix: `features/report/reportText.ts:29-44` reduces the unknown-speaker and unvalidated-language warnings to the generic processing note, though the engine emits them separately (`steps/prepare.py:45-54`, `steps/checks.py:90-99`) (F-198). Render plain-language caveats for those two known codes, keeping uncertainty and safe affected-turn information when present (mission principle 3). Also show the Protocol, Coded span and Date meta line on real reports as well as the sample (`ReportView.tsx:79-85`) and drop the duplicate "Coded span" line from Notes (`ReportSections.tsx:310`) (F-191). Notes stay method and limits only, with warnings counted as limits (confirm in the PR).

Single source: `warningNotes` maps each known code once; one meta header for sample and real reports.

Preserve: unknown codes still collapse to one generic line, each message once; no new report fields unless the engine already emits them. If the engine must add warning detail, that is a separate engine change with the version bump. Verify with web unit tests for each code and for the header with and without a span, and the web CI jobs.

## M08 — Product web: manual citation in Terms

Fix: `features/legal/Terms.tsx:11` has the not-official line but no MITI 4.2.1 manual citation anywhere in Terms (F-086). Add the citation per OD-7. The footer notice stays site chrome and the report Notes stay free of citation or not-official text.

Single source: Terms carries the citation; landing page and Terms both carry it, the report does not.

Preserve: existing Terms text and links. Verify with a web test that Terms renders the citation and that the report Notes do not. The designated support address (F-087) is a separate stage 03 or 04 item and not part of this task.

## M09 — Eval web: show the quality label in the Line view

Fix: `quality_label` is typed and validated (`src/compare/compareApi.ts:29,136`) but never rendered, so HLQC sessions show no human reference (F-186). Default: show the label in the Line view human header, formatted as a plain label with an n/a state when null (objective 2: HLQC high and low quality labels). If the owner prefers, drop it from the payload and from the fixtures instead.

Single source: the compare payload type.

Preserve: current Line view layout and sessions without a label. Verify with eval web tests using the HLQC-style fixture with a label and the existing fixtures with `null`, plus browser CI.
