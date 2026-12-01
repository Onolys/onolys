"""Object authorization for two synthetic allowlisted users."""

from fastapi.testclient import TestClient
from helpers.app import AUTH, ENV, TASK_CLAIMS, Verifier
from helpers.runs import SEL1, saved_upload, start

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
    assert start(alice, input={"upload_id": "saved"}, share_reference=True).status_code == 422
    launched = start(alice, input={"upload_id": "saved"})
    assert launched.status_code == 200
    run_id = launched.json()["runs"][0]["run_id"]
    assert bob.get(f"/v1/runs/{run_id}", headers=AUTH).status_code == 404
    assert alice.get(f"/v1/runs/{run_id}", headers=AUTH).json()["can_manage"] is True


def test_private_run_history_compare_and_mutations(services, monkeypatch):
    alice = caller(services, "alice", "alice@example.com")
    bob = caller(services, "bob", "bob@example.com")
    shared = start(alice, share_reference=True).json()["runs"][0]["run_id"]
    private = start(alice, allow_duplicates=True).json()["runs"][0]["run_id"]
    services.repository.create_group("unowned-shared", {
        "created_at": "2100-01-01T00:00:00+00:00", "status": "done", "endpoint": "miti",
        "share_reference": True, "input": {"dataset_id": "synthetic"},
        "created_by": "bob@example.com",
    })
    for path in (
        f"/v1/runs/{private}", f"/v1/runs/{private}/units/hidden/output",
        "/v1/runs/unowned-shared",
    ):
        assert bob.get(path, headers=AUTH).status_code == 404
    for action, body in (("cancel", {}), ("delete", {"confirm_run_id": shared}), ("rerun", {})):
        assert bob.post(f"/v1/runs/{shared}/{action}", headers=AUTH, json=body).status_code == 404

    # A mixed request must authorize every group before it reads any group's cells.
    def unexpected_projection(*args):
        raise AssertionError("Loaded results before checking all selected run permissions")

    with monkeypatch.context() as patch:
        patch.setattr(services.repository, "list_cells", unexpected_projection)
        patch.setattr(bob.app.state.compare_cache, "get", unexpected_projection)
        denied = bob.get(f"/v1/compare/reports?runs={shared},{private}", headers=AUTH)
        assert denied.status_code == 404
        assert denied.headers["cache-control"] == "private, no-store"
    shared_view = bob.get(f"/v1/runs/{shared}", headers=AUTH)
    assert shared_view.status_code == 200 and shared_view.json()["can_manage"] is False
    assert shared_view.headers["cache-control"] == "private, no-store"

    bob_only = start(bob, allow_duplicates=True).json()["runs"][0]["run_id"]
    page = bob.get("/v1/runs?limit=1&endpoint=miti", headers=AUTH).json()
    assert [row["run_id"] for row in page["runs"]] == [bob_only]
    page = bob.get("/v1/runs", headers=AUTH, params={
        "cursor": page["next_cursor"], "limit": 1, "endpoint": "miti",
    }).json()
    assert [row["run_id"] for row in page["runs"]] == [shared]
    assert page["next_cursor"] is None

    conflict = start(bob, selection=SEL1)
    assert conflict.status_code == 409
    assert {match["run_id"] for match in conflict.json()["detail"]["matches"]} == {shared, bob_only}

    rerun = alice.post(f"/v1/runs/{shared}/rerun", headers=AUTH)
    assert rerun.status_code == 200
    assert bob.get(f"/v1/runs/{rerun.json()['run_id']}", headers=AUTH).status_code == 404
