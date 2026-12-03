"""Retry dispatch."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID, alice_headers, new_session

from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import (
    SessionError,
)

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_retry_task_name_uses_the_stored_retry_count_not_a_stale_read(
    api, repo, monkeypatch
):
    from onolys_api.external.cloud_tasks.queue import TaskPayload
    from onolys_api.tasks.handlers import task_name

    sent: list[TaskPayload] = []

    class Q:
        def enqueue(self, payload, delay_s=0.0):
            sent.append(payload)

    api.app.state.queue = Q()  # type: ignore[attr-defined]
    sid = await new_session(api)
    sessions_docs.update_session(repo,
        UID, sid,
        {"state": "failed", "step": "transcribe", "retry_count": 2,
         "error": SessionError(code="upstream_unavailable", step="transcribe",
                               kind="transient").model_dump()},
        status={"state": "failed"},
    )  # fmt: skip
    real = sessions_docs.get_session
    calls = {"n": 0}

    def stale_first(db, uid, s):
        doc = real(db, uid, s)
        calls["n"] += 1
        if calls["n"] == 1:
            doc = doc.model_copy(update={"retry_count": 0})  # a stale snapshot
        return doc

    monkeypatch.setattr(sessions_docs, "get_session", stale_first)
    r = await api.post(f"/v1/sessions/{sid}/retry", headers=alice_headers())
    assert r.status_code == 202, r.text
    assert sent and sent[0].retry == 3 and task_name(sent[0]).endswith("-r3")
