"""Runner behaviour on toy pipelines: parallel merge, repeat scope and exclusion, stages."""

import asyncio

import pytest

from onolys_engine.implementation.core.loader import _entries
from onolys_engine.implementation.core.request import RunRequest
from onolys_engine.implementation.core.runner import run_entries, step
from onolys_engine.implementation.core.state import RunCtx, State
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.llm.errors import LLMError
from onolys_engine.implementation.scoring.result import Classifier, ResultWarning
from onolys_engine.implementation.utils.errors import (
    AllRunsFailed,
    InputError,
    RunAborted,
    StepFailed,
)

TRANSCRIPT = Transcript.model_validate({"turns": [{"id": "t1", "speaker": "a", "text": "hi"}]})


def new_state(**request) -> State:
    return State(request=RunRequest(transcript=TRANSCRIPT, **request), transcript=TRANSCRIPT,
                 ctx=RunCtx(request_id="r1"))


@step("toy.set_counts", reads=set(), writes={"counts"})
def set_counts(state, value):
    state.counts = {"v": value}
    return state


@step("toy.slow_summaries", writes={"summaries"})
async def slow_summaries(state, delay):
    await asyncio.sleep(delay)
    state.summaries = {"slow": delay}
    state.warnings.append(ResultWarning(code="slow"))
    return state


@step("toy.fast_summaries", writes={"summaries"})
def fast_summaries(state):
    state.summaries = {"fast": 1}
    state.warnings.append(ResultWarning(code="fast"))
    return state


@step("toy.stray", writes=set())
def stray(state):
    state.counts = {"leak": 1}  # not declared in writes, so a parallel merge drops it
    return state


@step("toy.run_probe", writes={"counts", "classifier"})
def run_probe(state):
    state.counts = {**state.counts, "seen": state.run_index}
    if state.run_index == 1:
        state.classifier = Classifier(parts=[], globals={})
    return state


@step("toy.fail_on_run_1")
def fail_on_run_1(state):
    if state.run_index == 1:
        raise StepFailed("boom")
    return state


@step("toy.llm_fail_always")
def llm_fail_always(state):
    raise LLMError("provider down")


@step("toy.raise_step", writes={"counts"})
def raise_step(state, which):
    raise StepFailed(which)


@step("toy.late_writer", writes={"summaries"})
async def late_writer(state, delay):
    await asyncio.sleep(delay)
    done.append("late")
    return state


done: list = []


@step("toy.warm")
async def warm(state):
    log.append(("warm_start", state.run_index))
    await asyncio.sleep(0.01)
    log.append(("warm_done", state.run_index))
    state.ctx.mark_warm()
    await asyncio.sleep(0.01)
    return state


log: list = []


async def test_parallel_merges_declared_writes_in_branch_order():
    entries = _entries([{"parallel": [
        {"use": "toy.slow_summaries", "with": {"delay": 0.02}},
        {"use": "toy.fast_summaries"},
    ]}])
    state = await run_entries(entries, new_state())
    # the later branch wins the shared slot even though it finished first
    assert state.summaries == {"fast": 1}
    # warnings are append-only, in branch order
    assert [w.code for w in state.warnings] == ["slow", "fast"]


async def test_parallel_failure_waits_for_the_other_branch_and_reports_the_first_branch():
    done.clear()
    entries = _entries([{"parallel": [
        {"use": "toy.raise_step", "with": {"which": "first"}},
        {"use": "toy.late_writer", "with": {"delay": 0.05}},
    ]}])
    with pytest.raises(StepFailed, match="first"):
        await run_entries(entries, new_state())
    assert done == ["late"]  # the other branch finished before the error left the entry


async def test_parallel_both_failing_reports_the_first_branch_without_stray_tasks():
    entries = _entries([{"parallel": [
        {"use": "toy.raise_step", "with": {"which": "first"}},
        {"use": "toy.raise_step", "with": {"which": "second"}},
    ]}])
    with pytest.raises(StepFailed, match="first"):
        await run_entries(entries, new_state())
    assert [t for t in asyncio.all_tasks() if t is not asyncio.current_task()] == []


