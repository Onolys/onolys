# Your rating and the change goal

Audience: clinicians and contributors.

For the walking example, enter “walk more during the working week” in **Change goal** on **New session**. Start the session, then confirm the clinician if Onolys asks. The saved example uses speaker `A` and leaves the coded portion blank. The report uses the goal and clinician selection when coding the transcript. [Walking report](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/fixtures/evaluation/report_no_rating.json).

The web app offers a change-goal field and speaker confirmation. The API also accepts a clinician rating card. The web app uses that API to save the goal as a final `no_rating` revision with no clinician scores. The coding run uses the saved goal, transcript, roles and coded portion. A clinician's ratings stay stored separately from the model's coding.

| Input | What it does |
|---|---|
| Change goal | Gives the run the behavior the session aims to change. A goal is required for coding. |
| Coded portion | Selects the part of the transcript to code. It is a session input. |
| Clinician rating card | Stores optional clinician judgments for clients that use the rating API. |

## Recover a practice interview goal

The practice interview tries to save its scenario's goal when the interview ends. If that save fails or the goal is missing, use **Change goal** on the session page and select **Continue**. If prefill fails, enter the goal manually. The form closes after the goal is final or a run starts. [Rating API](../reference/public-api.md), [coding workflow](how-a-session-is-coded.md).
