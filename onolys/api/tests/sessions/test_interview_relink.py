"""Interview relink."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID, alice_headers, interview

from onolys_api.sessions import docs as sessions_docs

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_relinking_an_interview_in_upload_phase_returns_the_same_session(api, repo):
    iid = interview(repo)
    first = await api.post("/v1/sessions", headers=alice_headers(), json={"interview_id": iid})
    again = await api.post("/v1/sessions", headers=alice_headers(), json={"interview_id": iid})
    assert first.status_code == 202 and again.status_code == 202, again.text
    assert again.json()["session"]["id"] == first.json()["session"]["id"]
    assert len(sessions_docs.list_sessions(repo, UID).items) == 1


async def test_relinking_after_the_session_left_upload_phase_stays_a_conflict(api, repo):
    iid = interview(repo)
    sid = (await api.post("/v1/sessions", headers=alice_headers(), json={"interview_id": iid})).json()[
        "session"
    ]["id"]
    sessions_docs.update_session(repo, UID, sid, {"state": "running"})
    r = await api.post("/v1/sessions", headers=alice_headers(), json={"interview_id": iid})
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "conflict"
