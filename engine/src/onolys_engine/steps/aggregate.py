"""`aggregate.runs`: combine the surviving runs into one aggregate."""

from onolys_engine.runner import step
from onolys_engine.scoring.aggregate import aggregate
from onolys_engine.state import State


@step("aggregate.runs", reads={"runs"}, writes={"aggregate", "tip_proposals"})
def runs(state: State) -> State:
    state.aggregate = aggregate(state.runs, state.ctx.protocol.data.get("summaries", []))
    run = next(r for r in state.runs if r.run_index == state.aggregate.representative_run)
    state.tip_proposals = run._tip_proposals
    return state
