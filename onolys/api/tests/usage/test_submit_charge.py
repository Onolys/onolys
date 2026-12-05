"""The upload unit is charged in the same transaction as the submit state change."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import session_requests
from helpers.audio import alice_headers, tiny_wav
from helpers.session_requests import UID, interview, new_session, put_txt
from helpers.transcript_upload import document
from helpers.upload_requests import RecordingQueue, _staged_session  # noqa: F401

from onolys_api.external.firestore.doc import utcnow
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.sessions.inputs import store_transcript, transcript_upload_session
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.state import transition_plan
from onolys_api.usage import docs as usage_docs
from onolys_api.usage.limits import LimitDefaults, utc_month
from onolys_api.utils import paths
from onolys_api.utils.errors import ApiError
from onolys_api.utils.transcript_input import decode_transcript

api = session_requests.api
repo = session_requests.repo

pytestmark = pytest.mark.unit


def _runs(repo) -> int:
    return usage_docs.get_usage_month(repo, UID, utc_month()).runs


def _set_runs(repo, n: int) -> None:
    repo.client.document(paths.usage_month(UID, utc_month())).set(
        {"uid": UID, "month": utc_month(), "runs": n}
    )


async def test_transcript_put_below_cap_charges_n_runs(api, repo):
    sid = await new_session(api, n_runs=3)
    assert (await put_txt(api, sid)).status_code == 202
    session = sessions_docs.get_session(repo, UID, sid)
    assert session.state == "awaiting_input"
    assert session.charge.model_dump() == {"month": utc_month(), "units": 3, "state": "held"}
    assert _runs(repo) == 3


async def test_transcript_put_at_cap_is_429_and_writes_nothing(api, repo):
    _set_runs(repo, 10)
    sid = await new_session(api)
    r = await put_txt(api, sid)
    assert r.status_code == 429
    assert r.json()["details"][0]["code"] == "monthly_cap_reached"
    session = sessions_docs.get_session(repo, UID, sid)
    assert session.state == "created" and session.charge is None and not session.transcript_ready
    assert _runs(repo) == 10


async def test_transcript_put_that_does_not_fit_is_refused(api, repo):
    _set_runs(repo, 8)
    sid = await new_session(api, n_runs=3)
    assert (await put_txt(api, sid)).status_code == 429
    assert _runs(repo) == 8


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
    transcript, clinician = decode_transcript(json.dumps(document(False)).encode(), "application/json")
    sids = ["a" * 32, "b" * 32]
    for sid in sids:
        sessions_docs.create_session(
            repo, UID, sid, SessionDoc(uid=UID, created_at=utcnow(), updated_at=utcnow()),
            SessionStatusDoc(uid=UID, updated_at=utcnow()),
        )
    defaults = LimitDefaults(eval_day=99, interview_day=99, eval_month=10, interview_month=5)

    def submit(sid):
        try:
            session = transcript_upload_session(repo, UID, sid)
            store_transcript(
                repo, blobs, UID, sid, session, transcript, clinician,
                transition_plan=transition_plan,
                transition_session=sessions_lifecycle.transition_session, charge=defaults,
            )
            return "ok"
        except ApiError as e:
            return (e.status, e.details[0]["code"])

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(submit, sids))
    assert sorted(results, key=str) == sorted(["ok", (429, "monthly_cap_reached")], key=str)
    assert _runs(repo) == 10
    states = sorted(sessions_docs.get_session(repo, UID, s).state for s in sids)
    assert states == ["awaiting_input", "created"]
