"""PUT /transcript detects the clinician before the charge: a failure costs nothing."""

import json

import pytest
from helpers.cards import valid_card
from helpers.transcript_upload import WORDS, auth_headers, create, document, upload
from helpers.transcript_upload import queue as queue
from helpers.transcription import CountingLLM
from onolys_engine import LLMBadOutput, LLMCreditsExhausted, LLMUnavailable

from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import inputs
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps
from onolys_api.utils import paths

pytestmark = pytest.mark.unit

UID = "upload-user"
NAMED = f"Pat: {WORDS}\nSam: {WORDS}"


@pytest.fixture
def llm(monkeypatch):
    fake = CountingLLM()
    monkeypatch.setattr(inputs, "detection_llm", lambda *a, **k: fake)
    return fake


async def _rate(client, sid):
    r = await client.put(
        f"/v1/sessions/{sid}/rating", headers=auth_headers(), json={"final": True, "card": valid_card()}
    )
    assert r.status_code == 202, r.text


def _runs(app) -> int:
    return usage_docs.get_usage_month(app.state.db, UID, caps.utc_month()).runs


async def test_success_stores_roles_and_starts_run(client, app, queue, llm):
    sid = await create(client)
    await _rate(client, sid)
    r = await upload(client, sid, NAMED, "text/plain")
    assert r.status_code == 202, r.text
    assert r.json()["session"]["status"] == "running"
    s = sessions_docs.get_session(app.state.db, UID, sid)
    assert s.clinician_speaker in ("Pat", "Sam")
    raw = app.state.db.client.document(paths.session(sid)).get().to_dict()
    assert raw["clinician_detection"]["speaker"] == s.clinician_speaker
    assert llm.calls == 1 and len(queue.calls) == 1 and _runs(app) == 1


async def test_busy_user_queues_the_run(client, app, queue, llm):
    first = await create(client)  # a really running session holds the user's only slot
    await _rate(client, first)
    assert (await upload(client, first, json.dumps(document()))).status_code == 202
    sid = await create(client)
    await _rate(client, sid)
    r = await upload(client, sid, NAMED, "text/plain")
    assert r.status_code == 202, r.text
    assert r.json()["session"]["status"] == "queued"
    assert len(queue.calls) == 1  # only the first session's run
    assert llm.calls == 1 and _runs(app) == 2


@pytest.mark.parametrize(
    "error,status,code",
    [
        (LLMUnavailable("down"), 503, "upstream_unavailable"),
        (LLMBadOutput("bad"), 502, "clinician_detection_failed"),
        (LLMCreditsExhausted("402"), 502, "provider_credits_exhausted"),
    ],
)
async def test_detection_failure_writes_and_charges_nothing(
    client, app, queue, monkeypatch, error, status, code
):
    fake = CountingLLM(fail=error)
    monkeypatch.setattr(inputs, "detection_llm", lambda *a, **k: fake)
    sid = await create(client)
    r = await upload(client, sid, NAMED, "text/plain")
    assert r.status_code == status, r.text
    assert r.json()["details"][0]["code"] == code
    s = sessions_docs.get_session(app.state.db, UID, sid)
    assert s.state == "created" and not s.transcript_ready and s.clinician_speaker is None
    assert _runs(app) == 0 and not queue.calls

    # the failed upload leaves the session open: a retry with a working model succeeds
    fake.fail = None
    assert (await upload(client, sid, NAMED, "text/plain")).status_code == 202
    assert _runs(app) == 1


async def test_fully_roled_upload_makes_no_llm_call(client, app, queue, llm):
    sid = await create(client)
    r = await upload(client, sid, json.dumps(document()))
    assert r.status_code == 202, r.text
    assert llm.calls == 0
    assert sessions_docs.get_session(app.state.db, UID, sid).clinician_speaker == "Therapist"


async def test_single_speaker_is_422_and_free(client, app, queue, llm):
    sid = await create(client)
    r = await upload(client, sid, f"Pat: {WORDS}\nPat: {WORDS}", "text/plain")
    assert r.status_code == 422, r.text
    assert r.json()["details"][0]["code"] == "speakers_not_separated"
    assert llm.calls == 0 and _runs(app) == 0
    assert sessions_docs.get_session(app.state.db, UID, sid).state == "created"


async def test_upload_does_not_run_check_transcript(client, app, queue, llm, monkeypatch):
    from onolys_api.transcription import transcribe

    def boom(*a, **k):
        raise AssertionError("check_transcript must not run on uploads")

    monkeypatch.setattr(transcribe, "check_transcript", boom)
    sid = await create(client)
    # tiny second speaker: check_transcript's 10% share rule would reject it
    body = f"Pat: {WORDS} {WORDS} {WORDS}\nSam: ok"
    assert (await upload(client, sid, body, "text/plain")).status_code == 202


async def test_over_cap_upload_is_429_with_zero_llm_calls(client, app, queue, llm):
    app.state.db.client.document(paths.document("users", UID)).set(
        {"limits": {"eval": {"month": 1}}}, merge=True
    )
    first = await create(client)
    assert (await upload(client, first, json.dumps(document()))).status_code == 202  # uses the 1
    sid = await create(client)
    for _ in range(2):  # repeated uploads never reach the model
        r = await upload(client, sid, NAMED, "text/plain")
        assert r.status_code == 429, r.text
        assert r.json()["details"][0]["code"] == "monthly_cap_reached"
    assert llm.calls == 0 and _runs(app) == 1


async def test_detection_failure_shows_only_the_generic_message(client, app, queue, monkeypatch):
    from onolys_api.tasks.errors import PUBLIC_MESSAGES

    fake = CountingLLM(fail=LLMBadOutput("bad"))
    monkeypatch.setattr(inputs, "detection_llm", lambda *a, **k: fake)
    r = await upload(client, await create(client), NAMED, "text/plain")
    assert r.json()["details"][0]["message"] == PUBLIC_MESSAGES["clinician_detection_failed"]
