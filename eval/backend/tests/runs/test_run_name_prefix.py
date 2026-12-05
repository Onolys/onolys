"""Local eval runs carry a `[local]` name prefix so they are identifiable in History."""

import pytest
from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, TASK_CLAIMS, Verifier
from helpers.runs import start

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.constants import MAX_RUN_NAME_CHARS
from onolys_eval_backend.runs.create import run_name_for_environment


def test_local_prefixes_the_name():
    assert run_name_for_environment("My run", "local") == "[local] My run"


def test_local_without_a_name_is_just_the_marker():
    assert run_name_for_environment(None, "local") == "[local]"


def test_local_name_is_truncated_to_the_schema_limit():
    name = run_name_for_environment("x" * MAX_RUN_NAME_CHARS, "local")
    assert len(name) == MAX_RUN_NAME_CHARS == 200
    assert name.startswith("[local] x")


def test_local_prefix_is_not_applied_twice():
    once = run_name_for_environment("My run", "local")
    assert run_name_for_environment(once, "local") == once
    assert run_name_for_environment("[local]", "local") == "[local]"


@pytest.mark.parametrize("environment", ["test", "staging", "prod"])
@pytest.mark.parametrize("name", [None, "My run", "x" * MAX_RUN_NAME_CHARS])
def test_other_environments_leave_the_name_unchanged(environment, name):
    assert run_name_for_environment(name, environment) == name


def local_client(services, environment):
    config = EvalConfig(**{**ENV, "ENV": environment})
    verifier = Verifier({"sub": "alice", "email": "alice@example.com", "email_verified": True})
    app = create_app(
        config, verifier=verifier, task_verifier=Verifier(TASK_CLAIMS), services=services
    )
    return TestClient(app)


def stored_name(services, run_id):
    return services.repository.get_run(run_id)["name"]


def test_create_run_stores_the_local_prefix(services):
    c = local_client(services, "local")
    runs = start(c, name="My run").json()["runs"]
    assert stored_name(services, runs[0]["run_id"]) == "[local] My run"
    runs = start(c, allow_duplicates=True).json()["runs"]
    assert stored_name(services, runs[0]["run_id"]) == "[local]"


def test_create_run_truncates_a_max_length_name(services):
    c = local_client(services, "local")
    runs = start(c, name="x" * MAX_RUN_NAME_CHARS).json()["runs"]
    stored = stored_name(services, runs[0]["run_id"])
    assert len(stored) == MAX_RUN_NAME_CHARS and stored.startswith("[local] x")


def test_create_run_outside_local_keeps_the_name(services):
    c = local_client(services, "staging")
    runs = start(c, name="My run").json()["runs"]
    assert stored_name(services, runs[0]["run_id"]) == "My run"


def test_rerun_applies_the_prefix_to_a_saved_unprefixed_name(services):
    original = start(local_client(services, "staging"), name="Orig").json()["runs"][0]["run_id"]
    c = local_client(services, "local")
    repeated = c.post(f"/v1/runs/{original}/rerun", headers=AUTH, json={})
    assert repeated.status_code == 200, repeated.text
    assert stored_name(services, repeated.json()["run_id"]) == "[local] Orig"


def test_rerun_of_a_local_run_keeps_a_single_prefix(services):
    c = local_client(services, "local")
    original = start(c, name="Orig").json()["runs"][0]["run_id"]
    repeated = c.post(f"/v1/runs/{original}/rerun", headers=AUTH, json={})
    assert repeated.status_code == 200, repeated.text
    assert stored_name(services, repeated.json()["run_id"]) == "[local] Orig"


def test_rerun_prefixes_a_replacement_name(services):
    c = local_client(services, "local")
    original = start(c, name="Orig").json()["runs"][0]["run_id"]
    repeated = c.post(f"/v1/runs/{original}/rerun", headers=AUTH, json={"name": "Other"})
    assert repeated.status_code == 200, repeated.text
    assert stored_name(services, repeated.json()["run_id"]) == "[local] Other"
