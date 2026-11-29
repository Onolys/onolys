---
status: approved
summary: PR 1 (also edits docs/mission.md so the report no longer requires the not-official line, citation or reflection warning) - clean the report (Method -> Notes, no citation / not-official line / reflection warning), drop the "close this tab" hint, make Delete red; cut the same fields and the warning out of the engine; bump engine to engine-v2 (0.2.0); ship an engine CHANGELOG.md with a parser; add docs/rules/core-rules.md in both repos.
date: 2026-11-29
---
# PRD: 01 Report/session tweaks, engine cuts, CHANGELOG, core-rules

Repo/branch: Onolys/onolys (new branch off main after SP00; eval gets one tiny docs commit) · Depends on: 00 (readiness: web-e2e fixed, prod at main) · Owns: `web/src/features/{report,session}/*` + tests, `engine/` (report model/config/step/pipeline, schemas, fixtures, version, CHANGELOG), `docs/rules/core-rules.md`, `AGENTS.md` pointer, `docs/mission.md` (R7); eval: `docs/rules/core-rules.md` + `AGENTS.md` pointer only. Does not own: eval pin bump (SP04), eval UI, any per-run version storage (SP03).

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in [owner-actions.md](../owner-actions.md) are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| Green main CI + prod at main | 00 | `web-e2e` fix merged (AC1) and `deploy-staging` ran on main HEAD; branch is cut from that main | Yes: R1-R6 (web edits, engine cuts, fixtures, CHANGELOG + parser, core-rules, eval docs commit) are code/doc work that needs no deployed state; build on a branch off current main | PR merge (CI must be green) and prod deploy of the result |

## TL;DR
Web and engine change together so no dead field survives. Engine removes `checks.client_speaks_first` (the only emitter of `reflection_before_client_speech`), `method.citation`, `method.not_official_miti_coding`. Web turns "Method & limits" into "Notes" (bullets: method sentences + every warning text) and stops showing warnings in Feedback. Engine becomes `engine-v2` (`pyproject` `0.2.0`) with a first-class `CHANGELOG.md` inside the package and a tiny public accessor so eval reads versions/entries from its pinned install. Two rules land in `core-rules.md`.

## Problem
Owner wants a cleaner report, a clearly dangerous Delete, no "close this tab" hint, and an engine whose version means something so eval can compare runs across engine changes. No changelog or version discipline exists; `onolys-engine` is `0.1.0` and never bumped `[verified: engine/pyproject.toml:3; tags engine-v0 (2026-11-28), engine-v1 (2026-11-29) only]`.

## Goals / Non-Goals
**Goals:** items in Requirements; engine<->tag<->changelog convention decided once; eval can read changelog by SHA pin.
**Non-Goals:** per-run version storage / changelog panel (SP03/SP04); eval pin bump (SP04); CI enforcement of rules (owner: written rule only); `protocol.yaml:5` citation (protocol metadata, not report output; not in scope); editing historical `docs/reference/staging-e2e.md` run records.

