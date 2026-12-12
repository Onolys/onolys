"""Real fixture-engine execution and Firestore claim fencing for native eval cells."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from google.api_core.exceptions import ServiceUnavailable
from helpers.native import create_cell, source
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import CLINICIAN_DETECTION_PIPELINE, Engine, fixture_client, fixture_transcript

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.constants import DETECT_ENGINE, REPORT_PREFIX
from onolys_eval_backend.eval_cells import RouteSnapshot
from onolys_eval_backend.eval_sessions import ensure_session
from onolys_eval_backend.uploads.common import write_json

pytestmark = pytest.mark.emulator


def worker(services, **kwargs):
    return CellWorker(
        services.repository,
        llm_factory=lambda cell: fixture_client(cell.engine), **kwargs,
    )


def test_real_fixture_engine_finishes_native_cell_once(native_services, caplog):
    services = native_services
    cell = create_cell(services)
    executor = worker(services)
    with caplog.at_level("INFO"):
        assert asyncio.run(executor.execute(cell.cell_id)) == "done"
    logged = [r for r in caplog.records if r.message in {"cell_started", "cell_finished"}]
    assert {r.message for r in logged} == {"cell_started", "cell_finished"}
    assert {r.fields["run_id"] for r in logged} == {cell.cell_id}
    result = services.repository.get_cell(cell.cell_id)
    assert result.status == "done" and result.attempt == 1
    assert result.report or result.report_pointer
    assert services.repository.get_report(cell.cell_id)["run_info"]["evaluation"]["code_version"] == "test-sha"
    assert result.usage["calls"] > 0 and result.timing["elapsed_s"] >= 0
    assert result.lease_owner is None and result.lease_until is None
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"
    assert services.repository.get_cell(cell.cell_id).attempt == 1


def test_fixture_failure_is_terminal_and_contains_only_safe_error_code(native_services):
    services = native_services
    cell = create_cell(services)
    executor = CellWorker(
        services.repository,
        llm_factory=lambda cell: fixture_client(cell.engine, "code"),
    )
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.status == "failed" and saved.report is None
    assert ErrorCode.from_code(saved.error_code) is not None
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"


def test_actual_engine_schema_failure_never_persists_invalid_output(native_services, tmp_path):
    services = native_services
    cell = create_cell(services)
    schema = tmp_path / "schema.json"
    schema.write_text(json.dumps({"type": "object", "required": ["impossible-required-field"]}))
    real = Engine.load("miti")
    altered = Engine(real.folder, replace(real.pipeline, output_schema=str(schema)), real.protocol())
    executor = worker(services, engine_loader=lambda evaluation: altered)
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.error_code == ErrorCode.OUTPUT_INVALID.code
    assert saved.report is None and saved.report_pointer is None


def test_expired_claim_recovery_fences_old_owner_and_attempt(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    start = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "old", start, start + timedelta(seconds=1)) == "claimed"
    assert repo.claim_cell(cell.cell_id, "duplicate", start, start + timedelta(seconds=1)) == "busy"
    later = start + timedelta(seconds=2)
    assert repo.claim_cell(cell.cell_id, "new", later, later + timedelta(seconds=30)) == "claimed"
    assert not repo.finish_cell(cell.cell_id, "old", 1, {"status": "done"}, now=later)
    assert not repo.finish_cell(cell.cell_id, "new", 1, {"status": "done"}, now=later)
    assert repo.finish_cell(cell.cell_id, "new", 2, {"status": "failed"}, now=later)
    saved = repo.get_cell(cell.cell_id)
    assert saved.attempt == 2 and saved.retry == 1 and saved.status == "failed"


def test_expired_owner_cannot_finish_even_before_a_replacement_claim(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    start = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "old", start, start + timedelta(seconds=1)) == "claimed"
    assert not repo.finish_cell(
        cell.cell_id, "old", 1, {"status": "done"}, now=start + timedelta(seconds=2)
    )


def test_cell_plan_duplicates_check_pivots_and_cancel_blocks_admission(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    assert repo.admit_cell(cell.eval_run_id, "test-tick", cell)
    with pytest.raises(ValueError, match="identity"):
        repo.admit_cell(cell.eval_run_id, "test-tick", cell.model_copy(update={"combo_key": "other"}))
    repo.cancel_run(cell.eval_run_id)
    rejected = cell.model_copy(update={"cell_id": cell.cell_id + "new"})
    assert repo.admit_cell(cell.eval_run_id, "test-tick", rejected) is False
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "terminal"
    assert repo.get_cell(cell.cell_id).status == "cancelled"


def test_parent_deletion_prevents_orphan_paid_execution(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    repo.delete_run(cell.eval_run_id)
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "terminal"
    assert repo.get_cell(cell.cell_id).attempt == 0


def test_versioned_route_snapshot_has_content_derived_alias(native_services):
    cell = create_cell(native_services)
    snapshot = cell.route_snapshot
    same = RouteSnapshot.model_validate(snapshot.model_dump(mode="json"))
    other = RouteSnapshot(route=replace(snapshot.route, timeout_s=snapshot.route.timeout_s + 1))
    assert snapshot.alias == same.alias and snapshot.alias != other.alias


def test_real_router_failure_is_terminal_without_scheduler_retry_state(native_services):
    from litellm.types.router import Deployment
    from onolys_engine import Route

    services = native_services
    cell = create_cell(services, route_snapshot=RouteSnapshot(route=Route(
        litellm_id="openai/gpt-4o-mini", max_retries=0,
    )))
    executor = CellWorker(services.repository)
    shared = executor.llm_router
    # LiteLLM's documented string failure hook is copied safely by the real Router.
    shared.add_deployment(Deployment(
        model_name=cell.route_snapshot.alias,
        litellm_params={
            "model": "openai/gpt-4o-mini", "api_key": "offline-test-key",
            "mock_response": "litellm.InternalServerError",
        },
        model_info={"id": cell.route_snapshot.alias},
    ))
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.status == "failed" and saved.attempt == 1
    assert saved.error_code == ErrorCode.UPSTREAM_UNAVAILABLE.code
    assert saved.usage["calls"] >= 1
    assert saved.report is None and saved.report_pointer is None
    assert executor.llm_router is shared
    assert asyncio.run(executor.execute(cell.cell_id)) == "terminal"
    assert services.repository.get_cell(cell.cell_id).attempt == 1


@pytest.mark.parametrize("parent_status", [None, "done", "partial", "failed", "cancelled", "deleting"])
def test_completion_cannot_write_after_parent_is_missing_or_inactive(native_services, parent_status):
    repo = native_services.repository
    cell = create_cell(native_services)
    now = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "worker", now, now + timedelta(minutes=15)) == "claimed"
    before = repo.get_cell(cell.cell_id).model_dump()
    if parent_status is None:
        repo.delete_run(cell.eval_run_id)
    else:
        repo.update_run(cell.eval_run_id, {"status": parent_status})
    assert not repo.finish_cell(cell.cell_id, "worker", 1, {
        "status": "done", "report": {"retained": "paid output"},
    })
    assert repo.get_cell(cell.cell_id).model_dump() == before


def test_live_completion_keeps_report_after_parent_cancellation_request(native_services):
    repo = native_services.repository
    cell = create_cell(native_services)
    now = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "worker", now, now + timedelta(minutes=15)) == "claimed"
    assert repo.cancel_run(cell.eval_run_id)
    report = {"retained": "paid output"}
    assert repo.finish_cell(cell.cell_id, "worker", 1, {"status": "done", "report": report})
    saved = repo.get_cell(cell.cell_id)
    assert saved.status == "done" and saved.report == report


def _force_blob(monkeypatch):
    """Store every report as a blob so attempt keys are observable."""
    from onolys_api.external.gcs.blobs import BlobPointer

    from onolys_eval_backend import cell_worker

    def pack(blobs, key, payload):
        data = json.dumps(payload).encode()
        blobs.put_bytes(key, data, "application/json")
        return BlobPointer(key=key, uri=blobs.uri(key), size_bytes=len(data))

    monkeypatch.setattr(cell_worker, "pack", pack)


def test_usage_from_a_storage_retried_attempt_is_recorded_once(native_services, monkeypatch):
    repo = native_services.repository
    cell = create_cell(native_services)
    executor = worker(native_services)
    real = repo.finish_cell

    def flaky(*args, **kwargs):
        monkeypatch.setattr(repo, "finish_cell", real)
        raise ServiceUnavailable("storage unavailable")

    monkeypatch.setattr(repo, "finish_cell", flaky)
    with pytest.raises(ServiceUnavailable):
        asyncio.run(executor.execute(cell.cell_id))
    retried = repo.get_cell(cell.cell_id)
    assert retried.status == "pending" and retried.attempt == 1
    first = retried.usage["calls"]
    assert first > 0
    assert asyncio.run(executor.execute(cell.cell_id)) == "done"
    saved = repo.get_cell(cell.cell_id)
    assert saved.attempt == 2 and saved.usage["calls"] >= 2 * first


def test_merge_usage_adds_attempts_and_keeps_unknown_cost_unknown():
    from onolys_eval_backend.eval_cells import merge_usage

    first = {"calls": 1, "input_tokens": 5, "output_tokens": 2, "cost_usd": 0.5}
    assert merge_usage({}, first) == first
    assert merge_usage(first, {}) == first
    assert merge_usage(first, {"calls": 2, "input_tokens": 1, "cost_usd": 0.25}) == {
        "calls": 3, "input_tokens": 6, "output_tokens": 2, "cost_usd": 0.75,
    }
    assert merge_usage(first, {"calls": 1, "cost_usd": None})["cost_usd"] is None


def test_rejected_attempt_removes_its_report_blob(native_services, monkeypatch):
    repo = native_services.repository
    cell = create_cell(native_services)
    _force_blob(monkeypatch)
    monkeypatch.setattr(repo, "finish_cell", lambda *args, **kwargs: False)
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "stale"
    assert repo.db.blobs.list_keys(f"{REPORT_PREFIX}/{cell.cell_id}/") == []


def test_committed_report_blob_survives_cleanup(native_services, monkeypatch):
    repo = native_services.repository
    cell = create_cell(native_services)
    _force_blob(monkeypatch)
    assert asyncio.run(worker(native_services).execute(cell.cell_id)) == "done"
    saved = repo.get_cell(cell.cell_id)
    assert repo.db.blobs.exists(saved.report_pointer.key)
    # A duplicate delivery that lost the race must not delete the committed blob.
    pointer = saved.report_pointer
    asyncio.run(worker(native_services)._drop_unreferenced(cell.cell_id, pointer))
    assert repo.db.blobs.exists(pointer.key)


def test_engine_failure_logs_code_and_class_without_content(native_services, caplog):
    cell = create_cell(native_services)
    executor = CellWorker(
        native_services.repository,
        llm_factory=lambda cell: fixture_client(cell.engine, "code"),
    )
    with caplog.at_level("ERROR"):
        assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    (record,) = (r for r in caplog.records if r.message == "cell_failed")
    assert record.fields["run_id"] == cell.cell_id
    assert set(record.fields) == {"run_id", "eval_run_id", "error_code", "exc_class"}


def test_uncertain_finish_commit_replay_retains_the_report_and_charges_once(
    native_services, monkeypatch,
):
    repo = native_services.repository
    cell = create_cell(native_services)
    _force_blob(monkeypatch)
    finish = repo.finish_cell

    def commit_then_timeout(*args, **kwargs):
        assert finish(*args, **kwargs)
        raise ServiceUnavailable("commit response lost")

    monkeypatch.setattr(repo, "finish_cell", commit_then_timeout)
    with pytest.raises(ServiceUnavailable):
        asyncio.run(worker(native_services).execute(cell.cell_id))
    saved = repo.get_cell(cell.cell_id)
    assert saved.status == "done"
    assert saved.attempt_usage == {"1": saved.usage}
    assert repo.db.blobs.exists(saved.report_pointer.key)


def _detect_cell(services, *, model_kind="chat", **overrides):
    return create_cell(
        services, engine=DETECT_ENGINE, model_kind=model_kind,
        combo_key="detect", **overrides,
    )


def _detect_worker(services, hint="ok"):
    client = fixture_client(CLINICIAN_DETECTION_PIPELINE, hint)
    return client, CellWorker(services.repository, llm_factory=lambda cell: client)


@pytest.mark.parametrize("hint", ["ok", "client"])
@pytest.mark.parametrize("model_kind", ["chat", "classifier"])
def test_detection_cell_scores_prediction_against_clinician_speaker(
    native_services, hint, model_kind,
):
    services = native_services
    first = fixture_transcript("miti").turns[0].speaker  # the fixture answers about this one
    other = "B" if first == "A" else "A"
    predicted = first if hint == "ok" else other
    correct = predicted == "A"  # the session's clinician is speaker A
    cell = _detect_cell(services, model_kind=model_kind)
    client, executor = _detect_worker(services, hint)
    assert asyncio.run(executor.execute(cell.cell_id)) == "done"
    saved = services.repository.get_cell(cell.cell_id)
    report = services.repository.get_report(cell.cell_id)
    assert saved.status == "done" and saved.usage["calls"] == 1
    first_role = "client" if hint == "client" else "clinician"
    expected_report = {
        "schema": "detection.v1", "expected": "clinician",
        "predicted": "clinician" if correct else "client", "correct": correct,
        "first_speaker_is": first_role, "model": "fixture",
    }
    (request,) = client.received
    if model_kind == "classifier":
        expected_report["probabilities"] = {
            name: 0.9 if name == first_role else 0.1 for name in ("clinician", "client")
        }
        sent = json.dumps([request.input, [q.instructions for q in request.questions]])
    else:
        assert request.response_model.model_json_schema()["required"] == ["first_speaker_is"]
        sent = json.dumps([message.content for message in request.messages])
    assert report == expected_report
    assert "clinician_labels" not in sent and '"role"' not in sent
    assert request.model == cell.route_snapshot.alias


def test_detection_cell_with_one_speaker_is_failed_not_scored(native_services):
    services = native_services
    data = fixture_transcript("miti").model_dump(mode="json")
    for turn in data["turns"]:  # the client's speaker is unknown: one real speaker remains
        turn["role"] = "clinician" if turn["speaker"] == "A" else "client"
        turn["speaker"] = "A" if turn["role"] == "clinician" else "unknown"
    path = f"datasets/{uuid4().hex}/transcript.json"
    write_json(services.datasets, path, data)
    sid = ensure_session(services, source(services, transcript_path=path))
    cell = _detect_cell(services, sid=sid)
    _, executor = _detect_worker(services)
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = services.repository.get_cell(cell.cell_id)
    assert saved.status == "failed" and saved.report is None and saved.report_pointer is None
    assert saved.error_code == ErrorCode.SPEAKERS_NOT_SEPARATED.code


def test_saved_detection_cell_fails_before_model_initialization_when_step_removed(native_services):
    cell = _detect_cell(native_services)
    detector = Engine.load(CLINICIAN_DETECTION_PIPELINE)
    empty = Engine(detector.folder, replace(detector.pipeline, entries=[]), None)
    loads, initializations = [], []

    def load(name):
        loads.append(name)
        return empty

    executor = CellWorker(
        native_services.repository, engine_loader=load,
        llm_factory=lambda cell: initializations.append(cell.cell_id),
    )
    assert asyncio.run(executor.execute(cell.cell_id)) == "failed"
    saved = native_services.repository.get_cell(cell.cell_id)
    assert saved.error_code == ErrorCode.CONFIGURATION_ERROR.code
    assert saved.usage.get("calls", 0) == 0 and initializations == []
    assert loads == [CLINICIAN_DETECTION_PIPELINE]
