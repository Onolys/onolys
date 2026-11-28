from onolys_engine.models.engine import EngineResult, RunInfo, RunUsage


def test_result_preserves_artifacts_and_engine_specific_run_info():
    artifacts = object()
    usage = RunUsage(input_tokens=4, output_tokens=5, calls=1, cache_read_tokens=2)
    info = RunInfo(usage=usage, engine="stub", provenance={"version": "1"})
    result = EngineResult(output={"ok": True}, artifacts=artifacts, run_info=info)
    assert result.artifacts is artifacts
    assert result.run_info.model_dump()["provenance"] == {"version": "1"}
    assert result.run_info.usage.cost_usd is None
    assert result.run_info.usage.model_dump()["cache_read_tokens"] == 2
    assert RunInfo().usage is None
    assert EngineResult(output={}, run_info=RunInfo()).artifacts is None
