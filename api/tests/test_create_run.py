"""Production run creation and persistence."""

# ruff: noqa: F811

import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_first_run import (
    RecordingQueue,
    make_client,
    mk_settings,
    new_session,
    repo,  # noqa: F401  (fixture)
)
from test_start_run import READY

from onolys_api.errors import ApiError
from onolys_api.routes.runs import RunRequest, create_run

pytestmark = pytest.mark.unit
UID = "u-create-run"


@pytest.fixture(autouse=True)
def _unique_uid(monkeypatch):
    """The emulator persists across tests: a shared uid leaks `active_runs` slots between them."""
    monkeypatch.setattr(sys.modules[__name__], "UID", f"u-create-run-{uuid4().hex}")


def setup(repo, state="awaiting_input", **kw):
    q = RecordingQueue()
    app = make_client(repo, mk_settings(**kw), q)
    sid = new_session(repo, UID, state=state, ready=True, **READY)
    return app, q, sid


def test_report_ready_refused_and_ready_session_starts(repo):
    app, q, sid = setup(repo, "report_ready")
    with pytest.raises(ApiError):
        create_run(app, UID, sid, RunRequest())
    app, q, sid = setup(repo)
    out = create_run(app, UID, sid, RunRequest())
    assert repo.get_run(UID, sid, out.run_id).status == "pending"


def test_caller_run_id_and_deps_outside_a_request(repo):
    app, q, sid = setup(repo)
    deps = SimpleNamespace(state=app.state)
    out = create_run(deps, UID, sid, RunRequest(), run_id="det1")
    assert out.run_id == "det1" and repo.get_run(UID, sid, "det1").run_id == "det1"


def raw_run(repo, sid, run_id) -> dict:
    """The stored run document as written (fake or emulator), not the parsed model."""
    if hasattr(repo, "_get"):
        return repo._get(f"sessions/{sid}/runs/{run_id}")
    return repo._run_ref(UID, sid, run_id).get().to_dict()


def test_prod_run_doc_has_no_eval_key(repo):  # no `eval: null` on prod runs
    app, q, sid = setup(repo)
    out = create_run(app, UID, sid, RunRequest())
    assert "eval" not in raw_run(repo, sid, out.run_id)


def test_first_run_doc_has_no_eval_key(repo):
    from test_first_run import set_flags

    uid = f"u-first-{uuid4().hex}"
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    from onolys_api.jobs.first_run import maybe_start_first_run

    maybe_start_first_run(repo, RecordingQueue(), uid, sid, mk_settings())
    (run,) = repo.list_runs(uid, sid)
    d = repo._get(f"sessions/{sid}/runs/{run.run_id}") if hasattr(repo, "_get") else (
        repo._run_ref(uid, sid, run.run_id).get().to_dict()
    )
    assert "eval" not in d
