"""Sweep deletion failures."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from google.api_core.exceptions import ServiceUnavailable
from helpers import session_requests
from helpers.session_requests import T0, UID
from helpers.sweeping import run_sweep
from pipeline.test_first_run import RecordingQueue

from onolys_api.reports.docs import ReportDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.sweep import _back_of_queue

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_sweep_does_not_starve_behind_a_session_that_keeps_failing_deletion(
    repo, blobs, settings
):
    old = T0 - timedelta(days=1)
    for n in range(3):
        sessions_docs.create_session(repo,
            UID, f"s{n}",
            SessionDoc(uid=UID, state="deleting", created_at=old, updated_at=old,
                       stage_started_at=old + timedelta(seconds=n)),
            SessionStatusDoc(uid=UID, state="deleting", updated_at=old),
        )  # fmt: skip
    import onolys_api.sessions.sweep as sweep

    real = sweep.delete_session_data

    def flaky(repo_, blobs_, uid, sid, *a, **kw):
        if sid == "s0":
            raise RuntimeError("stuck")
        return real(repo_, blobs_, uid, sid, *a, **kw)

    sweep.delete_session_data = flaky
    try:
        for _ in range(2):  # batch of 1: the stuck head must not block the others forever
            run_sweep(repo, blobs, RecordingQueue(), settings, T0, batch=1)
    finally:
        sweep.delete_session_data = real
    remaining = {s.id for s in sessions_sweep.list_sessions_stuck(repo, "deleting", T0, 10)}
    assert "s1" not in remaining, remaining
    assert ReportDoc


def test_deferring_a_delete_logs_transient_write_failure(monkeypatch, caplog):
    def fail(*_args):
        raise ServiceUnavailable("private storage error")

    monkeypatch.setattr(sessions_docs, "update_session", fail)
    _back_of_queue(None, SimpleNamespace(uid=UID, id="s1"), T0)
    assert any(
        getattr(record, "fields", {}).get("exc_class") == "ServiceUnavailable" for record in caplog.records
    )
    assert "private storage error" not in caplog.text
