"""Validate the output of evaluation adapters that do not validate their own.

`RealEvaluation` declares ``validates_output`` on its class because the engine validates against
its own schema. Other adapters (including custom test fakes) are checked here against the MITI
report schema, keeping one validation per API evaluation.
"""

from onolys_engine import OutputInvalid, validate_output

from onolys_api.engines import miti_engine

from .base import EvaluationOutput


async def evaluate_validated(evaluation, ctx, transcript, speaker_map, params, progress_cb=None):
    # This is a trusted Python adapter declaration, never a field in returned data.
    if getattr(type(evaluation), "validates_output", False):
        return await evaluation.run(ctx, transcript, speaker_map, params, progress_cb)
    out = await evaluation.run(ctx, transcript, speaker_map, params, progress_cb)
    issues = validate_output(out.report, miti_engine().output_schema())
    if issues:
        raise OutputInvalid(1, issues)
    run_info = dict(out.run_info or out.report.get("run_info", {}))
    return EvaluationOutput(
        report=out.report, artifacts=out.artifacts or {},
        run_info={**run_info, "validation": {"attempts": 1}},
    )
