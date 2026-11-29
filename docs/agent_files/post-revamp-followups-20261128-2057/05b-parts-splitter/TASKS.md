---
status: draft
summary: 10 tasks - Part shape + pysbd, segment.parts splitter, merge_codes extraction, public exports, combos table, load check, with.addon injection, regression guard, engine version bump + CHANGELOG, tag.
date: 2026-11-29
---
# Tasks: 05b Parts splitter, combos table, load check
Source of truth: [PRD.md](PRD.md). Engine-only. Adds `segment.parts`, the combos table as a mandatory load check (pipeline YAML names its add-on via the coder's `with.addon`; the table never supplies a value), and public exports for eval. `miti`, `oneshot-single`, `oneshot-split` stay byte-identical. CI already runs tests on push and PR (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16); agents do every step. 01 is a dependency only for Task 9 (version bump needs its CHANGELOG file and parser); Tasks 1-8 start earlier. No owner-only steps (owner-actions.md has no 05b rows).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | `Part` data shape, `State.parts`, pysbd dependency | none | done |
| 2 | `segment.parts` step | 1 | done |
| 3 | Extract `merge_codes` from `rules.apply` | none | done |
| 4 | Public `build_volleys`, `segment_params`, exports | 3 | done |
| 5 | Combos table and add-on file lookup | none | done |
| 6 | Pipeline load check, `Pipeline.combo` | 2, 5 | done |
| 7 | `with.addon` key and add-on prompt injection | 6 | done |
| 8 | Regression guard: real pipelines and goldens unchanged | 4, 7 | in-progress |
| 9 | Engine version bump, CHANGELOG, relock | 8, 01 merged | in-progress |
| 10 | After merge: tag the engine version | 9 | todo |

## Task 1 — `Part` data shape, `State.parts`, pysbd dependency
What it is / what it means: R2, Decisions 2 and 7. Parts are the unit later coders label; the data shape and the sentence library must exist before the step.
What changes at a high level: Add frozen `Part` (id `p{turn_no}.{part_no}`, turn id, volley id, start/end code points, text) and run-invariant `State.parts` beside `volleys`. Add `pysbd` to `engine/pyproject.toml`. Add the extra-abbreviation list (e.g. sentence-final `etc`) to `constants.py`, not the step (rule 10).
Done when: a state test builds a `Part`, checks `text == turn.text[start:end]` semantics and that `State.parts` defaults empty; `import pysbd` works in the engine env; extras live in `constants.py` (grep shows no abbreviation literals in the step).

## Task 2 — `segment.parts` step
What it is / what it means: R1, Decisions 1, 2, 7, 8, 9. Splits each volley's clinician turns into numbered parts that tile the text, with exact offsets.
What changes at a high level: New step `segment.parts` (reads turns+volleys, writes parts, no `with` keys). pysbd (`en`, `clean=False`, `char_span=True`) gives sentences; a thin pass splits after `;` and `:` and at `—`, `–`, spaced hyphen (dash stays with the left part), never inside numbers or intra-word hyphens. Whitespace-only parts dropped, kept parts trimmed. turn_no is the 1-based transcript position. If pysbd proves unusable, builder records why under PRD Decisions row 9 and falls back to regex (no silent fallback).
Done when: `tests/steps/test_segment.py` covers: `"Yes. Really? Ok; so: go — now"` gives exactly 6 parts with exact offsets; `"It costs 3.5 dollars"`, `"Dr. Lee said"`, `"wait... what"`, `"10:30 today"` are not split; empty/whitespace fragments dropped; parts tile the turn modulo whitespace; ids identical across two runs and repeats; `Part.text == turn.text[start:end]`.

## Task 3 — Extract `merge_codes` from `rules.apply`
What it is / what it means: R7(b), Decision 10, rule 9. Eval needs the MITI merge rules without importing a step; one copy only.
What changes at a high level: Pull the merge logic (once per code per volley, CR beats SR, one persuasion slot) out of the `rules.apply` step in `steps/score.py` into a single `merge_codes(instances) -> list[Instance]`; the step calls it.
Done when: new unit tests for once-per-code, CR beats SR, one persuasion slot pass; existing score/rules tests pass unchanged; grep shows the merge logic exists once and `rules.apply` calls it.

## Task 4 — Public `build_volleys`, `segment_params`, exports
What it is / what it means: R7(a), (c), Decision 10. Eval must never hardcode volley params or import private `steps.*`.
What changes at a high level: Expose `build_volleys(turns, params) -> list[Volley]` over `RoleTurn`s (keep the existing signature if already clean). Add `segment_params(evaluation) -> SegmentParams` reading `min_other_words`, `min_other_chars`, `break_on` from the evaluation's `segment.volleys` `with:` values. Export `build_volleys`, `merge_codes`, `segment_params` from `public.py` and `onolys_engine/__init__.py`.
Done when: unit tests show all three importable from `onolys_engine`; `segment_params("miti")` equals the values in the miti pipeline YAML (read from YAML in the test, not repeated); a `build_volleys` test over hand-built turns passes.

## Task 5 — Combos table and add-on file lookup
What it is / what it means: R4, Decisions 3, 4, 6. The one table of allowed (segment, coder, add-on) triples; a check only, never a value source.
What changes at a high level: New `combos/` package folder in the wheel with `combos.yaml` (columns `segment`, `coder`, `addon`; rows `volley + llm.code_batches + none`, `volley + llm.oneshot + none`) and a reader that loads the table and resolves an add-on name to a file in that folder. No status/planned rows, no model-kind column, no 0-byte add-on file. Ensure the YAML ships in the wheel.
Done when: tests load the real table (two rows) and a temp table; resolving a temp add-on file returns its text; a missing file raises; a built wheel contains `combos.yaml`.

## Task 6 — Pipeline load check, `Pipeline.combo`
What it is / what it means: R5, Decisions 3, 5. A disallowed pairing must fail at load, not at run.
What changes at a high level: In `load_pipeline` after step/`with` checks, derive segment (`parts` if `segment.parts`, else `volley` if `segment.volleys`), coder (the single `llm.code_batches | llm.oneshot | code.*` step) and add-on (coder's `with.addon`, absent = `none`); check against the table; store result on `Pipeline.combo`. `ConfigError` naming the pair for: coder without segment, `segment.parts` before `segment.volleys`, no matching row (names the triple and the allowed add-ons for that pair), missing add-on file, more than one coder. Pipelines with no coder are not checked. Update the loader docstring (third load check). No planning ids in error text (rule 12).
Done when: load-check tests with a temp table and temp add-on cover the allowed triple (exposes add-on), not-allowed add-on, missing file, unlisted pair, coder without segment, parts before volleys, two coders (each `ConfigError` naming the pair); a pipeline with `segment.parts` + `llm.code_batches` fails naming the pair (no row yet).

## Task 7 — `with.addon` key and add-on prompt injection
What it is / what it means: R6, Decision 3. The pipeline names its add-on; the engine appends its text to the coder prompt only when named.
What changes at a high level: Optional `with.addon` key on `llm.code_batches` and `llm.oneshot`. `Engine._state` puts the resolved add-on text on `RunCtx`; `llm_code._prompt` appends it to the prefix, blank-line separated, hashed like other prompt files, only when an add-on is named. No add-on file ships here; volley wording stays in `code.md`.
Done when: unit tests with a temp table and temp add-on show the prompt gains the add-on text exactly once after a blank line, and the prompt/request hash is unchanged when no add-on is named; `run_info.prompt_hashes` includes the add-on only when named.

## Task 8 — Regression guard: real pipelines and goldens unchanged
What it is / what it means: Acceptance criteria. Proves `miti` output and request hashes did not move and nothing leaks scaffolding.
What changes at a high level: No new feature; fix anything the checks expose. Confirm no fixture or recorded-reply re-key.
Done when: `miti`, `oneshot-single`, `oneshot-split` load via a test; `tests/test_golden.py` and `tests/test_equivalence.py` pass with no fixture diffs (`git diff` on fixtures empty); grep for planning ids (`SP05`) in engine src, YAML and error text is empty; no eval-repo files touched.

## Task 9 — Engine version bump, CHANGELOG, relock
What it is / what it means: R9, Decision 10. Engine/protocol change bumps version in the same PR; needs 01's CHANGELOG file and parser.
What changes at a high level: Rebase on main with 01 merged. Take the next engine version N+1 (rebase again if another engine PR lands first): pyproject `0.(N+1).0`; CHANGELOG `[Engine]` lines "segment.parts step", "combos table + pipeline load check (segment x coder)", "public build_volleys, merge_codes, segment_params". Relock root `uv.lock` (member version and `pysbd`).
Done when: the 01 CHANGELOG parser test passes with newest entry equal to the pyproject minor; `engine_version() == N+1` asserted; `uv lock --check` clean; CI green on the PR.

## Task 10 — After merge: tag the engine version
What it is / what it means: R9 ("tag after merge"); eval pins by SHA, so the tag is navigation only.
What changes at a high level: After merge with green CI, tag the merge commit `engine-v(N+1)` and push.
Done when: `git ls-remote --tags origin engine-v<N+1>` shows the merge sha; main CI on that sha is green.

## Owner-only steps (not tasks)
None for 05b. (OA4 production deploy approval is not triggered: engine-only, no deploy task here.)
