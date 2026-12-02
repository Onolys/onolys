"""Production run creation and persistence."""

# ruff: noqa: F811

import sys
from uuid import uuid4

import pytest

from onolys_api.pipeline.presets import PresetResolver
from onolys_api.pipeline.start import RunRequest, create_run
from onolys_api.runs import docs as run_docs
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


def setup(repo, state="awaiting_input", **kw):
    q = RecordingQueue()
    app = make_client(repo, mk_settings(**kw), q)
    sid = new_session(repo, UID, state=state, ready=True, **READY)
    return app, q, sid


def test_report_ready_refused_and_ready_session_starts(repo):
    app, q, sid = setup(repo, "report_ready")
    with pytest.raises(ApiError):
        create_run(
            repo, q, app.state.settings, app.state.presets, UID, sid, RunRequest(),
        )
    app, q, sid = setup(repo)
    out = create_run(
        repo, q, app.state.settings, app.state.presets, UID, sid, RunRequest(),
    )
    assert run_docs.get_run(repo, UID, sid, out.run_id).status == "pending"


def test_caller_run_id_and_deps_outside_a_request(repo):
    settings, q = mk_settings(), RecordingQueue()
    sid = new_session(repo, UID, state="awaiting_input", ready=True, **READY)
    out = create_run(
        repo, q, settings, PresetResolver(settings),
        UID, sid, RunRequest(), run_id="det1", request_id="direct-request",
    )
    assert out.run_id == "det1" and run_docs.get_run(repo, UID, sid, "det1").run_id == "det1"
    assert q.runs[0].request_id == "direct-request"


def raw_run(repo, sid, run_id) -> dict:
    """The stored run document as written, before model parsing."""
    return repo.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id)).get().to_dict()


def test_prod_run_doc_has_no_eval_key(repo):  # no `eval: null` on prod runs
    app, q, sid = setup(repo)
    out = create_run(
        repo, q, app.state.settings, app.state.presets, UID, sid, RunRequest(),
    )
    assert "eval" not in raw_run(repo, sid, out.run_id)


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
