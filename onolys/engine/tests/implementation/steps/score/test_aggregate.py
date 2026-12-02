import pytest
from helpers.demo import make_state

from onolys_engine.implementation.scoring.result import RunResult
from onolys_engine.implementation.steps.score.aggregate import runs

pytestmark = pytest.mark.unit


def test_aggregate_step_combines_the_surviving_runs(tmp_path):
    state = make_state(tmp_path)
    state.runs = [
        RunResult(run_index=i, instances=[], counts={"a": n}, globals={}, summaries={}, warnings=[])
        for i, n in ((0, 1), (2, 3))  # run 1 failed and is not here
    ]
    agg = runs(state).aggregate
    assert agg.counts["a"].values == [1.0, 3.0] and agg.counts["a"].mean == 2.0
    assert agg.representative_run in (0, 2)
