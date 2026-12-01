"""Direct transcript upload follows the existing speaker and first-run gates."""

import json

import pytest
from helpers.auth import emulator_token
from helpers.cards import valid_card
from helpers.transcript_upload import WORDS, auth_headers, create, document, upload
from helpers.transcript_upload import queue as queue

from onolys_api.data import docs as data_docs
from onolys_api.data.models import transcript_sha256
from onolys_api.data.store import NotFoundError
from onolys_api.sessions import lifecycle as sessions_lifecycle
from onolys_api.usage import docs as usage_docs
from onolys_api.usage import limits as caps

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", ["json", "tc", "named", "partial"])
async def test_upload_gate_and_normalized_storage(client, app, queue, kind):
    sid = await create(client)
    if kind in ("tc", "named"):
        labels = ("T", "C") if kind == "tc" else ("Therapist", "Client")
        body, media = f"{labels[0]}: {WORDS}\n{labels[1]}: {WORDS}", "text/plain"
    else:
        doc = document()
        if kind == "partial":
            doc["turns"][1].pop("role")
        body, media = json.dumps(doc), "application/json"
    r = await upload(client, sid, body, media)
    assert r.status_code == 202, r.text
    assert r.json()["session"]["status"] == "awaiting_input"
    s = data_docs.get_session(app.state.db, "upload-user", sid)
    assert s.transcript_ready
    assert s.speaker_confirmed == (kind in ("json", "tc"))
    assert s.clinician_speaker == ({"json": "Therapist", "tc": "T"}.get(kind))
    assert s.stt is None
    assert s.language == "auto"
    t = data_docs.get_transcript(app.state.db, "upload-user", sid, "current").transcript
    assert t.language is None and len(t.turns) == 2
    assert not queue.calls
    assert usage_docs.get_usage(app.state.db, "upload-user", caps.utc_date()).runs == 0


@pytest.mark.parametrize("large_body", [False, True])
@pytest.mark.parametrize(
    "requested,declared,session_language,run_language",
    [("auto", None, "auto", "auto"), ("auto", "fr", "fr", "fr"), ("de", "fr", "de", "fr")],
)
async def test_upload_persists_hash_and_effective_language(
    client, app, queue, large_body, requested, declared, session_language, run_language
):
    sid = await create(client, language=requested)
    doc = document()
    doc["language"] = declared
    if large_body:
        # Stay within the upload word limit while exceeding inline byte storage.
        doc["turns"] = [
            {**doc["turns"][i % 2], "id": f"t{i}", "text": "é" * 10_000 + " word"}
            for i in range(30)
        ]
    response = await upload(client, sid, json.dumps(doc, ensure_ascii=False))
    assert response.status_code == 202, response.text
    raw = data_docs.get_transcript(app.state.db, "upload-user", sid, "current", resolve=False)
    resolved = data_docs.get_transcript(app.state.db, "upload-user", sid, "current")
    assert (raw.pointer is not None) == large_body
    assert data_docs.get_session(app.state.db, "upload-user", sid).language == session_language
    assert raw.language == run_language
    assert raw.sha256 == transcript_sha256(resolved.transcript)


@pytest.mark.parametrize("before", [True, False])
async def test_first_run_accounts_exact_n_runs(client, app, queue, before):
    sid = await create(client, n_runs=3)
    url = f"/v1/sessions/{sid}/rating"
    if before:
        assert (
            await client.put(url, headers=auth_headers(), json={"final": True, "card": valid_card()})
        ).status_code == 202
    r = await upload(client, sid, json.dumps(document()))
    assert r.status_code == 202, r.text
    if not before:
        assert (
            await client.put(url, headers=auth_headers(), json={"final": True, "card": valid_card()})
        ).status_code == 202
    s = data_docs.get_session(app.state.db, "upload-user", sid)
    assert s.state == "running" and s.first_run_id
    assert len(queue.calls) == 1 and queue.calls[0].kind == "run"
    assert usage_docs.get_usage(app.state.db, "upload-user", caps.utc_date()).runs == 3
    again = await upload(client, sid, json.dumps(document()))
    assert again.status_code == 409
    assert usage_docs.get_usage(app.state.db, "upload-user", caps.utc_date()).runs == 3


async def test_named_upload_waits_for_speaker_confirmation(client, app, queue):
    sid = await create(client)
    await client.put(
        f"/v1/sessions/{sid}/rating", headers=auth_headers(), json={"final": True, "card": valid_card()}
    )
    assert (
        await upload(client, sid, f"Pat: {WORDS}\nSam: {WORDS}", "text/plain")
    ).status_code == 202
    assert not queue.calls
    r = await client.post(
        f"/v1/sessions/{sid}/speakers/confirm", headers=auth_headers(), json={"clinician_speaker": "Pat"}
    )
    assert r.status_code == 202 and r.json()["session"]["status"] == "running"
    assert usage_docs.get_usage(app.state.db, "upload-user", caps.utc_date()).runs == 1


