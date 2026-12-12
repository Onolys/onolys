"""Run creation and persistence through the automatic first-run start."""

# ruff: noqa: F811

from datetime import timedelta
from uuid import uuid4

import pytest
from onolys_engine import CLINICIAN_DETECTION_PIPELINE, fixture_client

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.doc import utcnow
from onolys_api.pipeline.clinician_detection import make_detect_clinician_handler
from onolys_api.runs import docs as run_docs
from onolys_api.tasks.runner import TaskContext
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
    sid = new_session(repo, uid, state="detecting", ready=True)
    set_flags(repo, uid, sid, rating_submitted=True, change_goal="g", **{"steps.detect-clinician": {"status": "running", "attempts": 1}})
    queue = RecordingQueue()
    handler = make_detect_clinician_handler(
        lambda _session: fixture_client(CLINICIAN_DETECTION_PIPELINE), code_version=mk_settings().git_sha,
    )
    handler(TaskContext(
        TaskPayload(kind="detect-clinician", uid=uid, sid=sid, request_id="direct-request"),
        repo, queue, 1, utcnow() + timedelta(minutes=5), utcnow,
    ))
    (run,) = run_docs.list_runs(repo, uid, sid)
    assert run.status == "pending"
    assert queue.runs[0].request_id == "direct-request"
    d = repo.client.document(paths.child(sid, c.RUNS_COLLECTION, run.run_id)).get().to_dict()
    assert "eval" not in d
