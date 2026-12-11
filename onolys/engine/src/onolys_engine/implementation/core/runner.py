"""Step registry and the loop that runs a pipeline's entries over one `State`.

A step is `fn(state, **with) -> state`, registered by name with `@step`. `reads` and `writes`
are used for one thing only: `parallel` merges back each branch's declared `writes`. Entries:
a step (`use`), `parallel` (branches on shallow copies) and `repeat` (the body once per run on a
fresh run scope). An entry may carry `stage`; progress is reported per stage, which lasts until
the next entry that carries one (or the end).
"""

import asyncio
import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from onolys_engine.implementation.utils.constants import (
    RUN_FAILED_CODE,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_STARTED,
)

from ..llm.errors import LLMError
from ..llm.failure_log import model_stage
from ..scoring.result import ResultWarning, RunResult
from ..utils.errors import AllRunsFailed, InputError, RunAborted, StepFailed
from ..utils.safe_log import log_event
from .request import ProgressCb
from .state import State, fresh_run_slots

_FAILURES = (StepFailed, LLMError)


@dataclass(frozen=True)
class Step:
    """A registered callable and the state dependencies used to wire it into evaluations."""
    name: str
    fn: Callable[..., Any]
    reads: frozenset[str]
    writes: frozenset[str]
    early: bool = False  # also used for preflight, before any model call
    known_roles: bool = False  # early step needs a clinician speaker assignment
    needs: frozenset[str] = frozenset()  # slots an earlier step of the run scope must have written
    segment: str | None = None  # the segment kind this step produces (`volley`, `parts`)
    coder: bool = False  # codes the transcript; a pipeline has at most one
    check_with: Callable[..., None] | None = None  # load check: fn(with_, *, part_mode)
    requires_change_goal: bool = False  # rejects a run without a change goal


STEPS: dict[str, Step] = {}


def step(name: str, reads: set[str] | frozenset[str] = frozenset(),
         writes: set[str] | frozenset[str] = frozenset(), early: bool = False, *,
         known_roles: bool = False,
         needs: set[str] | frozenset[str] = frozenset(), segment: str | None = None,
         coder: bool = False, check_with: Callable[..., None] | None = None,
         requires_change_goal: bool = False):
    """Register `fn(state, **with) -> state` as step `name`.

    Preflight runs `early` steps without a model and skips steps that require `known_roles`
    when no clinician speaker is assigned. The loader checks prior writes to `needs` slots,
    the `segment` and `coder` combination, and options validated by `check_with`."""

    def register(fn):
        STEPS[name] = Step(
            name, fn, frozenset(reads), frozenset(writes), early, known_roles,
            frozenset(needs), segment, coder, check_with, requires_change_goal,
        )
        return fn

    return register


@dataclass
class StepCall:
    """One invocation of a registered operation with its configured arguments."""
    step: Step
    with_: dict[str, Any] = field(default_factory=dict)
    stage: str | None = None


@dataclass
class Parallel:
    """Operations that run together on separate copies and merge their declared outputs."""
    branches: list[StepCall]
    stage: str | None = None


@dataclass
class Repeat:
    """A sequence rerun on fresh per-pass data, with a policy for failed passes."""
    count: str  # name of the request field holding the number of runs
    body: list["Entry"]
    stage: str | None = None
    require_all_runs: bool = False


Entry = StepCall | Parallel | Repeat


def _emit(cb: ProgressCb | None, stage: str, status: str, rid: str) -> None:
    """Call the progress callback; its errors are logged (class name only) and ignored, except
    `RunAborted`, which stops the run."""
    if cb is None:
        return
    try:
        cb(stage, status)
    except RunAborted:
        raise
    except Exception as exc:  # noqa: BLE001 - a callback must never break the run
        log_event("pipeline.progress_cb_error", request_id=rid, stage=stage,
                  stage_status=status, exc_class=type(exc).__name__)


