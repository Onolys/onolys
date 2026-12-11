"""Run creation rejects bad input before any write."""

import pytest
from helpers.app import AUTH, client
from helpers.errors import assert_registry_error
from helpers.repository import list_runs
from helpers.runs import SEL1, SEL2, SELECTION_JEV, preparation_error, queued, saved_upload, start
from onolys_api.utils.error_codes import ErrorCode


@pytest.mark.parametrize(
    "overrides",
    [
        {"engines": ["unknown"]},
        {"engines": ["human", "miti"]},
        {"selection": {"models": ["claude"], "tiers": ["claude-sonnet-5-5"], "efforts": ["xhigh"]}},
        {"repeats": 2},
        {"coded_span": {"start_turn": 0, "end_turn": 1}},
        {"engines": ["miti", "miti"]},
        {"endpoint": "miti"},
    ],
)
def test_bad_selection_never_writes(services, overrides):
    before = (services.session_bucket.list_keys(""), services.datasets.list_keys(""))
    response = start(client(services=services), **overrides)
    assert response.status_code == 422
    assert list_runs(services.repository) == {} and queued(services) == []
    assert (services.session_bucket.list_keys(""), services.datasets.list_keys("")) == before


def test_unknown_session_fails_the_saved_run(services):
    response = start(client(services=services),
                     input={"dataset_id": "synthetic", "session_ids": ["missing"]})
    preparation_error(services, response, ErrorCode.INVALID_PARAMETERS)
    assert queued(services) == []


@pytest.mark.parametrize(
    "selection, count", [(SEL1, 500), (SEL2, 250)],
    ids=["per-run-cap", "total-launch-cap"],
)
def test_exceeding_units_cap_creates_no_runs_sessions_blobs_or_ticks(services, selection, count):
    before = sorted(services.blobs.list_keys(""))
    response = start(
        client(services=services),
        input={"dataset_id": "synthetic", "session_ids": [f"s-{i}" for i in range(count)]},
        selection=selection,
    )
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    assert list_runs(services.repository) == {} and queued(services) == []
    assert list(services.repository.sessions.stream()) == []
    assert sorted(services.blobs.list_keys("")) == before


def test_oneshot_without_change_goal_is_422_before_writes(services):
    # B15: an empty goal would fail every one-shot cell at execution.
    saved_upload(services)
    services.repository.update_upload("saved", {"change_goal": ""})
    before = services.session_bucket.list_keys("")
    response = start(client(services=services), input={"upload_id": "saved"}, engines=["oneshot-single"])
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    assert list_runs(services.repository) == {} and services.session_bucket.list_keys("") == before


@pytest.mark.parametrize(
    "engines, selection, engine, model",
    [
        (["miti-jev"], SEL1, "miti-jev", "claude"),
        (["miti"], SELECTION_JEV, "miti", "typesafe"),
        (["miti", "miti-jev"], SEL1, "miti-jev", "claude"),
        (
            ["miti"],
            {"models": ["claude", "typesafe"],
             "tiers": ["claude-sonnet-5-5", "jev-1.14.0"], "efforts": ["low"]},
            "miti",
            "typesafe",
        ),
    ],
    ids=["classifier-with-chat", "chat-with-classifier", "mixed-engines", "dropped-model"],
)
def test_model_kind_mismatch_rejects_whole_launch_before_writes(
    services, engines, selection, engine, model,
):
    before = (services.blobs.list_keys(""), services.datasets.list_keys(""))
    response = start(client(services=services), engines=engines, selection=selection)
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    assert engine not in response.text and model not in response.text
    assert list_runs(services.repository) == {} and queued(services) == []
    assert list(services.repository.sessions.stream()) == []
    assert (services.blobs.list_keys(""), services.datasets.list_keys("")) == before


def test_launch_and_history_use_miti_evaluations_without_an_endpoint(services):
    c = client(services=services)
    response = c.post(
        "/v1/runs",
        headers=AUTH,
        json={
            "input": {"dataset_id": "synthetic", "session_ids": ["one"]},
            "task": "coding",
            "engines": ["miti"],
            "selection": SEL1,
        },
    )
    assert response.status_code == 200, response.text
    run_id = response.json()["runs"][0]["run_id"]
    history = c.get("/v1/runs", headers=AUTH)
    assert history.status_code == 200
    assert set(row["run_id"] for row in history.json()["runs"]) == {run_id}
    assert history.json()["runs"][0]["engine"] == "miti"


def test_every_evaluation_requires_a_change_goal_through_the_engine():
    from onolys_engine import Engine

    required = {name: Engine.load(name).requires_change_goal for name in Engine.evaluations()}
    assert set(required) >= {"miti", "miti-jev", "oneshot-single", "oneshot-split"}
    assert all(required.values())  # the shared input checks require a goal in every evaluation
