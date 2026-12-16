# How dataset labels shape a comparison

Audience: eval users and dataset contributors.

Choose `annomi` to compare Questions, Simple Reflections, Complex Reflections and Giving Information. Its converter maps those four annotations to MITI counts and clinician lines. The source has no MITI global ratings, so **Globals exact** shows n/a for these interviews.

| Dataset | Source and adaptation | What the reference can test |
|---|---|---|
| [`casaa-miti421-video2013`](../../../eval/datasets/casaa-miti421-video2013/manifest.yaml) | CASAA 2013 training videos with paired coded and uncoded transcript PDFs. The PDF converter reads the printed codes and ratings with session-specific corrections. | All ten MITI 4.2.1 behavior counts, four globals and coded lines. |
| [`casaa-miti-practice`](../../../eval/datasets/casaa-miti-practice/manifest.yaml) | CASAA MITI 4 coding-training role-plays. The converter uses transcript PDFs and their per-session overrides. The source documents do not specify a minor version. | Ten counts, four globals and coded lines under the source's MITI 4 coding. |
| [`annomi`](../../../eval/datasets/annomi/mapping.yaml) | Expert-annotated MI demonstrations. The converter maps therapist questions, reflections and information. | The four mapped counts and lines. It also preserves the source's high/low quality label. |
| [`annosum-mi`](../../../eval/datasets/annosum-mi/mapping.yaml) | AnnoMI sessions with expert ratings. The converter keeps the main-behavior Question label and expert empathy rating. | Question count and lines, plus Empathy. The remaining MITI labels are unavailable. |
| [`automisc-human`](../../../eval/datasets/automisc-human/mapping.yaml) | Human MISC 2.5 annotations for an HLQC subset and smoking-cessation chats. The converter reads manual annotations. | Nine mapped counts and lines, excluding Seeking Collaboration. No globals are supplied. |
| [`mi-tags-sample`](../../../eval/datasets/mi-tags-sample/mapping.yaml) | Two complete public MITI 4.2 sample sessions. The converter reads therapist tags and global scores. | Seven labeled counts and lines plus four globals. The sample mapping leaves Persuade with Permission, Seeking Collaboration and Emphasizing Autonomy unlabeled. |
| [`welivita-mi`](../../../eval/datasets/welivita-mi/mapping.yaml) | Forum dialogues with human-labeled helper sentences mapped to MITI. | Nine mapped counts and lines, excluding Seeking Collaboration. Forum threads supply no globals. |
| [`hlqc`](../../../eval/datasets/hlqc/mapping.yaml) | Caption transcripts with high/low counseling quality labels. | **Session view** can display the quality label. MITI count, line and global agreement are unavailable. |
| [`phac-en`](../../../eval/datasets/phac-en/mapping.yaml) | English primary-care MI teaching scenarios converted from transcript pages. | Transcript-only runs and operational measures. No human labels are supplied. |

A **gold** file carries the human reference associated with a transcript and coded span. An explicit zero means the coder counted no instances of a labeled behavior. A missing or null count means the coder's value is unavailable. For line agreement, an explicit empty label set means that an aligned clinician turn has no coded behavior.

A **label scheme** describes what the source annotated. A **mapping** identifies which labels can be compared to MITI. Check the manifest's `overlaps_with` entries before treating rows from different sources as independent interviews. For storage, publication and source-format rules, see the [dataset reference](../reference/eval-datasets.md).