async def test_daily_cap_holds_upload(client, app, queue):
    app.state.settings = app.state.settings.model_copy(update={'session_cap_day': 0})
    sid = await create(client)
    await client.put(
        f"/v1/sessions/{sid}/rating", headers=auth_headers(), json={"final": True, "card": valid_card()}
    )
    r = await upload(client, sid, json.dumps(document()))
    assert r.status_code == 202, r.text
    s = data_docs.get_session(app.state.db, "upload-user", sid)
    assert s.state == "awaiting_input" and s.error.code == "daily_cap_reached"
    assert not queue.calls
    assert usage_docs.get_usage(app.state.db, "upload-user", caps.utc_date()).runs == 0


@pytest.mark.parametrize(
    "body,media,code,field",
    [
        ("", "text/plain", "empty_transcript", "turns"),
        ("{}", "application/json", "transcript_invalid", "turns"),
        ("{secret", "application/json", "transcript_invalid", "$"),
        ("\xff", "text/plain", "transcript_invalid", "$"),
        ("T: short", "text/plain", "empty_transcript", "turns"),
        ("x" * (1024 * 1024 + 1), "text/plain", "transcript_too_large", "$"),
        (
            json.dumps(
                {"turns": [{"id": str(i), "speaker": "s", "text": "x"} for i in range(5001)]}
            ),
            "application/json",
            "transcript_invalid",
            "turns",
        ),
        (
            json.dumps({"turns": [{"id": "1", "speaker": "s", "text": "x" * 20001}]}),
            "application/json",
            "transcript_invalid",
            "turns/0/text",
        ),
        (
            json.dumps(
                {"turns": [{"id": str(i), "speaker": str(i), "text": WORDS} for i in range(9)]}
            ),
            "application/json",
            "transcript_invalid",
            "turns",
        ),
    ],
)
async def test_invalid_uploads_leave_session_created(client, app, queue, body, media, code, field):
    sid = await create(client)
    body = body.encode("latin1") if body == "\xff" else body
    r = await upload(client, sid, body, media)
    assert r.status_code == (413 if code == "transcript_too_large" else 422), r.text
    detail = r.json()["details"][0]
    assert detail["code"] == code and detail["field"] == field and detail["issue"]
    assert "secret" not in r.text
    assert data_docs.get_session(app.state.db, "upload-user", sid).state == "created"
    with pytest.raises(NotFoundError):
        data_docs.get_transcript(app.state.db, "upload-user", sid, "current")
    assert not queue.calls


async def test_two_clinicians_rejected(client, queue):
    sid = await create(client)
    doc = document()
    doc["turns"][1]["role"] = "clinician"
    r = await upload(client, sid, json.dumps(doc))
    assert r.status_code == 422 and r.json()["details"][0]["code"] == "transcript_invalid"


@pytest.mark.parametrize("extra_role", ["client", None])
async def test_conflicting_roles_rejected_even_with_unlabeled_turns(client, app, queue, extra_role):
    sid = await create(client)
    doc = document()
    doc["turns"].append({**doc["turns"][0], "id": "t3", "role": "client"})
    doc["turns"][1]["role"] = extra_role
    response = await upload(client, sid, json.dumps(doc))
    assert response.status_code == 422, response.text
    detail = response.json()["details"][0]
    assert (detail["code"], detail["field"], detail["issue"]) == (
        "transcript_invalid", "turns", "invalid",
    )
    assert not data_docs.get_session(app.state.db, "upload-user", sid).transcript_ready
    with pytest.raises(NotFoundError):
        data_docs.get_transcript(app.state.db, "upload-user", sid, "current")
    assert not queue.calls


async def test_auth_owner_media_and_state(client, app, queue):
    sid = await create(client)
    url = f"/v1/sessions/{sid}/transcript"
    assert (await client.put(url, content="x")).status_code == 401
    assert (
        await upload(client, sid, "x", headers={"Authorization": "Bearer " + emulator_token('other')})
    ).status_code == 404
    assert (await upload(client, sid, "x", "application/pdf")).status_code == 415
    data_docs.update_session(app.state.db, "upload-user", sid, {"state": "uploading"})
    assert (await upload(client, sid, json.dumps(document()))).status_code == 409


async def test_streamed_body_limit_never_stores_valid_prefix(client, app, queue):
    sid = await create(client)

    async def chunks():
        yield json.dumps(document()).encode()
        yield b" " * (1024 * 1024)

    r = await upload(client, sid, chunks())
    assert r.status_code == 413 and r.json()["details"][0]["code"] == "transcript_too_large"
    assert not data_docs.get_session(app.state.db, "upload-user", sid).transcript_ready
    with pytest.raises(NotFoundError):
        data_docs.get_transcript(app.state.db, "upload-user", sid, "current")


