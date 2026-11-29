---
status: draft
summary: 12 tasks - mission.md edit, engine cuts (reflection warning step, citation/not-official fields, Method sentences into engine), engine-v2 + CHANGELOG + accessor, web typing/Notes/hint/Delete, core-rules in both repos, tag and purge at deploy.
date: 2026-11-29
---
# Tasks: 01 Report/session tweaks, engine cuts, CHANGELOG, core-rules
Source of truth: [PRD.md](PRD.md). Web and engine change together so no dead field survives; engine becomes engine-v2 with an in-package changelog and public accessors. CI already runs tests on push and PR (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16); agents do every step except OA4. Branch is cut from main after 00 is green.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Edit `docs/mission.md` to match the report cuts | none | done |
| 2 | Remove `checks.client_speaks_first` and the reflection warning | 1 | done |
| 3 | Remove citation + not-official fields; move Method sentences into engine | 2 | done |
| 4 | Engine-v2: version bump, CHANGELOG, accessors, parser test, relock | 3 | done |
| 5 | Web: regenerate API types, sample, warning text | 3 | done |
| 6 | Web: Method becomes Notes; Feedback stops showing warnings | 5 | done |
| 7 | Remove the "close this tab" hint | none | done |
| 8 | Delete button destructive | none | done |
| 9 | `core-rules.md` + `AGENTS.md` pointer (onolys) | 4 | done |
| 10 | `core-rules.md` + pointer in eval repo | 9 | done |
| 11 | After merge: tag `engine-v2` | 4, 6, 7, 8, 9 | todo |
| 12 | Deploy: purge old stored reports, prod deploy | 11 | todo |

## Task 1 — Edit `docs/mission.md` to match the report cuts
What it is / what it means: R7 (owner, 2026-11-29). The mission governs, so it changes first in the PR; later tasks must not contradict it.
What changes at a high level: Non-goals bullet on official-MITI claims keeps the no-claim rule but no longer names the Moyers citation or "not an official MITI product" as report content; says the notice and citation live on the landing page and terms. The report/limits text says Notes carry method and limits only. Principle 3 gets a one-line exception: `reflection_before_client_speech` dropped by owner decision (2026-11-29), the only warning removed on these grounds. Nothing else in the mission changes; `AGENTS.md` scope line stays.
Done when: `grep -n "Moyers\|not an official MITI product" docs/mission.md` is empty; principle 3 carries the exception; the diff touches only those three places (reviewed). Docs only, no test code.

## Task 2 — Remove `checks.client_speaks_first` and the reflection warning
What it is / what it means: R4 first bullet, Decision 7. Delete the step instead of filtering it in the web (rule 16). The schema enum and `warnings.md` never listed the code, so nothing to edit there.
What changes at a high level: Delete the step in `checks.py`, its line in `evaluations/miti/pipeline.yaml`, `REFLECTION_BEFORE_CLIENT_SPEECH_CODE` in `constants.py`, and its tests.
Done when: `tests/steps/test_checks.py` passes without the removed cases; a pipeline-load test (existing) still passes; a report built from the clinician-first fixture has no `reflection_before_client_speech` warning; grep for the code in `engine/src` and `engine/tests` is empty (fixtures finish in Task 3).

## Task 3 — Remove citation + not-official fields; move Method sentences into engine
What it is / what it means: R4 second and third bullets, R3 engine side. The web will render only engine data, so every Method sentence the web hardcodes today must live in `method.limits`.
What changes at a high level: Remove `citation` and `not_official_miti_coding` from the report model, report config, `report.yaml`, the report step and `report.schema.json` (regenerate if generated). Move hardcoded web Method sentences (tone/pauses unavailable, labels/timestamps/splitting caveat) into `method.limits` in `evaluations/miti/report.yaml`. Regenerate all fixtures holding the fields (the three `report_*.json`, five equivalence JSONs, two golden `good_practice.json`) with the repo's regeneration tool, not by hand.
Done when: `tests/steps/test_report.py`, `tests/report/test_config.py`, `tests/report/test_model.py`, golden and equivalence tests pass on updated fixtures; a report from the fixture client has `method` with only `statement` + `limits`; engine grep for `not_official_miti_coding|method.citation|reflection_before_client_speech` is empty.

## Task 4 — Engine-v2: version bump, CHANGELOG, accessors, parser test, relock
What it is / what it means: R5, Decisions 1-6 and 10. Integer version N, `engine-vN` tag, pyproject `0.N.0`; the engine owns the changelog format and parser so eval reads it from its pinned install.
What changes at a high level: `pyproject` to `0.2.0`; new in-package `CHANGELOG.md` with a baseline `engine-v1` entry and an `engine-v2` entry (removed fields and warning); `public.py` gains `engine_version()` and `changelog()` (via `importlib.resources`, `ChangelogEntry` as specified), exported from `onolys_engine`; `engine/README.md` links the changelog; root `uv.lock` relocked.
Done when: a changelog unit test passes (heading format, strictly descending versions, `[Engine]`/`[Protocol]` line prefixes, newest N equals pyproject minor via `importlib.metadata`); a test shows `engine_version() == 2` and `changelog()` parses both entries; `from onolys_engine import engine_version, changelog` works from an installed wheel; `uv lock --check` clean.

