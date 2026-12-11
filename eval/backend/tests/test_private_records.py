"""Object authorization for two synthetic allowlisted users."""

from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, TASK_CLAIMS, Verifier
from helpers.read_runs import LOW, done, make_run, scores
from helpers.runs import preparation_error, saved_upload, start
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend import create_app
from onolys_eval_backend.config import EvalConfig


def caller(services, sub, email):
    config = EvalConfig(**{**ENV, "ALLOWED_EMAILS": "alice@example.com,bob@example.com"})
    app = create_app(
        config, services=services,
        verifier=Verifier({"sub": sub, "email": email, "email_verified": True}),
        task_verifier=Verifier(TASK_CLAIMS),
    )
    return TestClient(app)


def test_other_allowlisted_account_cannot_read_or_reuse_upload(services):
    saved_upload(services)
    bob = caller(services, "bob", "bob@example.com")
    same_email = caller(services, "other-uid", "alice@example.com")
    services.repository.create_upload("unowned", {"created_by": "alice@example.com"})
    assert same_email.get("/v1/uploads/saved", headers=AUTH).status_code == 404
    for response in (
        bob.get("/v1/uploads/saved", headers=AUTH),
        bob.get("/v1/options?mode=upload&upload_id=saved", headers=AUTH),
        bob.post("/v1/uploads/saved/complete", headers=AUTH),
        bob.post("/v1/uploads/saved/speakers", headers=AUTH, json={"clinician_speaker": "A"}),
        start(bob, input={"upload_id": "saved"}),
    ):
        assert response.status_code == 404
        assert response.headers["cache-control"] == "private, no-store"
    assert services.repository.get_upload("saved")["status"] == "ready"
    alice = caller(services, "alice", "alice@example.com")
    assert alice.get("/v1/uploads/saved", headers=AUTH).status_code == 200
    assert alice.get("/v1/uploads/unowned", headers=AUTH).status_code == 404


def test_upload_run_results_readable_by_allowlisted_users(services):
    saved_upload(services)
    alice = caller(services, "alice", "alice@example.com")
    bob = caller(services, "bob", "bob@example.com")
    outside = caller(services, "outside", "outside@example.com")
    run_id, sessions = make_run(alice, input={"upload_id": "saved"})
    unit_id = done(services, run_id, sessions["saved"], LOW, scores())
    services.repository.update_run(run_id, {"status": "done", "done_units": 1})

    detail_path = f"/v1/runs/{run_id}"
    output_path = f"{detail_path}/units/{unit_id}/output"
    compare_path = f"/v1/compare/reports/overview?runs={run_id}"
    for path in ("/v1/runs", detail_path, output_path, compare_path):
        response = bob.get(path, headers=AUTH)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "private, no-store"
        assert bob.get(path).status_code == 401
        assert outside.get(path, headers=AUTH).status_code == 403

    assert alice.get(detail_path, headers=AUTH).json()["can_manage"] is True
    summary = bob.get("/v1/runs", headers=AUTH).json()["runs"][0]
    detail = bob.get(detail_path, headers=AUTH).json()
    for record in (summary, detail):
        assert record["run_id"] == run_id
        assert record["can_manage"] is False
        assert record["created_by"] == "alice"
        assert "owner_uid" not in record
    assert bob.get("/v1/uploads/saved", headers=AUTH).status_code == 404
    for action, body in (("cancel", {}), ("delete", {"confirm_run_id": run_id}), ("rerun", {})):
        assert bob.post(f"{detail_path}/{action}", headers=AUTH, json=body).status_code == 404


def test_dataset_runs_and_reruns_visible_without_sharing_settings(services):
    alice = caller(services, "alice", "alice@example.com")
    bob = caller(services, "bob", "bob@example.com")
    repo = services.repository
    dataset, _ = make_run(alice)
    repo.update_run(dataset, {"share_reference": False})
    repo.create_group("unowned", {
        **repo.get_run(dataset), "eval_run_id": "unowned", "owner_uid": None,
    })
    rejected = start(bob)
    preparation_error(services, rejected, ErrorCode.CONFLICT)
    conflict = start(bob)
    assert conflict.status_code == 409
    assert {match["run_id"] for match in conflict.json()["error"]["matches"]} == {dataset, "unowned"}

    rerun = alice.post(f"/v1/runs/{dataset}/rerun", headers=AUTH)
    assert rerun.status_code == 200
    rerun_id = rerun.json()["run_id"]
    assert "share_reference" not in repo.get_run(rerun_id)
    history = bob.get("/v1/runs", headers=AUTH).json()["runs"]
    rejected_id = rejected.json()["runs"][0]["run_id"]
    assert {row["run_id"] for row in history} == {dataset, "unowned", rerun_id, rejected_id}
    for run_id in (dataset, "unowned", rerun_id):
        response = bob.get(f"/v1/runs/{run_id}", headers=AUTH)
        assert response.status_code == 200, response.text
        assert response.json()["can_manage"] is False