async def test_exact_body_limit_is_accepted(client, queue):
    sid = await create(client)
    body = json.dumps(document()).encode()
    body += b" " * (1024 * 1024 - len(body))
    r = await upload(client, sid, body)
    assert r.status_code == 202, r.text


async def test_deeply_nested_json_is_a_safe_input_error(client, queue):
    sid = await create(client)
    r = await upload(client, sid, "[" * 10000 + "]" * 10000)
    assert r.status_code == 422
    assert r.json()["details"][0]["code"] == "transcript_invalid"


async def test_racing_transcript_put_cannot_overwrite_the_winner(monkeypatch, client, app, queue):
    """A competing PUT commits between the `created` check and the write."""
    from onolys_api.sessions.state import advance
    from onolys_api.transcription.transcript import validate_transcript_input

    repo = app.state.db
    sid = await create(client)
    winner = validate_transcript_input({"turns": [
        {"id": "t1", "speaker": "A", "text": "winner " * 60, "role": "clinician"},
        {"id": "t2", "speaker": "B", "text": "other " * 60, "role": "client"},
    ]})  # fmt: skip
    fired = []

    def race_once():
        if not fired:
            fired.append(1)
            data_docs.put_transcript(repo, "upload-user", sid, "current", winner)
            advance(repo, "upload-user", sid, to="awaiting_input", step=None)

    for module, name in ((data_docs, "put_transcript"), (sessions_lifecycle, "transition_session")):
        real = getattr(module, name)

        def wrapped(*a, _real=real, **kw):
            race_once()
            return _real(*a, **kw)

        monkeypatch.setattr(module, name, wrapped)
    r = await upload(client, sid, json.dumps(document()))
    assert r.status_code == 409, r.text
    t = data_docs.get_transcript(repo, "upload-user", sid, "current").transcript
    assert t.turns[0].text.startswith("winner")  # the loser did not overwrite it


def _timed(minutes):
    """Two timed turns covering `minutes` in total."""
    half = minutes * 30_000
    doc = document()
    doc["turns"][0].update(start_ms=0, end_ms=half)
    doc["turns"][1].update(start_ms=half, end_ms=2 * half)
    return doc


@pytest.mark.parametrize("span", [{"start_ms": 0, "end_ms": 60_000}, {"start_turn": 0, "end_turn": 1}])
async def test_a_valid_coded_span_at_session_input_is_stored_and_accepted(client, app, queue, span):
    sid = await create(client, coded_span=span)
    r = await upload(client, sid, json.dumps(_timed(40)))
    assert r.status_code == 202, r.text
    stored = data_docs.get_session(app.state.db, "upload-user", sid).coded_span
    assert stored.model_dump(exclude_none=True) == span


@pytest.mark.parametrize("span", [
    {"start_ms": 5000, "end_ms": 5000}, {"start_ms": 9000, "end_ms": 1000},
    {"start_turn": 3, "end_turn": 1}, {"start_ms": 0}, {"start_ms": 0, "end_ms": 1, "start_turn": 0, "end_turn": 1},
])
async def test_an_inverted_or_incomplete_coded_span_is_invalid_coded_span(client, span):
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"coded_span": span})
    assert r.status_code == 422
    assert r.json()["details"][0]["code"] == "invalid_coded_span"


async def test_an_over_limit_coded_portion_is_session_too_long_and_a_narrow_span_is_not(client):
    long = json.dumps(_timed(40))
    wide = await create(client, coded_span={"start_ms": 0, "end_ms": 26 * 60_000})
    r = await upload(client, wide, long)
    assert (r.status_code, r.json()["details"][0]["code"]) == (422, "session_too_long")
    edge = await create(client, coded_span={"start_ms": 0, "end_ms": 25 * 60_000})
    assert (await upload(client, edge, long)).status_code == 202
    whole = await create(client)
    r = await upload(client, whole, long)
    assert (r.status_code, r.json()["details"][0]["code"]) == (422, "session_too_long")


async def test_the_published_coded_limits_are_the_engine_limits(client):
    """Pin `constants.CODED_MAX_*` (served by /upload-limits) to what the engine enforces."""
    from onolys_api import constants

    assert constants.CODED_MAX_DURATION_S == 25 * 60
    edge = {"turns": [{"id": "t1", "speaker": "A", "text": " ".join(["w"] * (constants.CODED_MAX_WORDS - 1)), "role": "clinician"},
                      {"id": "t2", "speaker": "B", "text": "w", "role": "client"}]}
    assert (await upload(client, await create(client), json.dumps(edge))).status_code == 202
    edge["turns"][1]["text"] = "w w"
    r = await upload(client, await create(client), json.dumps(edge))
    assert (r.status_code, r.json()["details"][0]["code"]) == (422, "session_too_long")
