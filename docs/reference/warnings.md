# Warnings

Warning codes on a MITI result and report. A warning never blocks the report; the session still ends `report_ready`. Messages are fixed templates and never contain transcript text. Sources: `onolys/engine/src/onolys_engine/constants.py` (`RESULT_WARNING_CODES`, `REPORT_WARNING_CODES`), `scoring/result.py` and `report/base.py`, which own the code lists and warning shapes. The report carries the code, the item identifier where applicable, and an affected-turn count for the unknown-speaker caveat. Raw warning details are kept out of the report.

**Audience:** users.

## Engine warnings (result and report)

| Code | Emitted when |
|---|---|
| `short_session` | The coded portion has timestamps and covers less than 10 minutes. |
| `quote_not_found` | A quote a model returned could not be found in the transcript, so that evidence line or code was dropped. |
| `overlap` | A coded utterance repeats text already coded earlier in the same volley. |
| `insufficient_evidence` | A global rating had fewer located quotes than required; it was reset to the scale default. |
| `capped` | A MITI cap lowered a global score (`source: capped`; the raw score is kept). |
| `unknown_speaker` | One or more transcript utterances had an unknown speaker and were treated as coming from someone other than the clinician. |
| `language_not_validated` | Any evaluation runs with a language code outside the `en` prefix. |
| `run_failed` | One of several runs failed and was excluded from the result. |
| `reflection_judgment_missing` | The reflection review omitted one or more items. Their original codes and reasons are kept. |
| `text_truncated` | A model-written reason or an evidence list was shortened to fit the report limits. |

## Report-only warnings

| Code | Emitted when |
|---|---|
| `tips_failed` | The tips provider had a transient failure or the bad-output retry ended with no parsed proposals. The report publishes with no tips. |
| `fewer_tips` | Fewer than three valid tips were produced. |
| `reason_withheld_tone` | A model-written reason for an item failed the tone check and was withheld; the evidence lines are kept (`item_id` set). |

Packs (the MITI definition) may add codes of the form `[a-z][a-z0-9_]*`. A missing change goal or too few clinician or client turns stops a production run with `invalid_parameters`. Exceeding the [coded-portion limits](../mission.md#what-it-does) stops the run with `session_too_long`. An uploaded recording over 20 minutes fails validation with `audio_too_long` before coding. The recording limit comes from `max_audio_s` in the [speech-to-text provider configuration](../../onolys/infra/stt_providers.yaml).

The web report's Notes also state how many coded instances could not be placed in the loaded transcript because their turn or span was invalid. The behaviour table still shows the counts from the report.
