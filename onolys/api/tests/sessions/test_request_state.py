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
