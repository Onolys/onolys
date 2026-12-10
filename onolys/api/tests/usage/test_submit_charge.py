"""The upload unit is charged in the same transaction as the submit state change."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import session_requests
from helpers.audio import alice_headers, tiny_wav
from helpers.session_requests import UID, interview
from helpers.upload_requests import RecordingQueue, _staged_session  # noqa: F401

from onolys_api.external.firestore.doc import utcnow
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.state import transition_plan
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.limits import LimitDefaults, utc_month
from onolys_api.utils import paths
from onolys_api.utils.errors import ApiError

api = session_requests.api
repo = session_requests.repo

pytestmark = pytest.mark.unit


def _runs(repo) -> int:
    return usage_docs.get_usage_month(repo, UID, utc_month()).runs


def _set_runs(repo, n: int) -> None:
    repo.client.document(paths.usage_month(UID, utc_month())).set(
        {"uid": UID, "month": utc_month(), "runs": n}
    )


async def test_audio_complete_below_cap_charges_once_even_when_repeated(settings, repo, blobs):
    app, c, sid, _ = await _staged_session(settings, repo, blobs, tiny_wav())
    app.state.queue = RecordingQueue()
    url = f"/v1/sessions/{sid}/audio/complete"
    assert (await c.post(url, headers=alice_headers())).status_code == 202
    assert (await c.post(url, headers=alice_headers())).status_code == 202  # repeat in validating
    await c.aclose()
    session = sessions_docs.get_session(repo, UID, sid)
    assert session.state == "validating"
    assert session.charge.state == "held" and session.charge.units == 1
    assert _runs(repo) == 1


async def test_audio_complete_at_cap_is_429_and_state_unchanged(settings, repo, blobs):
    _set_runs(repo, 10)
    app, c, sid, _ = await _staged_session(settings, repo, blobs, tiny_wav())
    app.state.queue = q = RecordingQueue()
    r = await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    await c.aclose()
    assert r.status_code == 429 and r.json()["details"][0]["code"] == "monthly_cap_reached"
    session = sessions_docs.get_session(repo, UID, sid)
    assert session.state == "uploading" and session.charge is None
    assert _runs(repo) == 10 and q.payloads == []


async def test_interview_linked_session_is_not_charged(settings, repo, blobs):
    _set_runs(repo, 10)  # even a full month cannot refuse it
    iid = interview(repo)
    app, c, sid, _ = await _staged_session(settings, repo, blobs, tiny_wav())
    app.state.queue = RecordingQueue()
    sessions_docs.update_session(repo, UID, sid, {"interview_id": iid})
    r = await c.post(f"/v1/sessions/{sid}/audio/complete", headers=alice_headers())
    await c.aclose()
    assert r.status_code == 202
    session = sessions_docs.get_session(repo, UID, sid)
    assert session.state == "validating" and session.charge is None
    assert _runs(repo) == 10


def test_two_concurrent_submits_at_nine_of_ten_charge_one(repo, blobs):
    _set_runs(repo, 9)
    sids = ["a" * 32, "b" * 32]
    for sid in sids:
        sessions_docs.create_session(
            repo, UID, sid,
            SessionDoc(uid=UID, state="uploading", created_at=utcnow(), updated_at=utcnow()),
            SessionStatusDoc(uid=UID, state="uploading", updated_at=utcnow()),
        )
    defaults = LimitDefaults(eval_month=10, interview_month=5)

    def submit(sid):
        try:
            sessions_lifecycle.transition_session(
                repo, UID, sid, transition_plan(to="validating", step="validate"), charge=defaults
            )
            return "ok"
        except ApiError as e:
            return (e.status, e.details[0]["code"])

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, sids))
    assert sorted(results, key=str) == sorted(["ok", (429, "monthly_cap_reached")], key=str)
    assert _runs(repo) == 10
    states = sorted(sessions_docs.get_session(repo, UID, s).state for s in sids)
    assert states == ["uploading", "validating"]