async def test_parallel_ignores_undeclared_writes():
    entries = _entries([{"parallel": [{"use": "toy.stray"}, {"use": "toy.fast_summaries"}]}])
    state = await run_entries(entries, new_state())
    assert state.counts == {}


async def test_repeat_gives_each_run_a_fresh_scope_and_collects_results():
    entries = _entries([
        {"use": "toy.set_counts", "with": {"value": 9}},
        {"repeat": "n_runs", "steps": [{"use": "toy.run_probe"}]},
    ])
    initial = new_state(n_runs=3)
    initial.classifier = Classifier(parts=[], globals={})
    state = await run_entries(entries, initial)
    assert [r.run_index for r in state.runs] == [0, 1, 2]
    assert [r._classifier for r in state.runs] == [None, Classifier(parts=[], globals={}), None]
    assert all("classifier" not in r.model_dump() for r in state.runs)
    # run scope starts empty: the pre-repeat counts are not visible inside a run
    assert [r.counts for r in state.runs] == [{"seen": 0}, {"seen": 1}, {"seen": 2}]
    assert state.counts == {"v": 9}


async def test_repeat_excludes_failed_run_with_warning():
    entries = _entries([{"repeat": "n_runs", "steps": [{"use": "toy.fail_on_run_1"}]}])
    state = await run_entries(entries, new_state(n_runs=3))
    assert [r.run_index for r in state.runs] == [0, 2]
    assert [(w.code, w.detail) for w in state.warnings] == [
        ("run_failed", "run 1 failed: StepFailed")
    ]


async def test_repeat_raises_all_runs_failed_when_none_survive():
    entries = _entries([{"repeat": "n_runs", "steps": [{"use": "toy.llm_fail_always"}]}])
    with pytest.raises(AllRunsFailed) as info:
        await run_entries(entries, new_state(n_runs=2))
    assert isinstance(info.value.__cause__, LLMError)
    assert info.value.code == "run_failed"


async def test_repeat_rejects_zero_runs():
    entries = _entries([{"repeat": "n_runs", "steps": [{"use": "toy.run_probe"}]}])
    with pytest.raises(InputError):
        await run_entries(entries, new_state(n_runs=0))


async def test_later_runs_start_after_run_zero_warms_up():
    log.clear()
    entries = _entries([{"repeat": "n_runs", "steps": [{"use": "toy.warm"}]}])
    await run_entries(entries, new_state(n_runs=3))
    assert log.index(("warm_done", 0)) < log.index(("warm_start", 1))
    assert log.index(("warm_done", 0)) < log.index(("warm_start", 2))


async def test_stage_spans_until_next_stage_and_reports_each():
    events = []
    entries = _entries([
        {"use": "toy.fast_summaries", "stage": "code"},
        {"use": "toy.set_counts", "with": {"value": 1}},
        {"use": "toy.set_counts", "with": {"value": 2}, "stage": "tips"},
    ])
    await run_entries(entries, new_state(), lambda s, st: events.append((s, st)))
    assert events == [("code", "started"), ("code", "done"),
                      ("tips", "started"), ("tips", "done")]


async def test_failed_stage_is_reported_when_a_step_raises():
    events = []
    entries = _entries([{"use": "toy.llm_fail_always", "stage": "code"}])
    with pytest.raises(LLMError):
        await run_entries(entries, new_state(), lambda s, st: events.append((s, st)))
    assert events == [("code", "started"), ("code", "failed")]


async def test_step_can_mark_its_stage_failed_without_raising():
    @step("toy.degrade")
    def degrade(state):
        state.ctx.failed_stages.add("tips")
        return state

    events = []
    await run_entries(_entries([{"use": "toy.degrade", "stage": "tips"}]), new_state(),
                      lambda s, st: events.append((s, st)))
    assert events == [("tips", "started"), ("tips", "failed")]


async def test_progress_callback_errors_are_ignored_but_abort_propagates():
    def broken(stage, status):
        raise ValueError("cb bug")

    def abort(stage, status):
        raise RunAborted()

    entries = _entries([{"use": "toy.fast_summaries", "stage": "code"}])
    await run_entries(entries, new_state(), broken)
    with pytest.raises(RunAborted):
        await run_entries(entries, new_state(), abort)
