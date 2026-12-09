"""Run creation and persistence through the automatic first-run start."""

# ruff: noqa: F811

from uuid import uuid4

import pytest

from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.runs import docs as run_docs
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from pipeline.test_first_run import (
    RecordingQueue,
    mk_settings,
    new_session,
    repo,  # noqa: F401  (fixture)
    set_flags,
)

pytestmark = pytest.mark.unit


def test_first_run_doc_has_no_eval_key(repo):  # no `eval: null` on prod runs
    uid = f"u-first-{uuid4().hex}"
    sid = new_session(repo, uid, state="awaiting_input", ready=True)
    set_flags(repo, uid, sid, speaker_confirmed=True, clinician_speaker="S1", rating_submitted=True)
    queue = RecordingQueue()
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(), "direct-request")
    (run,) = run_docs.list_runs(repo, uid, sid)
    assert run.status == "pending"
    assert queue.runs[0].request_id == "direct-request"
    d = repo.client.document(paths.child(sid, c.RUNS_COLLECTION, run.run_id)).get().to_dict()
    assert "eval" not in d