## Requirements
**R1 Hint removal.** Delete `HINT_BACKGROUND` and its branch in `hintFor()` `[verified: web/src/features/session/timeline.ts:63,76]`. Update tests: `web/tests/features/session/SessionPage.test.tsx` (233-236, 971-984), `web/tests/features/session/timeline.test.ts` (191, 262; missed by brainstorm), `web/tests/features/interview/Interview.test.tsx:176`, `web/tests/e2e/visual.spec.cjs:203`; fix sentence in `docs/concepts/user-rating.md:16`.
**R2 Delete button.** `DeleteSession.tsx` `variant="secondary"` -> `"destructive"` (exists in common's `button.tsx`; no common change).
**R3 Notes.** `Method` -> `Notes` (id/title "Notes", rendered last in `ReportView.tsx:100`). One `<ul>`; every bullet is engine data, no hardcoded Method sentences in `ReportSections.tsx` (rule 11): `r.method.statement`, `r.method.limits`, the coded-span text and the warning texts (`warningNotes(r.warnings)`); delete the hardcoded Method sentences from `ReportSections.tsx`. Bullets are styled muted/smaller via the existing NOTE token (design rule 5). Warning notes: all codes incl. `short_session`, deduped, unknown -> generic line. Any Method sentence the web hardcodes today that is not in `method.statement`/`method.limits` (e.g. tone/pauses unavailable, labels/timestamps/splitting caveat, `ReportSections.tsx:323`) moves into the engine's `method.limits` (`evaluations/miti/report.yaml`) with fixtures regenerated; the coded-span line renders from `r.coded_span`. Renders if either list non-empty. `Feedback`: early return only on no tips; delete `notices` loop. `m.citation`/`not_official_miti_coding` lines gone. Tests: replace `ReportView.test.tsx:238` ("method, limits, citation...") and the warning-in-Feedback tests (155-160, 252-290).
**R4 Engine cuts.**
- Remove `checks.client_speaks_first` step (checks.py:92-122), its line in `evaluations/miti/pipeline.yaml:14`, `REFLECTION_BEFORE_CLIENT_SPEECH_CODE` (constants.py:204), tests `tests/steps/test_checks.py:84-93`. (Brainstorm said the code is in `miti-result.schema.json` enum and `docs/reference/warnings.md`: NOT so - schema lists only examples without it, warnings.md has no row `[verified: grep]`; nothing to edit there. `RESULT_WARNING_CODES` constants.py:33 also lacks it.)
- Remove `citation` + `not_official_miti_coding`: `report/model.py:194-195`, `report/config.py:28,47,72` (`MethodCfg.citation`), `evaluations/miti/report.yaml:16`, `steps/report.py:164`, `schemas/report.schema.json:786-800` (regenerate if generated from the model; else hand-edit), tests `tests/steps/test_report.py:136`, `tests/report/test_config.py:21,33,54`, `tests/report/test_model.py:84`.
- Regenerate/edit every fixture holding the fields: `engine/src/onolys_engine/evaluations/miti/fixtures/evaluation/report_{full,no_rating,partial}.json`, `tests/fixtures/equivalence/*.json` (5), `tests/golden/oneshot_{single,split}/good_practice.json`. Prefer the repo's regeneration tool over hand edits.
- Web: `web/src/api/report.d.ts` is generated (`npm run gen:api`, `web/package.json:21`) - regenerate, `check:api` must be clean; `reportText.ts:31` (WARNING_TEXT entry) and `sample.ts:290-295` (citation, flag, the reflection warning), `tests/features/report/sample.test.ts:169`.
**R5 Version + changelog.** See Architecture/Decisions.
**R6 core-rules.** `docs/rules/core-rules.md` in onolys; pointer line in `AGENTS.md` Rules section; hand copy to eval (`docs/rules/core-rules.md` + pointer in eval `AGENTS.md`).
**R7 mission.md (owner, 2026-11-29).** The report no longer needs the "Not official MITI coding" line, the Moyers citation, or the `reflection_before_client_speech` warning: the not-official notice and the citation live elsewhere (landing page / terms). Edit `docs/mission.md` (onolys; it governs, so it changes first in the PR): (a) Non-goals bullet "Any claim that Onolys is an official ... MITI coder": keep the no-claim rule but drop the sentence that names the Moyers citation and the "not an official MITI product" statement as report content; say the not-official notice and citation are carried by the landing page and terms, not the report; (b) `## The report` / `## Limits`: state that the report's Notes carry method and limits only, with no citation or not-official line; (c) Principle 3 "Preserve uncertainty": add a one-line exception: the `reflection_before_client_speech` warning is dropped by owner decision (2026-11-29), and is the only warning removed on these grounds. No other mission text changes. `AGENTS.md` scope line ("claiming official MITI status") stays: it forbids the claim, not the notice.

## Architecture
```
engine/pyproject.toml            version = "0.2.0"          # engine-vN <-> 0.N.0
engine/src/onolys_engine/CHANGELOG.md   # in wheel (packages=[src/onolys_engine] already includes it)
public.py: engine_version() -> int, changelog() -> list[ChangelogEntry]
ChangelogEntry(version:int, date:str, lines: list[tuple[Literal["Engine","Protocol"], str]])
```
Changelog format (stable, parser-checked):
```
## engine-v2 — 2026-11-29
- [Engine] Report no longer carries method.citation or not_official_miti_coding; checks.client_speaks_first and the reflection_before_client_speech warning removed.
```
Parser is in the engine (it owns the format); eval imports `changelog()` from the installed pin (no file path guessing). Reader uses `importlib.resources`. A unit test asserts: every heading `## engine-vN — YYYY-MM-DD`, versions strictly descending, each line starts `- [Engine]`/`- [Protocol]`, and newest entry N == minor of `pyproject` version (via `importlib.metadata`). That is the only mechanical sync; no CI gate beyond the normal test run.
Cross-SP interface (assumed by SP03/SP04): `engine_version()` returns the int N; run docs store `engine-v{N}` + git sha; changelog entries between two versions = `[e for e in changelog() if a < e.version <= b]`. Engine does not store anything per run.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Version scheme | Integer engine version N; `engine-vN`; pyproject `0.N.0` | `0.2.0` free-form semver; calendar | Existing tag `engine-v1` == today's `0.1.0`, so N=minor matches history; one integer is trivial to compare/range |
| 2 | This change | engine-v2 / `0.2.0` | patch bump | Report schema fields removed |
| 3 | Tags | `engine-v<N>` on the merge commit of each engine-changing PR, pushed after merge (agent, not CI) | Tag before merge; no tags | Eval pins by SHA, so tags are navigation only; not required for correctness |
| 4 | Baseline entry | Write `engine-v1 — 2026-11-29` "Baseline: revamp engine (tag engine-v1)"; skip v0 | No baseline; also v0 | Eval can show v1->v2 diffs for runs made on engine-v1; v0 is pre-revamp, no eval runs survive |
| 5 | Changelog location | `engine/src/onolys_engine/CHANGELOG.md` (inside package) | `engine/CHANGELOG.md` + copy | Installed-package read by SHA pin; one file; `engine/README.md` links it |
| 6 | Parser location | Engine public accessor | Eval parses text | Format owner parses; eval cannot drift |
| 7 | Warning removal mechanism | Delete the step, not a filter | Keep step, drop in web | rule 16 no dead code; brainstorm decision 53 |
| 8 | No compat for old reports | Web typing no longer has the fields; purge old stored reports at deploy (nobody uses the service yet); no `extra="ignore"` tolerant read | Keep optional fields, tolerant readers, `extra="ignore"` default | rule 16 |
| 9 | core-rules wording | Below | - | - |
| 10 | Lockfiles | Engine bump relocks root `uv.lock`; eval pin bump relocks eval `uv.lock` | Leave stale lock | Stale locks fail `uv lock --check` in CI and are guaranteed conflicts (see README seam 15) |

core-rules.md (text, two rules, short rationale each):
1. Any change to engine code or protocol (MITI rules, prompts) bumps the engine version (`pyproject` minor + new `## engine-vN` heading) and adds a `[Engine]` or `[Protocol]` line to `CHANGELOG.md`, in the same PR. Every engine version bump also relocks the root `uv.lock` (the `onolys-engine` workspace member version) in that PR, and every eval pin bump relocks eval's `uv.lock`. Reviewer enforces; no CI check.
2. Any change to a dataset item's human labels or transcript gives that item a new id. (Eval repo copy keeps both rules; rule 1 notes "engine = Onolys/onolys".)

## Manual steps
None owner-only except the prod deploy approval (OA4, see [owner-actions.md](../owner-actions.md)). Agent after merge: push tag `engine-v2`. Eval commit (core-rules copy) is a separate tiny commit in `Onolys/onolys-eval` main (docs only; deploys on CI as usual).

## Risks / Open Questions
- [RESOLVED: purge old stored reports at deploy (rule 16); no tolerant-read default, no `extra="ignore"`] O1: api/web may validate stored `report` strictly on read; old reports are deleted at deploy, so nothing needs to read them.
- [RESOLVED: no change needed] Eval reads none of the removed fields: grep of eval `backend/`, `core/src`, `web/src` for `not_official_miti_coding|citation|reflection_before_client_speech` finds only dataset gold files (their own `parse.warnings`, unrelated). Follow-up for SP04 pin bump: bump `onolys-engine`+`onolys-api` `rev` (now `6d81bbb1`) in `pyproject.toml` + `uv lock`; re-run eval tests (reports produced by new engine lack the fields; eval fixtures are unaffected); old eval runs are dropped anyway.
- [RESOLVED] Brainstorm path claims (schema enum, warnings.md) were stale; corrected in R4.
- [DEFERRED] `protocol.yaml:5` citation text stays (protocol source of truth).
- [DEFERRED] Engine-version number in report `run_info` (today `code_version` = git sha, `steps/report.py:154`): SP03 decides what runs store; this PRD only exposes `engine_version()`.

## Acceptance Criteria
- `grep -rn "reflection_before_client_speech\|not_official_miti_coding\|method.citation\|HINT_BACKGROUND" engine/src engine/tests web/src web/tests` -> no hits (historical `docs/reference/staging-e2e.md`, `protocol.yaml:5` excepted).
- Engine tests (steps/report, report config/model, checks, golden/equivalence) pass with updated fixtures; `npm run check:api` clean.
- A miti report built from the fixture client has `method` with only `statement` + `limits`, and no `reflection_before_client_speech` warning for a clinician-first transcript.
- Web: report page ends with "Notes" listing method bullets + each warning text once (incl. `short_session`); Feedback shows no warnings and hides when no tips; no "Method & limits" text; Delete button renders destructive variant; processing screens never show "close this tab".
- Changelog test (format, ordering, newest == pyproject minor) passes; `from onolys_engine import engine_version, changelog` works from an installed wheel; `engine_version() == 2`.
- `docs/rules/core-rules.md` exists in both repos, linked from both `AGENTS.md`.
- `docs/mission.md`: `grep -n "Moyers\|not an official MITI product" docs/mission.md` is empty; Non-goals/Limits no longer require the line or citation in the report and say the notice lives on the landing page/terms; Principle 3 carries the one-line `reflection_before_client_speech` exception; no other mission text changed (diff reviewed).
