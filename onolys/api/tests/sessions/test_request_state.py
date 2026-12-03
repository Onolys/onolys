"""Request state."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID, alice_headers, new_session, put_txt

from onolys_api.sessions import docs as sessions_docs

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_confirm_speakers_refused_in_report_ready(api, repo):
    sid = await new_session(api)
    assert (await put_txt(api, sid)).status_code == 202
    sessions_docs.update_session(repo, UID, sid, {"state": "report_ready", "clinician_speaker": "Therapist"})
    r = await api.post(
        f"/v1/sessions/{sid}/speakers/confirm", headers=alice_headers(),
        json={"clinician_speaker": "Client"},
    )
    assert r.status_code == 409 and r.json()["details"][0]["code"] == "invalid_state"
    assert sessions_docs.get_session(repo, UID, sid).clinician_speaker == "Therapist"


async def test_idempotent_replay_ignores_volatile_client_info(api, repo):
    h = {**alice_headers(), "Idempotency-Key": "k1"}
    a = await api.post("/v1/sessions", headers=h, json={"client": {"web_version": "1.0"}})
    b = await api.post("/v1/sessions", headers=h, json={"client": {"web_version": "2.0"}})
    assert b.status_code == 202, b.text
    assert b.headers["Idempotent-Replayed"] == "true" and a.json() == b.json()
    c = await api.post("/v1/sessions", headers=h, json={"title": "other"})
    assert c.status_code == 409  # a real body change still conflicts
