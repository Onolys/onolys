"""Launch duplicate detection and session-set identity."""

from dataclasses import replace

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import make_run, two_session_services
from helpers.repository import list_runs
from helpers.runs import SEL1, SEL2, preparation_error, queued, saved_upload, start
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.runs import create
from onolys_eval_backend.uploads.common import read_json, write_json


def test_launch_records_conflict_before_returning_matches_on_resubmission(services):
    c = client(services=services)
    repo = services.repository
    rid, _ = make_run(c, selection={**SEL1, "efforts": ["high"]})
    another, _ = make_run(c, selection={**SEL1, "efforts": ["high"]}, allow_duplicates=True)
    repo.update_run(rid, {"status": "done"})
    repo.update_run(another, {"status": "running"})
    before = list_runs(repo)
    queue_before = list(queued(services))

    rejected = start(c, selection=SEL2, allow_duplicates=False)
    preparation_error(services, rejected, ErrorCode.CONFLICT)
    response = start(c, selection=SEL2, allow_duplicates=False)
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "conflict" and error["message"] == ErrorCode.CONFLICT.message
    assert {match["run_id"]: match for match in error["matches"]} == {
        run_id: {"run_id": run_id, **{
            field: doc[field] for field in
            ("combo_key", "engine", "status", "created_at", "engine_version")
        }}
        for run_id, doc in before.items()
    }
    assert len(list_runs(repo)) == 4 and queued(services) == queue_before

    allowed = start(c, selection=SEL2, allow_duplicates=True)
    assert allowed.status_code == 200, allowed.text
    assert len(allowed.json()["runs"]) == 2
    assert len(list_runs(repo)) == 6 and len(queued(services)) == 4


@pytest.mark.parametrize(("status", "matches"), [
    ("queued", True), ("running", True), ("done", True),
    ("partial", False), ("cancelled", False), ("failed", False), ("deleting", False),
])
def test_duplicate_check_filters_run_status(services, status, matches):
    c = client(services=services)
    rid, _ = make_run(c)
    services.repository.update_run(rid, {"status": status})
    response = start(c, name="different label")
    if matches:
        preparation_error(services, response, ErrorCode.CONFLICT)
    else:
        assert response.status_code == 200, response.text
        (row,) = response.json()["runs"]
        assert services.repository.get_run(row["run_id"])["sessions"]


@pytest.mark.parametrize(("field", "value"), [
    ("language", "fr"),
    ("change_goal", "different goal"),
    ("coded_span", {"start_turn": 0, "end_turn": 1}),
])
def test_upload_overrides_change_dedupe_key_and_session_set(services, field, value):
    # Test a span change on a transcript-only upload so the gold identity stays constant.
    saved_upload(services, has_gold=field != "coded_span")
    c = client(services=services)
    base = {"input": {"upload_id": "saved"}}
    a, a_sids = make_run(c, **base)
    b, b_sids = make_run(c, **base, **{field: value})
    assert a_sids != b_sids
    old, new = (services.repository.get_run(rid) for rid in (a, b))
    assert new["session_set_hash"] != old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


@pytest.mark.parametrize(("field", "value"), [
    ("language", "fr"),
    ("change_goal", "changed default"),
    ("coded_span", {"start_turn": 0, "end_turn": 1}),
])
def test_saved_upload_default_changes_dedupe_key_but_rerun_keeps_pins(services, field, value):
    saved_upload(services, has_gold=field != "coded_span")
    c = client(services=services)
    repo = services.repository
    selection = {"input": {"upload_id": "saved"}}
    first_id, first_sids = make_run(c, **selection)

    repo.update_upload("saved", {field: value})
    second_id, second_sids = make_run(c, **selection)
    first, second = (repo.get_run(run_id) for run_id in (first_id, second_id))
    assert second_sids != first_sids
    assert second["session_set_hash"] != first["session_set_hash"]
    assert second["dedupe_key"] != first["dedupe_key"]

    response = c.post(f"/v1/runs/{first_id}/rerun", headers=AUTH)
    assert response.status_code == 200, response.text
    rerun = repo.get_run(response.json()["run_id"])
    assert rerun["sessions"] == first["sessions"]
    assert rerun["dedupe_key"] == first["dedupe_key"]


@pytest.mark.parametrize(("field", "value"), [
    ("change_goal", "changed manifest goal"),
    ("coded_span", {"start_turn": 0, "end_turn": 1}),
])
def test_manifest_settings_for_each_item_change_dedupe_key_and_session_set(services, field, value):
    two_session_services(services)
    c = client(services=services)
    repo = services.repository
    selection = {"input": {"dataset_id": "synthetic", "session_ids": ["one", "two"]}}
    first_id, first_sids = make_run(c, **selection)

    path = "datasets/synthetic/manifest.json"
    manifest = read_json(services.datasets, path)
    manifest["sessions"][1][field] = value
    write_json(services.datasets, path, manifest)
    second_id, second_sids = make_run(c, **selection)
    first, second = (repo.get_run(run_id) for run_id in (first_id, second_id))
    assert first_sids["one"] == second_sids["one"]
    assert first_sids["two"] != second_sids["two"]
    assert second["session_set_hash"] != first["session_set_hash"]
    assert second["dedupe_key"] != first["dedupe_key"]


