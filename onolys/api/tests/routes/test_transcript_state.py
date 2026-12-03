"""Upload state."""


import pytest
from helpers import session_requests
from helpers.session_requests import UID, interview, new_session, put_txt

from onolys_api.sessions import docs as sessions_docs

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_transcript_without_language_keeps_the_session_language(api, repo):
    sid = await new_session(api, language="de")
    assert (await put_txt(api, sid)).status_code == 202
    assert sessions_docs.get_session(repo, UID, sid).language == "de"


async def test_transcript_without_language_keeps_auto(api, repo):
    sid = await new_session(api)  # language "auto"
    assert (await put_txt(api, sid)).status_code == 202
    assert sessions_docs.get_session(repo, UID, sid).language == "auto"


async def test_transcript_put_refused_for_interview_session(api, repo):
    iid = interview(repo)
    sid = await new_session(api, interview_id=iid)
    r = await put_txt(api, sid)
    assert r.status_code == 409
    s = sessions_docs.get_session(repo, UID, sid)
    assert s.state == "created" and not s.transcript_ready


async def test_transcript_only_session_gets_started_at_and_excludes_input_wait(api, repo):
    sid = await new_session(api)
    assert sessions_docs.get_status(repo, UID, sid).started_at is None
    assert (await put_txt(api, sid)).status_code == 202
    st = sessions_docs.get_status(repo, UID, sid)
    assert st.state == "awaiting_input" and st.started_at is not None
    assert st.waited_ms == 0
