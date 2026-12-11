"""Run-creation fixtures and request builders shared by the run, read and catalog tests."""

import os
from pathlib import Path

import pytest
from helpers.app import AUTH
from helpers.native import manifest
from helpers.paths import MODELS_YAML, PROD_ROUTES_YAML, ROUTES_YAML
from helpers.preparation import take_preparation_task
from helpers.uploads import gold, transcript
from onolys_engine.support import load_models, load_registry

from onolys_eval_backend.uploads.common import write_json


@pytest.fixture
def eval_routes(tmp_path, monkeypatch):
    """Real route/model files (the worker's drift check reads them) plus the test preset names."""
    # The copy lives in tmp_path, so its relative `extends` must point at the real base file.
    text = ROUTES_YAML.read_text().replace(
        "extends: ../routes-base.yaml", f"extends: {(ROUTES_YAML.parent.parent / 'routes-base.yaml')}", 1
    )
    extra = "presets:\n  configured-prod:\n    routes: {}\n"
    assert "presets:\n" in text
    path = tmp_path / "routes.yaml"
    path.write_text(text.replace("presets:\n", extra, 1))
    monkeypatch.setenv("ROUTES_FILE", str(path))
    prod = PROD_ROUTES_YAML.read_text().replace(
        "extends: ../routes-base.yaml", f"extends: {(PROD_ROUTES_YAML.parent.parent / 'routes-base.yaml')}", 1
    )
    prod_path = tmp_path / "prod-routes.yaml"
    prod_path.write_text(prod + "\n" + extra)
    monkeypatch.setenv("PROD_ROUTES_FILE", str(prod_path))
    monkeypatch.setenv("MODELS_FILE", str(MODELS_YAML))


@pytest.fixture
def services(native_services, eval_routes):
    return configure_services(native_services)


def configure_services(s):
    path = Path(os.environ["ROUTES_FILE"])
    prod_path = Path(os.environ["PROD_ROUTES_FILE"])
    s.config = s.config.model_copy(
        update={"routes_file": str(path), "prod_routes_file": str(prod_path)})
    s.routes = load_registry(path, env={})
    s.prod_routes = load_registry(prod_path, env={})
    s.models = load_models(MODELS_YAML)
    s.enqueue_calls = []
    enqueue = s.queue.enqueue

    def record(kind, payload, *, delay_seconds=0, task_id=None):
        before = len(s.queue.transport.pending)
        enqueue(kind, payload, delay_seconds=delay_seconds, task_id=task_id)
        if len(s.queue.transport.pending) > before:
            s.enqueue_calls.append({"kind": kind, "payload": dict(payload),
                                    "delay_seconds": delay_seconds})

    s.queue.enqueue = record
    selected = manifest()
    selected["sessions"][0]["coded_span"]["end_turn"] = 2
    write_json(s.datasets, "datasets/synthetic/manifest.json", selected)
    write_json(s.datasets, "datasets/synthetic/one/transcript.json", transcript())
    write_json(s.datasets, "datasets/synthetic/one/gold.json", gold())
    return s


def queued(services):
    return services.enqueue_calls


def add_second_session(services):
    """Extend the configured synthetic dataset with one transcript-only session."""
    data = manifest()
    data["sessions"][0]["coded_span"]["end_turn"] = 2
    data["sessions"].append({**data["sessions"][0], "session_id": "two", "title": "Two"})
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", transcript())
    write_json(services.datasets, "datasets/synthetic/manifest.json", data)


SEL1 = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low"]}


SEL2 = {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["low", "high"]}


SELECTION_JEV = {"models": ["typesafe"], "tiers": ["jev-1.14.0"], "efforts": ["none"]}


def start(c, *, prepare=True, **overrides):
    response = c.post(
        "/v1/runs",
        headers=AUTH,
        json={
            "input": {"dataset_id": "synthetic", "session_ids": ["one"]},
            "task": "coding",
            "engines": ["miti"],
            "selection": SEL1,
            "repeats": 1,
            **overrides,
        },
    )

    if prepare and response.is_success:
        services = c.app.state.services
        launch_id = response.json()["launch_id"]
        task = take_preparation_task(services, launch_id)
        if task is not None:
            services.enqueue_calls.remove({
                "kind": "prepare", "payload": task.payload, "delay_seconds": 0,
            })
            assert services.queue.transport.deliver(task) == 200
    return response


def preparation_error(services, response, code):
    """Assert an acknowledged launch failed preparation in each reserved history record."""
    assert response.status_code == 200, response.text
    for row in response.json()["runs"]:
        doc = services.repository.get_run(row["run_id"])
        assert doc["status"] == "failed" and doc["error_code"] == code.code
        assert not doc["sessions"] and not services.repository.list_cells(row["run_id"])


def saved_upload(services, *, ready=True, has_gold=False):
    write_json(services.session_bucket, "uploads/saved/transcript.json", transcript())
    if has_gold:
        write_json(services.session_bucket, "uploads/saved/gold.json", gold())
    services.repository.create_upload(
        "saved",
        {
            "owner_uid": "alice",
            "status": "ready" if ready else "awaiting_speakers",
            "has_gold": has_gold,
            "transcript_path": "uploads/saved/transcript.json",
            "gold_path": "uploads/saved/gold.json",
            "change_goal": "saved goal",
            "language": "en",
            "coded_span": {"start_turn": 0, "end_turn": 2},
        },
    )