@pytest.mark.parametrize("source,language", [("dataset", "auto"), ("upload", "en")])
def test_explicit_effective_settings_are_duplicates_of_omitted_defaults(services, source, language):
    c = client(services=services)
    selection, settings = {}, {"language": language}
    if source == "upload":
        saved_upload(services, has_gold=True)
        selection = {"input": {"upload_id": "saved"}}
        settings.update(change_goal="saved goal", coded_span={
            "start_turn": 0, "end_turn": 2, "start_ms": None, "end_ms": None,
        })
    first_id, _ = make_run(c, **selection)
    before = list_runs(services.repository)
    queue_before = list(queued(services))

    rejected = start(c, **selection, **settings)
    preparation_error(services, rejected, ErrorCode.CONFLICT)
    response = start(c, **selection, **settings)
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "conflict" and error["message"] == ErrorCode.CONFLICT.message
    assert [match["run_id"] for match in error["matches"]] == [first_id]
    assert len(list_runs(services.repository)) == len(before) + 1
    assert queued(services) == queue_before


def test_dataset_language_override_changes_session_set(services):
    c = client(services=services)
    a, a_sids = make_run(c)
    b, b_sids = make_run(c, language="en")
    assert a_sids != b_sids
    assert services.repository.get_session(a_sids["one"]).language == "auto"
    assert services.repository.get_session(b_sids["one"]).language == "en"
    old, new = (services.repository.get_run(rid) for rid in (a, b))
    assert new["session_set_hash"] != old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


def test_session_set_ignores_order_and_distinguishes_dataset_items(services):
    two_session_services(services)
    first = read_json(services.datasets, "datasets/synthetic/one/transcript.json")
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", first)
    services.datasets.delete("datasets/synthetic/one/gold.json")
    c = client(services=services)

    def selection(ids):
        return {"dataset_id": "synthetic", "session_ids": ids}

    a, _ = make_run(c, input=selection(["one", "two"]))
    reordered = start(c, input=selection(["two", "one"]))
    preparation_error(services, reordered, ErrorCode.CONFLICT)
    response = start(c, input=selection(["two", "one"]))
    assert response.status_code == 409, response.text
    assert response.json()["error"]["matches"][0]["run_id"] == a

    b, _ = make_run(c, input=selection(["two", "one"]), allow_duplicates=True)
    x, _ = make_run(c, input=selection(["one"]))
    y, _ = make_run(c, input=selection(["two"]))
    docs = [services.repository.get_run(rid) for rid in (a, b, x, y)]
    assert docs[0]["session_set_hash"] == docs[1]["session_set_hash"]
    assert len({doc["session_set_hash"] for doc in (docs[0], docs[2], docs[3])}) == 3


@pytest.mark.parametrize("change", ["transcript", "gold"])
def test_different_content_changes_item_identity(services, change):
    c = client(services=services)
    rid, _ = make_run(c)
    if change == "gold":
        services.datasets.delete("datasets/synthetic/one/gold.json")
    else:
        path = "datasets/synthetic/one/transcript.json"
        changed = read_json(services.datasets, path)
        changed["turns"][0]["text"] += " More context."
        write_json(services.datasets, path, changed)

    new_id, _ = make_run(c)
    old, new = (services.repository.get_run(run_id) for run_id in (rid, new_id))
    assert new["session_set_hash"] != old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]


@pytest.mark.parametrize("change", ["model", "effort", "repeats", "engine", "version", "route"])
def test_dedupe_key_tracks_execution_settings(services, monkeypatch, change):
    c = client(services=services)
    rid, _ = make_run(c)
    overrides = {}
    if change == "model":
        overrides["selection"] = {
            "models": ["openai"], "tiers": ["gpt-6.1-terra"], "efforts": ["low"],
        }
    elif change == "effort":
        overrides["selection"] = {**SEL1, "efforts": ["high"]}
    elif change == "repeats":
        overrides["repeats"] = 3
    elif change == "engine":
        overrides["engines"] = ["oneshot-single"]
    elif change == "version":
        old_identity = create.engine_identity()
        monkeypatch.setattr(create, "engine_identity", lambda _git_sha: {
            **old_identity, "engine_version": old_identity["engine_version"] + 1,
        })
    else:
        raw = services.routes.raw_routes
        services.routes = replace(services.routes, raw_routes={
            **raw, "mid": {**raw["mid"], "max_retries": 4},
        })

    new_id, _ = make_run(c, **overrides)
    old, new = (services.repository.get_run(run_id) for run_id in (rid, new_id))
    assert new["session_set_hash"] == old["session_set_hash"]
    assert new["dedupe_key"] != old["dedupe_key"]
    if change == "route":
        assert new["combo_key"] == old["combo_key"]
        assert new["route_snapshot"] != old["route_snapshot"]
