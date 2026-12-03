"""Exercise the release gate with synthetic Firestore Admin responses."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
_spec = importlib.util.spec_from_file_location(
    "wait_for_firestore_indexes", Path(__file__).parent.parent / "wait_for_firestore_indexes.py"
)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

PROJECT = "example-eval"
DATABASE = "(default)"
DEFINITION = {
    "collectionGroup": "eval_runs",
    "queryScope": "COLLECTION",
    "fields": [
        {"fieldPath": "owner_uid", "order": "ASCENDING"},
        {"fieldPath": "created_at", "order": "DESCENDING"},
    ],
}
FULL_FIELDS = [*DEFINITION["fields"], {"fieldPath": "__name__", "order": "DESCENDING"}]
READY_INDEX = {
    "name": f"projects/{PROJECT}/databases/{DATABASE}/collectionGroups/eval_runs/indexes/index1",
    "queryScope": "COLLECTION",
    "fields": FULL_FIELDS,
    "state": "READY",
}


def test_config_selects_its_database_and_all_declared_composites(tmp_path: Path):
    firestore = tmp_path / "firebase.json"
    firestore.write_text(json.dumps({"firestore": {"database": "example-db", "indexes": "index-file.json"}}))
    another = {**DEFINITION, "collectionGroup": "another_collection"}
    (tmp_path / "index-file.json").write_text(
        json.dumps({"indexes": [DEFINITION, another], "fieldOverrides": [{"fieldPath": "version"}]})
    )
    assert gate.load_config(firestore) == ("example-db", [DEFINITION, another])


def test_matches_ordered_fields_with_implicit_document_name():
    assert gate.pending_indexes(PROJECT, DATABASE, [DEFINITION], [READY_INDEX]) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"state": "CREATING"},
        {"state": "NEEDS_REPAIR"},
        {"queryScope": "COLLECTION_GROUP"},
        {"apiScope": "DATASTORE_MODE_API"},
        {"name": READY_INDEX["name"].replace("(default)", "other")},
        {"name": READY_INDEX["name"].replace(PROJECT, "other-project")},
        {"name": READY_INDEX["name"].replace("eval_runs", "other_collection")},
        {"fields": [FULL_FIELDS[1], FULL_FIELDS[0], *FULL_FIELDS[2:]]},
        {"fields": [*FULL_FIELDS[:-1], {"fieldPath": "__name__", "order": "ASCENDING"}]},
    ],
)
def test_pending_with_wrong_state_or_config(changes):
    assert gate.pending_indexes(PROJECT, DATABASE, [DEFINITION], [{**READY_INDEX, **changes}])


def fake_cli(monkeypatch, responses):
    responses = iter(responses)
    calls = []
    elapsed = 0

    def run(command, *, timeout, **kwargs):
        calls.append((command, timeout))
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(next(responses)))

    def sleep(seconds):
        nonlocal elapsed
        elapsed += seconds

    monkeypatch.setattr(gate.subprocess, "run", run)
    monkeypatch.setattr(gate, "monotonic", lambda: elapsed)
    monkeypatch.setattr(gate, "sleep", sleep)
    return calls


def test_waits_through_missing_and_building_states(monkeypatch):
    calls = fake_cli(monkeypatch, [[], [{**READY_INDEX, "state": "CREATING"}], [READY_INDEX]])
    gate.wait_for_indexes(PROJECT, DATABASE, [DEFINITION])
    assert len(calls) == 3
    for command, timeout in calls:
        assert command == [
            "gcloud", "firestore", "indexes", "composite", "list",
            "--project", PROJECT, "--database", DATABASE, "--format=json", "--quiet",
        ]
        assert 0 < timeout <= gate.POLL_REQUEST_SECONDS


def test_deadline_fails_with_missing_index(monkeypatch):
    calls = fake_cli(monkeypatch, [[]])
    monkeypatch.setattr(gate, "WAIT_SECONDS", 1)
    with pytest.raises(TimeoutError, match="eval_runs"):
        gate.wait_for_indexes(PROJECT, DATABASE, [DEFINITION])
    assert len(calls) == 1
    assert calls[0][1] == 1


def test_list_error_stops_release(monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gcloud")

    monkeypatch.setattr(gate.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        gate.wait_for_indexes(PROJECT, DATABASE, [DEFINITION])
