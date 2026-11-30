---
name: miti-prompt-iteration
description: MUST be used for any change to how the MITI engine codes or rates sessions - prompts (evaluations/*/prompts), protocol text (protocols/miti-4.2.1 definitions, instructions, few-shot), the miti pipeline YAML, or engine steps that call the model - and for hill-climbing accuracy against human-coded eval data. Enforces manual-anchored changes, no case-specific rules, user-approved run budgets, measuring exactly what ships, one local HTML report per iteration, and keeping docs/implementation/miti-architecture.html current. Triggers include "change the prompt", "update the architecture", "add a step", "iterate on the prompt", "hill climb", "improve MITI accuracy", "fix the confusion matrix".
---

# MITI prompt and architecture iteration

Change how `engine/` codes MITI without drifting from the MITI 4.2.1 manual, without overfitting to
the eval sessions, and with every gain measured on exactly what ships.

## Hard rules

1. **The manual is the spec.** MITI 4.2.1, CASAA, revised June 2015
   (<https://casaa.unm.edu/assets/docs/miti4_21.pdf>; `miti4_2.pdf` serves the same file). Every
   change cites a page and quotes the passage it implements; check quotes against the manual text
   (watch for PDF page footers splitting sentences). A change without a manual basis is an
   *engineering* change: label it and get the user's sign-off.
2. **No case-specific instructions.** Never tell the model what to do for particular words, topics,
   phrases or speakers seen in eval sessions. Change definitions, decision rules, context, structure.
3. **Examples come from the manual or are freshly written.** Never copy eval transcript text into
   prompts, fixtures or committed files (the repo is public).
4. **Every live run needs explicit user approval**, stating the number of runs and the dollar cap.
   Use a new ledger file per approval (`--ledger`, `--budget`, `--max-runs` are required). Never edit
   or reset a ledger. A run counts from the moment it starts.
5. **One change per measured run.** Bundled changes cannot be attributed. (Six client turns plus an
   extra manual quote, changed together, cost 0.028 F1 and neither cause could be identified.)
6. **Measure what ships.** Evaluate the engine's own step or pipeline, not a look-alike script. A
   step built "the same" as the measured script differed in two details and scored worse.
7. **Stop when it stops improving.** If no approved run beats the baseline on the primary metric
   within the guards, report and keep the baseline.
8. **Follow the manual where the human coder departs from it.** Example: "What do you make of this
   information?" is Seeking Collaboration in the manual (p. 27) even when a coder wrote Question.
   Report such lines as manual-vs-coder disagreements; do not tune toward the coder.

## Evaluation design

- **Data:** CASAA sets with line-level human gold (`casaa-miti-practice`, 12 sessions;
  `casaa-miti421-video2013`, 8). Transcripts and gold in `~/.cache/onolys-eval/<dataset>/<session>/`
  (outside git); session metadata in `datasets/<dataset>.yaml` here.
- **Primary metric:** line-level micro-F1 over all codes (`scripts/score_lines.py`), plus per-code
  P/R/F1 and error buckets (`human->engine`, `->none(left uncoded)`, `->none(volley rule removed it)`).
- **Significance:** `scripts/paired_bootstrap.py` (paired, resampling whole sessions). A 3-session
  held-out set has a ±0.06 interval: treat it as a sanity check, decide on the pooled paired result.
- **Noise:** single code-pass runs move micro-F1 by up to 0.04 and buckets by ±10 lines. Prefer
  designs that hold the code pass fixed (see "Cheapest measurement").

## Cheapest measurement first

1. **Free:** re-score saved runs; apply deterministic changes offline; `--dry-run` with a fake client.
   A dry run that only confirms labels must reproduce the baseline score exactly before any spend.
2. **Step-only pass** (cents): run the changed step on a saved code-pass run
   (`scripts/judge_step_offline.py` runs the engine's `llm.judge_reflections` on saved instances).
   Holds the code pass fixed, so the difference is the step alone.
3. **Code-pass run** (about $0.75–1.30 for 12 sessions on Sonnet 5.5): `scripts/run_code_pass.py`
   runs the miti pipeline's own coding steps. Use for changes to the code prompt or protocol coding
   text. Changes to globals or tips need a full-engine run.

## Procedure

1. Baseline: reuse saved artifacts for the same engine commit and model settings, or ask for a run.
2. Bucket the errors and read example lines for the largest buckets.
3. Find the manual basis; check context (does the model see what a human coder hears: client turns
   around the utterance, the change goal, facilitative client input?).
4. Make one change. Keep MITI text single-sourced in `protocols/miti-4.2.1/` (coding rule 11).
5. Verify offline (dry run reproduces baseline), then run the approved measurement.
6. Score, bootstrap, decide; record in the report.

## Shipping a change (checklist)

- Engine rules: `docs/rules/coding-rules.md`, `core-rules.md`; run focused tests locally, full
  suites in CI (`infra-rules.md` rule 2).
- **Version** (core rule 1): `engine/pyproject.toml` minor, `## engine-vN` in
  `engine/src/onolys_engine/CHANGELOG.md` with `[Engine]`/`[Protocol]` lines, `uv.lock` relock,
  `tests/test_changelog.py`. Rebase first: main may have taken the next version.
- **New model call:** response model in `steps/replies.py`; step in `steps/` registered in
  `steps/__init__.py` and listed in the pipeline YAML; constants in `constants.py`; tests mirroring
  the step; `tools/regen_goldens.py` reply kind; `tests/helpers/equivalence.py` kind and a deliberate
  equivalence rebaseline (record the new request; replies that confirm existing outputs keep every
  report identical); **`fixtures.py` `fixture_reply`** must answer the new response model (stub runs
  in engine, api and web e2e fail otherwise); api acceptance tests pin the set of call kinds; miti
  `test_run.py` pins calls per run.
- **Prompt text change:** re-key goldens (`regen_goldens.py`, also `--evaluation oneshot-single` /
  `oneshot-split` when shared instructions change) and rebaseline equivalence payloads for the
  intended text only, keeping each fixture file's original formatting and LF endings.
- **Eval site:** after merge, bump both `rev` pins in `Onolys/onolys-eval` `pyproject.toml` to the
  merge commit and relock its `uv.lock` (its core rule 1), in an eval-repo PR.
- **Architecture page:** update `docs/implementation/miti-architecture.html` in the same PR
  (pipeline map, prompts and rules by file, measured results, no dataset text).

## Report: one local HTML per iteration

Write `docs/agent_files/<branch>-<timestamp>/miti-iteration.html` from `report_template.html`. Keep
it out of git if it quotes session text (add the folder to `.git/info/exclude`). Sections:

1. **TL;DR:** decision, spend, best version.
2. **Experiments:** one row per measured version: what changed, P / R / F1, the paired difference
   with its session-bootstrap interval, cost, kept or dropped.
3. **Per-code P/R/F1** and **top error buckets** before and after.
4. **Examples** from the measured version: fixed, broken, still wrong (client before, utterance,
   client after, human code, engine code, the model's reason), spread across sessions.
5. **Changes, flagged:** type (prompt / protocol / context / architecture / config), manual
   citation, overfitting risk.
6. **Expected improvement** for what ships, with the interval and its caveats.
7. **Architecture:** a pipeline map with the new or changed steps marked.
8. **Costs and ledgers; next steps** (each needing approval states runs and cap).

## Overfitting checklist (answer for every change)

- Could it be stated without referring to any eval session? It must be.
- Does it quote the manual, checked against the text?
- Does the pooled paired result hold across sessions (count better / worse / equal)?
- Did one error type trade for another (precision vs recall, CR→SR vs SR→CR)?
- Is the gain larger than noise?
