# How eval calculates metrics

Audience: eval users and contributors.

## Worked example

In the saved synthetic [`counts_golden`](../../../eval/fixtures/compare/counts_golden.json) case, item `syn-01` has 10 human-labeled Questions. The `miti` reports for `claude/synthetic-large/low` give 8, 10 and 12. Compute the repeat misses before averaging.

| Repeat | Human | Model | Absolute miss |
|---|---:|---:|---:|
| 1 | 10 | 8 | 2 |
| 2 | 10 | 10 | 0 |
| 3 | 10 | 12 | 2 |

Mean Question miss is `(2 + 0 + 2) / 3 = 1.333…`. The signed bias is `(-2 + 0 + 2) / 3 = 0`. Because the other labeled counts match, total count error for this one-session extraction is also 1.333… with `n = 1` and three repeats. The [agreement code](../../../eval/core/src/onolys_eval/metrics/agreement.py) reproduces those values from the saved gold and reports.

## Counts, globals and summary values

A paired session has a usable result for every selected run and the labels needed for the metric. Compare reports how many sessions qualified. With partial reference coverage, the count-error total uses only behavior categories labeled across the labeled sessions. An undefined ratio stays unavailable.

| Metric | Computation |
|---|---|
| Count error | For each session, sum absolute count differences over the shared labeled codes, then average over repeats and give each paired session equal weight. The verdict lists the lowest count error, including ties. |
| Item miss | Average each item's absolute difference over repeats, then over the sessions paired on that item. The heatmap includes counts, globals and the two ratios. |
| Globals exact | Share of comparisons where the repeat's global rating equals the human's, averaged within each session before averaging across sessions. |
| Global ratings | Each repeat's saved 1–5 rating for Cultivating Change Talk, Softening Sustain Talk, Partnership and Empathy. The row also includes the repeat mean and any human value. |
| Level agreement | For a summary with MITI reference levels, compare the repeat's level with the human's. Average the matching share within the session first. |
| Count error by interview | Average the sum of absolute count differences using that interview's own labeled codes. |
| Error against length | Plot each interview's count error against the turn and word counts in its saved coded portion. |

Summary values use the same [MITI formulas](../../../onolys/engine/src/onolys_engine/config/protocols/miti-4.2.1/protocol.yaml) for the human and engine data.

| Summary | Formula |
|---|---|
| Technical | Mean of Cultivating Change Talk and Softening Sustain Talk |
| Relational | Mean of Partnership and Empathy |
| Complex reflection share | Complex Reflections ÷ all Simple and Complex Reflections |
| Reflection-to-Question ratio | All Simple and Complex Reflections ÷ Questions |
| Total MI-Adherent | Seeking Collaboration + Affirm + Emphasizing Autonomy |
| Total MI Non-Adherent | Confront + Persuade |

## Lines and slots

A **line** is an aligned clinician turn with a human label row in the coded portion. Mask labels unavailable in the dataset. MITI, MITI Parts and Jev support line and slot scoring. The two oneshot evaluations provide count and global results with no line-level agreement score.

| Metric | Computation |
|---|---|
| Line accuracy | Exact code-set matches ÷ aligned clinician turns. Several labeled codes can occur on one turn. |
| Line macro F1 and per-code detail | For each labeled code, precision is matched predictions ÷ predictions and recall is matched labels ÷ human labels. F1 is `2 × TP / (2 × TP + FP + FN)`, where TP is a matched code, FP an extra code and FN a missed code. Macro F1 averages the defined per-code F1 values. |
| Confusion | Count the human–predicted label pairs. The matrix uses single labels and the empty label set. Multi-code turns are counted separately. |
| Slot accuracy | Use fixed clinician volleys, or groups of turns. Apply the same volley merge rules to human and model labels, then count the share of volleys with identical code sets. Volleys with incomplete human coverage are skipped. |
| Slot macro F1 and per-code detail | Score presence of a code in the same fixed volley. Apply the F1 formula to the matched, extra and missed slots, then average the defined scores. |
| Rationale count | Count saved instances in usable runs from evaluations that support rationale output. Inspect individual snippets in Compare. |

Line and slot scores average repeats within sessions and weight sessions equally. See [line calculations](../../../eval/core/src/onolys_eval/metrics/lines.py), [slot calculations](../../../eval/core/src/onolys_eval/metrics/slots.py) and [report metrics](../../../eval/core/src/onolys_eval/metrics/report_metrics.py).

## Clinician detection

A **clinician detection** run asks which speaker is the clinician once per session and repeat. The model sees up to ten opening turns from the two known speakers with the most words, labeled A and B in order of first appearance. Real speaker labels and roles stay hidden. Code maps the answer back to a speaker and compares it with the session's confirmed clinician. A session with fewer than two known speakers fails and shows n/a. Compare uses runs of the same task.

| Metric | Computation |
|---|---|
| Clinician detection accuracy | Per session, the share of scored repeats that picked the right speaker. Then average over sessions with equal weight. Only completed repeats with a saved verdict enter the calculation. Sessions without scored repeats show n/a and are excluded from the average. |
| Per-session detection | A repeat that picks the confirmed clinician shows `clinician`. A repeat that picks the other speaker shows `client`. Repeats with no saved verdict are omitted. |
| Detection cost | Mean USD per repeat in each session and total USD per run in the leaderboard. Includes usage recorded during retries and usage from units that failed or were cancelled. Only repeats with recorded usage enter the cost calculation. The estimate shows n/a when no usage was recorded or any recorded usage is unpriced. |

See [detection calculations](../../../eval/core/src/onolys_eval/metrics/detection.py) and the [detection report layout](../../../eval/backend/src/onolys_eval_backend/reports/detection.yaml).

## Reliability and operations

| Metric | Computation |
|---|---|
| Repeat agreement | For each eligible global rating or aligned line with two or more successful repeats, check whether all repeats give exactly the same value or code set. Report the share that agrees. |
| Time | Mean elapsed time across final done and failed units with both timestamps. The time row also reports retried units. |
| Failures | Count final failed units by error code and final outputs that cannot be read as reports. |
| Estimated cost | Show the total and mean per final done or failed unit with usage. Use provider-reported cost when available, otherwise bundled model prices. An unpriced unit leaves the aggregate unavailable. |
| Cost frontier | Plot cost against count error. A point is dominated when another eligible point is no worse on either measure and better on at least one. |
| Human baseline | Unavailable for the current comparison. It needs a second human coder. |

Agreement against the human and agreement across model repeats measure different things. A model can make the same error on every repeat. See [reliability calculations](../../../eval/core/src/onolys_eval/metrics/reliability.py) and [operational calculations](../../../eval/core/src/onolys_eval/metrics/operations.py).
