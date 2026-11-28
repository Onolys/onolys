"""`aggregate.runs`: combine the surviving runs into one aggregate."""

from onolys_engine.runner import step
from onolys_engine.scoring.aggregate import aggregate
from onolys_engine.state import State


@step("aggregate.runs", reads={"runs"}, writes={"aggregate"})
def runs(state: State) -> State:
    state.aggregate = aggregate(state.runs, state.ctx.protocol.data.get("summaries", []))
    return state
