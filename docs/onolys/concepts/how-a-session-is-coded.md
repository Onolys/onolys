# How a session is coded

Audience: clinicians and contributors.

The saved walking-session fixture has 22 transcript turns. Its change goal is “walk more during the working week,” the selected clinician is speaker `A`, and `coded_span: null` selects the full transcript. On turn `t2`, the engine counts “Is it all right if we spend our time on that?” as Seeking Collaboration. That instance is one of two counted examples of Seeking Collaboration in the saved report. [Transcript](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/transcript.json), [coding result](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/miti_result.json), [report](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json).

## From recording or transcript to report

1. Start with a recording, a supported transcript file or a saved practice interview. Onolys transcribes recordings and asks you to pick the clinician when the transcript needs speaker confirmation. [Transcript format and speaker labels](../reference/transcript-format.md).
2. Enter a change goal and, if useful, a coded portion. With no span, Onolys codes the whole transcript. Recording validation checks the full recording against the 20-minute ingestion limit. It then checks the coded portion before any transcription is paid for: more than 25 minutes is `session_too_long`, and a time span that starts at or after the end of the recording is `invalid_coded_span`. Either one discards the upload and refunds the unit. A time span over 25 minutes is refused earlier, when the session is created. Before any model call, the engine checks the chosen transcript portion again against the 25-minute limit when timestamps exist. [Error codes](../reference/error-codes.md)
3. The production `miti` evaluation assigns roles, selects the coded portion and groups clinician turns into volleys. It proposes behavior codes and global ratings in parallel, reviews Simple and Complex Reflections, then applies the protocol rules and computes the scores.
4. The engine builds a report with counts, four global ratings, summary scores and supporting transcript evidence. It checks proposed tips against the transcript before including them.

In the walking fixture, the report counts six Questions, two Simple Reflections and four Complex Reflections. That gives a reflection-to-question ratio of `(2 + 4) / 6 = 1.0`. Its three tips cite turns `t11`, `t8` and `t13`.

## Who decides what

| Decision | Who decides |
|---|---|
| Change goal, clinician identity when requested, and any coded portion | You supply or confirm these inputs. The code validates them before using them. |
| Candidate codes and global ratings | The model proposes codes, ratings and evidence. The [reflection judge](reflection-judge.md) can revise the two reflection labels. |
| Evidence and counted instances | The engine locates model quotes in the saved transcript and applies the protocol's counting rules and global caps. |
| Summary scores | The engine computes them from the counted codes and ratings with the protocol formulas. |
| Tips and report text | The model proposes tips with evidence. The engine keeps proposals that pass the quote and content checks and assembles the report. |

A transcript **turn** is one speaker's entry. A clinician **volley** can contain several turns, with boundaries set by the engine's grouping and split rules. An **instance** is a located code on a particular utterance. A single turn can support more than one instance. See the [production pipeline](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/pipeline.yaml) and the [mission limits](../../mission.md).
