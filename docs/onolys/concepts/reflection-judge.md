# How Onolys reviews reflection labels

Audience: clinicians and contributors.

In the saved reflection test, the code pass marks “You want to walk and mornings get in the way.” as Simple Reflection. The review changes it to Complex Reflection. The quote stays in the same turn, and the Giving Information instance on that turn keeps its original code. [Recorded test case](../../../onolys/engine/tests/implementation/steps/code/test_llm_reflections.py#L57-L65).

The production `miti` pipeline runs a focused model review after its initial coding and global rating steps. For each located reflection, it sends the exact quote, the whole clinician turn, up to two preceding non-clinician turns and the next non-clinician reply when available. The prompt asks the model to identify complex-reflection markers, then label the item Simple or Complex.

| Decision | Who decides |
|---|---|
| Which utterances enter the review | The engine selects already located Simple and Complex Reflection instances from the coding pass. |
| Which reflection label fits | The review model supplies its markers and chooses Simple or Complex. |
| What changes on the instance | The engine can switch the reflection label and replace the rationale. The quote, turn and unrelated codes remain attached to their existing instances. |
| What happens when output is incomplete | An omitted item keeps its original code and adds `reflection_judgment_missing`. Invalid structured output gets one retry. A second invalid response fails that run. |

This review runs only in the production `miti` evaluation. The other shipped pipelines also have a reflection-based segmentation step. That step uses the codes already present to split volleys. [Reflection review implementation](../../../onolys/engine/src/onolys_engine/implementation/steps/code/llm_reflections.py), [pipeline definitions](../../../onolys/engine/src/onolys_engine/config/evaluations/), [volley split](../../../onolys/engine/src/onolys_engine/implementation/steps/segment/segment.py#L133).