class _Stages:
    """Tracks the open stage: `started` on open, `done` (or `failed`) when the next opens."""

    def __init__(self, cb: ProgressCb | None, state: State):
        self.cb, self.state, self.open_stage = cb, state, None

    def open(self, stage: str) -> None:
        """Finish the previous stage before reporting that the next one has started."""
        self.close()
        self.open_stage = stage
        _emit(self.cb, stage, STATUS_STARTED, self.state.ctx.request_id)

    def close(self, failed: bool = False) -> None:
        """Emit the final status for the current stage, including failures marked by its steps."""
        stage, self.open_stage = self.open_stage, None
        if stage is None:
            return
        bad = failed or stage in self.state.ctx.failed_stages
        _emit(self.cb, stage, STATUS_FAILED if bad else STATUS_DONE, self.state.ctx.request_id)


async def _call(call: StepCall, state: State) -> State:
    """Invoke a registered operation and await its result when needed."""
    token = model_stage.set(call.step.name)
    try:
        out = call.step.fn(state, **call.with_)
        return await out if inspect.isawaitable(out) else out
    finally:
        model_stage.reset(token)


async def _parallel(entry: Parallel, state: State) -> State:
    """Wait for all branches, then merge their writes and warnings in declaration order."""
    branches = [replace(state, warnings=[]) for _ in entry.branches]
    pairs = zip(entry.branches, branches, strict=True)
    # Wait for every branch so none outlives the entry; then raise the first branch's error.
    outs = await asyncio.gather(*(_call(c, b) for c, b in pairs), return_exceptions=True)
    for out in outs:
        if isinstance(out, BaseException):
            raise out
    for call, out in zip(entry.branches, outs, strict=True):  # branch order is the merge order
        for slot in call.step.writes - {"warnings"}:
            setattr(state, slot, getattr(out, slot))
        state.warnings.extend(out.warnings)
    return state


async def _repeat(entry: Repeat, state: State, progress: ProgressCb | None) -> State:
    """Start later passes after the first warms up and collect results in pass order."""
    n = getattr(state.request, entry.count)
    if not isinstance(n, int) or n < 1:
        raise InputError(f"{entry.count} must be at least 1")
    rid = state.ctx.request_id
    events = [asyncio.Event() for _ in range(n)]
    failures: dict[int, BaseException] = {}

    async def one(i: int) -> RunResult | None:
        if i > 0:  # later runs start once run 0's warm-up call has returned
            await events[0].wait()
        run = replace(
            state,
            ctx=replace(state.ctx, warmed=events[i]),
            run_index=i,
            warnings=[],
            **fresh_run_slots(),
        )
        try:
            run = await run_entries(entry.body, run, progress)
            log_event("pipeline.run", request_id=rid, run_index=i, status="ok")
            result = RunResult(run_index=i, instances=run.instances, counts=run.counts,
                             globals=run.scores, summaries=run.summaries, warnings=run.warnings)
            result._tip_proposals = run.tip_proposals
            result._classifier = run.classifier
            return result
        except _FAILURES as exc:
            failures[i] = exc
            log_event("pipeline.run", logging.WARNING, request_id=rid, run_index=i,
                      status="failed", exc_class=type(exc).__name__)
            return None
        finally:
            events[i].set()

    outcomes = await asyncio.gather(*(one(i) for i in range(n)))
    state.runs = [r for r in outcomes if r is not None]
    for i in sorted(failures):  # run order, not completion order
        detail = f"run {i} failed: {type(failures[i]).__name__}"
        state.warnings.append(ResultWarning(code=RUN_FAILED_CODE, detail=detail))
    if entry.require_all_runs and failures:
        raise failures[min(failures)]
    if not state.runs:
        raise AllRunsFailed(f"all {n} run(s) failed") from failures[min(failures)]
    return state


async def run_entries(entries: list[Entry], state: State,
                      progress: ProgressCb | None = None) -> State:
    """Run `entries` in order over `state`; return the final state."""
    stages = _Stages(progress, state)
    try:
        for entry in entries:
            if entry.stage:
                stages.open(entry.stage)
            if isinstance(entry, StepCall):
                state = await _call(entry, state)
            elif isinstance(entry, Parallel):
                state = await _parallel(entry, state)
            else:
                state = await _repeat(entry, state, progress)
        stages.close()
    except BaseException:
        stages.close(failed=True)
        raise
    return state
