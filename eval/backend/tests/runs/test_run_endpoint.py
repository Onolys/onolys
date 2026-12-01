"""Endpoint on the run: request validation, run doc, summary, filter helper, compare guard, index.

Pure unit tests; the Firestore-backed routes are covered by emulator tests in the neighbouring
files (`test_run_validation`, `test_read_runs`, `test_catalog`, `compare/test_multi_run`).
"""

import json
from pathlib import Path

import pytest
from helpers.app import AUTH, client
from helpers.runs import SEL1
from onolys_eval.constants import ENDPOINTS
from pydantic import ValidationError

from onolys_eval_backend.catalog import EngineOption, _in_endpoint
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader
from onolys_eval_backend.read_runs import SUMMARY_FIELDS, run_summary
from onolys_eval_backend.runs.models import RunRequest

INDEXES = Path(__file__).resolve().parents[3] / "firestore.indexes.json"
INPUT = {"dataset_id": "synthetic", "session_ids": ["one"]}


def request(**overrides):
    return {"endpoint": "miti", "input": INPUT, "engines": ["miti"], "selection": SEL1,
            **overrides}


def test_request_requires_a_known_endpoint():
    assert RunRequest(**request()).endpoint == "miti"
    for bad in ({"endpoint": None}, {"endpoint": "nope"}):
        with pytest.raises(ValidationError):
            RunRequest(**request(**bad))
    body = request()
    del body["endpoint"]
    with pytest.raises(ValidationError):
        RunRequest(**body)


def test_every_evaluation_of_an_endpoint_is_accepted():
    for endpoint, evaluations in ENDPOINTS.items():
        assert RunRequest(**request(endpoint=endpoint, engines=list(evaluations)))


def test_engines_outside_the_endpoint_are_rejected(monkeypatch):
    monkeypatch.setitem(ENDPOINTS, "other", ("elsewhere",))
    with pytest.raises(ValidationError, match="Invalid run selection"):
        RunRequest(**request(endpoint="miti", engines=["elsewhere"]))
    with pytest.raises(ValidationError, match="Invalid run selection"):
        RunRequest(**request(engines=["miti", "unknown"]))


@pytest.mark.parametrize("body", [{"engines": ["unknown"]}, {"endpoint": "nope"}, {"endpoint": None}])
def test_post_runs_rejects_a_bad_pair_with_422(body):
    # Request validation runs before any service is touched, so no Firestore is needed.
    response = client().post("/v1/runs", headers=AUTH, json=request(**body))
    assert response.status_code == 422


def test_post_runs_without_endpoint_is_422():
    body = request()
    del body["endpoint"]
    assert client().post("/v1/runs", headers=AUTH, json=body).status_code == 422


def test_summary_carries_the_stored_endpoint():
    assert "endpoint" in SUMMARY_FIELDS
    assert run_summary("r1", {"endpoint": "miti"}, "alice")["endpoint"] == "miti"


def test_in_endpoint_filters_and_absent_means_all():
    def option(i, endpoint):
        return EngineOption(id=i, endpoint=endpoint, label=i, engine=i, model_kind="chat")

    items = [option("a", "miti"), option("b", "miti")]
    assert _in_endpoint(items, None) == items
    assert _in_endpoint(items, "miti") == items
    assert _in_endpoint(items, "other") == []


class _Source:
    def __init__(self, endpoints):
        self.endpoints = endpoints

    def eval_run(self, rid):
        return {"endpoint": self.endpoints[rid], "status": "done", "session_set_hash": "h"}


def test_compare_rejects_mixed_endpoints():
    loader = CompareLoader(_Source({"a": "miti", "b": "other"}), prices=None)
    with pytest.raises(CompareError) as error:
        loader.load(["a", "b"])
    assert (error.value.status, error.value.code) == (422, "mixed_endpoints")


def test_index_has_the_endpoint_created_at_composite():
    indexes = json.loads(INDEXES.read_text())["indexes"]
    assert {
        "collectionGroup": "eval_runs",
        "queryScope": "COLLECTION",
        "fields": [
            {"fieldPath": "endpoint", "order": "ASCENDING"},
            {"fieldPath": "created_at", "order": "DESCENDING"},
        ],
    } in indexes
