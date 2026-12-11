"""Seed synthetic compare scenarios through the real launch, scheduler and worker."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from types import SimpleNamespace

import pytest
from compare import builder
from google.api_core.exceptions import ServiceUnavailable
from helpers.dataset_seed import write_dataset
from helpers.preparation import prepare_seeded_launch
from helpers.scripted_reply import ScriptedFixture
from onolys_engine import PriceBook

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.constants import HANDLER_ERROR_LIMIT
from onolys_eval_backend.eval_cells import EvalCell, RouteSnapshot
from onolys_eval_backend.runs import create
from onolys_eval_backend.runs.responses import RunRequest
from onolys_eval_backend.scheduler import admission, recovery, state, tick
from onolys_eval_backend.scheduler.plan import provider_of, run_id_for

CREATED_AT = "2026-11-20T10:00:00+00:00"
# A fixed engine commit keeps recorded reports (web fixtures) independent of the checkout HEAD.
ENGINE_GIT_SHA = "b40cf8a8c6346a18a61fc32bc4de85500475bb58"


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


@dataclass
class Seeded:
    """One scenario written to the stores: its ids, in the order the scenario lists them."""
    services: object
    scenario: dict
    eval_run_id: str
    sids: list[str]
    run_ids: dict[tuple[str, str], str]

    @property
    def items(self) -> list[str]:
        return list(self.labels)

    @property
    def labels(self) -> dict[str, str]:
        """Readable dataset session name per public Compare ID."""
        return {f"item:{spec['dataset_session_id']}": spec["dataset_session_id"]
                for spec in self.scenario["sessions"]}

    @property
    def keys(self) -> list[str]:
        """The compare keys in engine and combo plan order."""
        return list(self.run_ids.values())

    def key(self, engine: str, letter: str) -> str:
        return self.run_ids[engine, builder.combo_key(letter)]

    def cell_id(self, session: int, engine: str, letter: str, repeat: int = 0,
                attempt: int = 0) -> str:
        plan = {"engine": engine, "combo_key": builder.combo_key(letter), "repeat": repeat}
        return run_id_for(self.key(engine, letter), self.sids[session], plan, attempt)


def _models(services, combos):
    """Build fixture capabilities without changing the production route resolution."""
    defaults = services.models
    models = {}
    for combo in combos:
        model_id, tier, effort = (combo[k] for k in ("model", "tier", "effort"))
        provider = combo["litellm_id"].split("/")[0]
        base = models.get(model_id) or defaults.get(model_id) or next(iter(defaults.values()))
        template = next(iter(base.tiers.values()))
        fixture_tier = replace(template, id=tier, efforts=(effort,), default_effort=effort)
        tiers = models[model_id].tiers if model_id in models else {}
        models[model_id] = replace(base, id=model_id, provider=provider,
                                   tiers={**tiers, tier: fixture_tier})
    return models


def _create_runs(services, scenario, prefix, engine_version):
    combos = scenario["combos"]
    body = RunRequest(
        name=scenario["name"], language=scenario["language"], repeats=scenario["repeats"],
        input={"dataset_id": scenario["dataset_id"],
               "session_ids": [s["dataset_session_id"] for s in scenario["sessions"]]},
        task="coding", engines=scenario["engines"], allow_duplicates=True,
        selection={plural: list(dict.fromkeys(combo[key] for combo in combos))
                   for plural, key in (("models", "model"), ("tiers", "tier"), ("efforts", "effort"))},
    )
    n = len(combos) * len(body.engines)
    # Stable public ids and dates keep snapshots readable and exercise versioned compare labels.
    ids = iter([prefix, *(f"{prefix}-{i}" for i in range(1, n))])
    provenance = {**create.engine_identity(), "engine_git_sha": ENGINE_GIT_SHA}
    if engine_version is not None:
        provenance["engine_version"] = engine_version
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(services, "models", _models(services, combos))
        patch.setattr(create, "uuid4", lambda: SimpleNamespace(hex=next(ids)))
        patch.setattr(create, "now", lambda: CREATED_AT)
        patch.setattr(create, "engine_identity", lambda _git_sha: provenance)
        config = services.config.model_copy(update={"default_preset": "default"})
        launch_id, runs = create.create_run(services, config, body, "synthetic@example.test", "alice")
    prepare_seeded_launch(services, launch_id)
    return {(run["engine"], run["combo_key"]): run["run_id"] for run in runs}


def _outcomes(scenario, engine, combo):
    by_cell = defaultdict(list)
    for cell in scenario["cells"]:
        if cell["combo"] == combo and engine in cell["engines"]:
            by_cell[cell["session"], cell["repeat"]].append(cell)
    return {key: sorted(cells, key=lambda c: c["attempt"]) for key, cells in by_cell.items()}


async def _execute(services, cell, outcomes) -> datetime | None:
    outcome = outcomes[-1]
    status = outcome["status"]
    started = when(outcome.get("started")) or when(CREATED_AT)
    ended = when(outcome.get("ended")) or started
    stamps = iter([started] * len(outcomes) + [ended])
    deliveries = iter(outcomes)
    stopped = asyncio.Event() if status == "running" else None

    def llm_factory(saved):
        delivery = next(deliveries)
        if delivery is not outcome:
            # Paid provider failures are terminal. A retry of the same cell is a
            # queue redelivery after a transient storage failure.
            raise ServiceUnavailable("Synthetic storage interruption")
        return ScriptedFixture(saved.engine, report=delivery.get("report"),
                               usage=delivery.get("usage"), error=delivery.get("error"),
                               stopped=stopped)

    worker = CellWorker(services.repository,
                        llm_factory=llm_factory, clock=lambda: next(stamps),
                        prices=services.prices)
    for _ in outcomes[:-1]:
        with pytest.raises(ServiceUnavailable):
            await worker.execute(cell.cell_id)
    if stopped is None:
        result = await worker.execute(cell.cell_id)
        assert result == status, services.repository.get_cell(cell.cell_id)
        return ended
    task = asyncio.create_task(worker.execute(cell.cell_id))
    waiting = asyncio.create_task(stopped.wait())
    try:
        done, _ = await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
        assert waiting in done, task.result()
    finally:
        task.cancel()
        waiting.cancel()
        await asyncio.gather(task, waiting, return_exceptions=True)
    return None


async def _consume(services, jobs, rollup_at: datetime) -> datetime:
    # Keep concurrent emulator calls bounded even when a fixture admits hundreds of cells.
    for start in range(0, len(jobs), 32):
        completed = await asyncio.gather(*(
            _execute(services, cell, outcomes) for cell, outcomes in jobs[start:start + 32]
        ))
        for ended in completed:
            if ended is not None:
                rollup_at = max(rollup_at, ended)
    return rollup_at


def _drive(services, scenario, rid, outcomes):
    repository = services.repository
    cancel_at = scenario["cancelled_at"]
    launch_at = when(CREATED_AT)
    rollup_at = launch_at
    expected = {key for key, deliveries in outcomes.items()
                if deliveries[-1]["status"] in {"done", "failed", "running"}}
    # Limit admissions in one-round interrupted fixtures, so unstarted cells have no doc.
    saved = repository.get_run(rid)
    holders = repository.get_slots(provider_of(saved))["holders"]
    interrupted = scenario["repeats"] == 1 and (cancel_at or scenario["status"] == "running")
    capacity = len(holders) + (len(expected) if interrupted else len(saved["sessions"]))
    tasks = services.queue.transport.pending
    observed = set()
    idle_ticks = 0
    sid_labels = {sid: entry["dataset_session_id"]
                  for sid, entry in saved["sessions"].items()}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(services, "config", services.config.model_copy(
            update={"max_per_provider": max(1, capacity)}))
        # Keep recovery on its fixed clock while cancellation and rollup follow completed work.
        patch.setattr(recovery, "utc_now", lambda: launch_at)
        for module in (admission, state):
            patch.setattr(module, "utc_now", lambda: rollup_at)
        while True:
            if cancel_at and expected <= observed:
                assert repository.cancel_run(rid, at=cancel_at)
                rollup_at = max(rollup_at, when(cancel_at))
            doc = repository.get_run(rid)
            if doc["status"] not in {"queued", "running"}:
                assert expected <= observed, f"Compare fixture missed cells in {rid}: {expected - observed}"
                return
            delivery = next(task for task in tasks if task.kind == "tick"
                            and task.payload == {"eval_run_id": rid, "n": doc["tick_seq"]})
            tasks.remove(delivery)
            assert tick.run_tick(services, rid, delivery.payload["n"]) == "ran"
            jobs = []
            for cell in repository.list_cells(rid):
                key = sid_labels[cell.sid], cell.repeat
                if cell.status != "pending":
                    continue
                if key not in expected:
                    if cancel_at or scenario["status"] == "running":
                        continue
                    deliveries = [{"status": "failed", "error": "output_invalid"}]
                else:
                    deliveries = outcomes[key]
                cell_task = next(task for task in tasks if task.kind == "cell"
                                 and task.payload["cell_id"] == cell.cell_id)
                tasks.remove(cell_task)
                jobs.append((cell, deliveries))
                observed.add(key)
            if jobs:
                rollup_at = asyncio.run(_consume(services, jobs, rollup_at))
                idle_ticks = 0
            elif scenario["status"] == "running" and expected <= observed:
                return
            else:
                # One tick can defer all admissions after an isolated repository error.
                # Allow the scheduler's retry budget, then fail if no cell was delivered.
                idle_ticks += 1
                assert idle_ticks <= HANDLER_ERROR_LIMIT, (
                    f"Compare fixture stalled in {rid}: {expected - observed}"
                )


def _launch(services, scenario, prefix, with_gold, engine_version):
    services.prices = PriceBook(scenario["prices"])
    write_dataset(services, scenario["dataset_id"], scenario["sessions"],
                  change_goal=scenario["change_goal"], with_gold=with_gold)
    return _create_runs(services, scenario, prefix, engine_version)


def seed(services, scenario: dict, *, eval_run_id: str | None = None,
         with_gold: bool = True, engine_version: int | None = 1) -> Seeded:
    """Import the dataset, launch the real grid, and consume its queued work."""
    prefix = eval_run_id or scenario["eval_run_id"]
    run_ids = _launch(services, scenario, prefix, with_gold, engine_version)
    first = services.repository.get_run(prefix)
    sids = sorted(first["sessions"], key=lambda sid: first["sessions"][sid]["order"])
    for (engine, combo), rid in run_ids.items():
        _drive(services, scenario, rid, _outcomes(scenario, engine, combo))
    return Seeded(services, scenario, prefix, sids, run_ids)


def seed_scale(services, scenario):
    """Save one finished cell per session for the largest-run Compare read test."""
    runs = _launch(services, scenario, scenario["eval_run_id"], True, 1)
    ((engine, combo_key), run_id), = runs.items()
    repository = services.repository
    run = repository.get_run(run_id)
    route = RouteSnapshot.model_validate(run["route_snapshot"])
    outcomes = {outcome["session"]: outcome for outcome in scenario["cells"]}
    batch = repository.db.client.batch()
    plan = {"engine": engine, "combo_key": combo_key, "repeat": 0}
    for sid, entry in run["sessions"].items():
        outcome = outcomes[entry["dataset_session_id"]]
        assert (outcome["status"], outcome["repeat"], outcome["attempt"]) == ("done", 0, 0)
        cell_id = run_id_for(run_id, sid, plan, 0)
        cell = EvalCell(
            cell_id=cell_id, eval_run_id=run_id, sid=sid, git_sha=run["engine_git_sha"],
            model_kind=run["model_kind"],
            route_snapshot=route, status="done", attempt=1,
            started=when(outcome["started"]), ended=when(outcome["ended"]),
            usage=outcome["usage"], report=outcome["report"], **plan,
        )
        batch.create(repository.cells.document(cell_id), cell.to_store())
        entry["runs"].append({**plan, "run_id": cell_id, "status": "done", "attempt": 0})
    count = len(run["sessions"])
    batch.update(repository.runs.document(run_id), {
        "status": "done", "completed_units": count, "done_units": count, "sessions": run["sessions"],
    })
    batch.commit()
    return run_id
