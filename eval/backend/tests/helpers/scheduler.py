"""Native group plans and worker completions for emulator-backed scheduler tests."""

import asyncio
from uuid import uuid4

from helpers.dataset_seed import write_dataset
from helpers.preparation import prepare_seeded_launch
from helpers.scripted_reply import ScriptedFixture
from helpers.scripted_reply import reply as scripted_reply
from onolys_engine import fixture_transcript
from onolys_eval.constants import DEFAULT_EVALUATION

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.runs.create import create_run
from onolys_eval_backend.runs.responses import RunRequest
from onolys_eval_backend.scheduler.tick import run_tick


def group(services, engine=DEFAULT_EVALUATION, *, sessions=1, repeats=1, model_id=None, coded_end_turn=None,
          task="coding"):
    dataset_id = f"synthetic-{uuid4().hex}"
    transcript = fixture_transcript("miti").model_dump(mode="json")
    for turn in transcript["turns"]:
        turn["role"] = "clinician" if turn["speaker"] == "A" else "client"
    end_turn = len(transcript["turns"]) if coded_end_turn is None else coded_end_turn
    specs = [{
        "dataset_session_id": f"session-{i}", "title": f"Synthetic session {i}",
        "transcript": transcript,
        "coded_span": {"start_turn": 0, "end_turn": end_turn},
    } for i in range(sessions)]
    write_dataset(services, dataset_id, specs, change_goal="Synthetic goal")
    model = services.models[model_id] if model_id else next(iter(services.models.values()))
    tier = next(iter(model.tiers.values()))
    body = RunRequest(
        input={"dataset_id": dataset_id, "session_ids": [s["dataset_session_id"] for s in specs]},
        name="Synthetic", task=task, engines=[engine] if task == "coding" else [],
        repeats=repeats,
        selection={"models": [model.id], "tiers": [tier.id], "efforts": [tier.default_effort]},
    )
    config = services.config.model_copy(update={"default_preset": "default"})
    launch_id, (run,) = create_run(services, config, body, "allowed@example.test", "alice")
    prepare_seeded_launch(services, launch_id)
    return run["run_id"]


def tick(services, rid):
    return run_tick(services, rid, services.repository.get_run(rid)["tick_seq"])


def reply(request):
    return scripted_reply(request, "miti", {})


def finish(services, cell, status="done", *, error=None, usage=None):
    """Deliver one admitted cell using scripted LLM output and synthetic usage."""
    failure = (error or "upstream_unavailable") if status == "failed" else None
    worker = CellWorker(services.repository, llm_factory=lambda saved:
                        ScriptedFixture(saved.engine, report={}, usage=usage, error=failure))
    assert asyncio.run(worker.execute(cell.cell_id)) == status
    return services.repository.get_cell(cell.cell_id)


def provider(services, rid):
    return services.repository.get_run(rid)["route_snapshot"]["route"]["litellm_id"].split("/")[0]
