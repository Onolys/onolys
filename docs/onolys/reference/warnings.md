# Report warnings

**Audience:** clinicians and contributors.

A report can show an unknown-speaker caveat with the number of affected utterances. Those utterances were treated as coming from someone other than the clinician. A language caveat tells readers when coding uses a language outside the validated set. Read these notices in Notes alongside the report’s method and limits. [Warning display](../../../onolys/web/src/features/report/reportText.ts)

| Warning | What it means |
| --- | --- |
| `short_session` | The timed coded portion is shorter than ten minutes, which makes global ratings harder to judge. |
| `quote_not_found`, `overlap` | Evidence could not be located or a repeated coded span overlapped another one. |
| `insufficient_evidence`, `capped` | Available evidence was thin or a protocol cap limited a global rating. |
| `unknown_speaker`, `language_not_validated` | Speaker or language evidence has a limitation worth considering. |
| `reflection_judgment_missing` | The reflection review skipped some items. Their original codes remained. |
| `fewer_tips`, `tips_failed` | The report contains fewer tips than usual or the tips stage could not produce them. |
| `reason_withheld_tone` | A written reason was withheld. The underlying located evidence can still be shown. |

Internal results can carry additional codes. The public report uses fixed caveats and only structured affected-turn counts where available. Notes can also explain how many coded instances could not be placed in the loaded transcript. [Engine warning codes](../../../onolys/engine/src/onolys_engine/implementation/utils/constants.py) · [Report warning model](../../../onolys/engine/src/onolys_engine/implementation/report/base.py)

An input rejection is an error. `audio_too_long` applies to the entire recording before coding, while `session_too_long` applies to the coded portion. [Mission and limits](../../mission.md)
