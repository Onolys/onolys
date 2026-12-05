"""Production run creation and persistence."""

# ruff: noqa: F811

import sys
from uuid import uuid4

import pytest

from onolys_api.pipeline.start import start_retry_run
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.errors import ApiError
from pipeline.test_first_run import (
    RecordingQueue,
    make_client,
    mk_settings,
    new_session,
    repo,  # noqa: F401  (fixture)
)
from pipeline.test_start_run import READY

pytestmark = pytest.mark.unit
UID = "u-create-run"


@pytest.fixture(autouse=True)
def _unique_uid(monkeypatch):
    """The emulator persists across tests: a shared uid leaks `active_runs` slots between them."""
    monkeypatch.setattr(sys.modules[__name__], "UID", f"u-create-run-{uuid4().hex}")


def _fail_run_step(repo, sid):
    sessions_docs.update_session(repo, UID, sid, {
        "error": {"code": "upstream_unavailable", "step": "run", "kind": "transient"}})


def setup(repo, state="failed", **kw):
    q = RecordingQueue()
    app = make_client(repo, mk_settings(**kw), q)
    sid = new_session(repo, UID, state=state, ready=True, **READY)
    if state == "failed":
        _fail_run_step(repo, sid)
    return app, q, sid


def test_only_a_failed_session_is_retried_as_a_run(repo):
    app, q, sid = setup(repo, "report_ready")
    with pytest.raises(ApiError):
        start_retry_run(repo, q, app.state.settings, UID, sid, retry_max=3)
    app, q, sid = setup(repo, "awaiting_input")
    with pytest.raises(ApiError):
        start_retry_run(repo, q, app.state.settings, UID, sid, retry_max=3)
    app, q, sid = setup(repo)
    run_id = start_retry_run(repo, q, app.state.settings, UID, sid, retry_max=3)
    assert run_docs.get_run(repo, UID, sid, run_id).status == "pending"


def test_caller_run_id_and_deps_outside_a_request(repo):
    settings, q = mk_settings(), RecordingQueue()
    sid = new_session(repo, UID, state="failed", ready=True, **READY)
    _fail_run_step(repo, sid)
    run_id = start_retry_run(
        repo, q, settings, UID, sid, retry_max=3, run_id="det1", request_id="direct-request",
    )
    assert run_id == "det1" and run_docs.get_run(repo, UID, sid, "det1").run_id == "det1"
    assert q.runs[0].request_id == "direct-request"


def raw_run(repo, sid, run_id) -> dict:
    """The stored run document as written, before model parsing."""
    return repo.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id)).get().to_dict()


def test_first_run_doc_has_no_eval_key(repo):
    from pipeline.test_first_run import set_flags

    uid = f"u-first-{uuid4().hex}"
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    from onolys_api.pipeline.start import maybe_start_first_run

    maybe_start_first_run(repo, RecordingQueue(), uid, sid, mk_settings())
    (run,) = run_docs.list_runs(repo, uid, sid)
    d = repo.client.document(paths.child(sid, c.RUNS_COLLECTION, run.run_id)).get().to_dict()
    assert "eval" not in d
