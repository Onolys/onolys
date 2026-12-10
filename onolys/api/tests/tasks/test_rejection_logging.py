"""Rejection logging."""


import logging

import pytest
from helpers.upload_requests import RecordingQueue, _lines, _make_session  # noqa: F401

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.sessions.state import advance
from onolys_api.tasks.errors import PermanentError, UploadFailedError
from onolys_api.tasks.handlers import HANDLER_SPECS
from onolys_api.tasks.runner import TaskRunner
from onolys_api.utils.error_codes import ErrorCode

pytestmark = pytest.mark.unit


def test_user_file_rejection_logs_a_warning_not_status_failed(blobs, caplog, *, db_factory):
    repo = db_factory(blobs)

    def reject(ctx):
        raise UploadFailedError(ErrorCode.UNSUPPORTED_AUDIO)

    runner = TaskRunner(
        repo,
        RecordingQueue(),
        handlers={"validate": HANDLER_SPECS["validate"].bind(reject)},
        advance=advance,
    )
    sid = _make_session(repo)
    with caplog.at_level(logging.INFO):
        r = runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert r.status_code == 200
    lines = _lines(caplog)
    assert [d for d in lines if d.get("status") == "failed"] == []
    (rej,) = [d for d in lines if d.get("status") == "rejected"]
    assert rej["error_code"] == "unsupported_audio"


def test_a_real_failure_still_logs_status_failed(blobs, caplog, *, db_factory):
    repo = db_factory(blobs)

    def boom(ctx):
        raise PermanentError(ErrorCode.INTERNAL_ERROR)

    runner = TaskRunner(
        repo,
        RecordingQueue(),
        handlers={"validate": HANDLER_SPECS["validate"].bind(boom)},
        advance=advance,
    )
    sid = _make_session(repo)
    with caplog.at_level(logging.INFO):
        runner.handle(TaskPayload(kind="validate", uid="alice", sid=sid))
    assert len([d for d in _lines(caplog) if d.get("status") == "failed"]) == 1