## Task 5 — Web: regenerate API types, sample, warning text
What it is / what it means: R4 web bullet, Decision 8. The web typing must stop carrying the removed fields; no optional/tolerant reads.
What changes at a high level: Run `npm run gen:api` to regenerate `report.d.ts`; remove the reflection entry from `reportText.ts` WARNING_TEXT; strip citation, flag and the reflection warning from `sample.ts`.
Done when: `npm run check:api` clean; `tests/features/report/sample.test.ts` updated and passing; web typecheck passes; grep for the removed names in `web/src` and `web/tests` is empty apart from files Task 6 still rewrites.

## Task 6 — Web: Method becomes Notes; Feedback stops showing warnings
What it is / what it means: R3, Decision 8. One muted list at the end of the report holding engine data only (rule 11); warnings move out of Feedback.
What changes at a high level: Rename Method to Notes (rendered last in `ReportView.tsx`); one bullet list from `r.method.statement`, `r.method.limits`, the coded-span line from `r.coded_span`, and `warningNotes(r.warnings)` (all codes incl. `short_session`, deduped, unknown gets a generic line); delete hardcoded Method sentences; NOTE token styling; section renders if either list is non-empty. Feedback returns early only when there are no tips and loses its notices loop.
Done when: updated `ReportView.test.tsx` covers Notes content (method, limits, each warning text once, incl. `short_session`, no "Method & limits", no citation/not-official text) and Feedback (no warnings shown, hidden without tips), replacing the old method/citation and warning-in-Feedback tests; web tests for the report feature pass.

## Task 7 — Remove the "close this tab" hint
What it is / what it means: R1. Processing screens must never show it.
What changes at a high level: Delete `HINT_BACKGROUND` and its `hintFor()` branch in `timeline.ts`; update the listed tests (`SessionPage`, `timeline`, `Interview`, e2e `visual.spec.cjs`); fix the sentence in `docs/concepts/user-rating.md`.
Done when: `SessionPage.test.tsx`, `timeline.test.ts` and `Interview.test.tsx` pass with the hint assertions removed or inverted; grep for `HINT_BACKGROUND` and the hint text in `web/src`, `web/tests` is empty; the doc sentence no longer mentions it.

## Task 8 — Delete button destructive
What it is / what it means: R2. Delete should look dangerous.
What changes at a high level: `DeleteSession.tsx` button variant `secondary` to `destructive` (exists in common `button.tsx`; no common change).
Done when: a test in the session feature asserts the Delete button renders with the destructive variant (class/attribute as the existing button tests check) and passes.

## Task 9 — `core-rules.md` + `AGENTS.md` pointer (onolys)
What it is / what it means: R6, Decision 9. Two rules: engine/protocol change bumps version, changelog and relocks `uv.lock` (reviewer enforces, no CI check); a changed label or transcript gives the dataset item a new id.
What changes at a high level: Add `docs/rules/core-rules.md` with the PRD wording and short rationale each; add one pointer line to the Rules section of `AGENTS.md`. Done now so it is in force for later engine PRs.
Done when: file exists with both rules; `AGENTS.md` links it; link check passes (the file is referenced and the path resolves). Docs only.

## Task 10 — `core-rules.md` + pointer in eval repo
What it is / what it means: R6 eval half. This task touches a different repo: Onolys/onolys-eval (`/root/projects/onolys/onolys-eval`), a tiny docs-only commit on its main.
What changes at a high level: Copy `core-rules.md` to eval `docs/rules/` keeping both rules, with rule 1 noting "engine = Onolys/onolys"; add a pointer in eval `AGENTS.md`. Own branch/commit through eval's normal flow.
Done when: file exists in eval, linked from its `AGENTS.md`; eval CI is green on the commit (AC: core-rules in both repos).

## Task 11 — After merge: tag `engine-v2`
What it is / what it means: Decision 3. Tag on the merge commit of the engine-changing PR, pushed by the agent after merge (eval pins by SHA, so tags are navigation only).
What changes at a high level: After the PR merges with green CI, `git tag engine-v2` on the merge commit and push.
Done when: `git ls-remote --tags origin engine-v2` shows the merge sha; main CI on that sha is green.

## Task 12 — Deploy: purge old stored reports, prod deploy
What it is / what it means: Decision 8 and O1: no tolerant read, so old stored reports (with removed fields) are deleted at deploy; nobody uses the service yet.
What changes at a high level: Agent purges stored reports in staging then prod around the deploy; staging deploy runs first; prod `deploy-prod` is dispatched and the run URL posted for approval (OA4).
Done when: staging smoke is green and a fresh session's report renders Notes with no stale-report errors; prod deploy success on the merge sha; stored-report count after purge verified as zero before new sessions are made.

## Owner-only steps (not tasks)
- OA4: approve the `production` environment run of `deploy-prod` (Task 12), unless the agent's `gh` token may approve.
