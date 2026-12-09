"""Multipart upload of transcripts, text and gold: persistence, limits and validation."""

import json

import pytest
from helpers.app import AUTH, client
from helpers.uploads import gold, transcript, upload
from onolys_engine import MAX_CHANGE_GOAL_CHARS

from onolys_eval_backend.constants import MAX_BODY_BYTES, MAX_GOLD_BYTES
from onolys_eval_backend.uploads.common import read_json


@pytest.mark.parametrize(
    "name,mime,data",
    [
        ("session.json", "application/json", None),
        ("session.txt", "text/plain", ("T: " + "hello " * 55 + "\nC: yes").encode()),
    ],
)
def test_transcripts_persist_v1_and_infer_roles(services, name, mime, data):
    c = client(services=services)
    response = upload(c, name, data, mime, data={"change_goal": "test goal", "language": "en"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready" and not body["has_gold"]
    saved = services.repository.get_upload(body["upload_id"])
    assert saved["created_by"] == "alice@example.com"
    assert saved["owner_uid"] == "alice"
    assert saved["change_goal"] == "test goal"
    actual = read_json(services.session_bucket, saved["transcript_path"])
    assert actual["turns"][0]["role"] == "clinician"
    assert services.enqueued == []
    assert c.get(f"/v1/uploads/{body['upload_id']}", headers=AUTH).json() == body


def test_unknown_speakers_need_observed_pick(services):
    c = client(services=services)
    body = upload(c, raw=json.dumps(transcript(False)).encode()).json()
    assert body["status"] == "awaiting_speakers"
    assert body["speakers"][0] == {"speaker": "T", "samples": [transcript()["turns"][0]["text"]]}
    path = f"/v1/uploads/{body['upload_id']}/speakers"
    assert c.post(path, headers=AUTH, json={"clinician_speaker": "invented"}).status_code == 422
    assert c.post(path, headers=AUTH, json={"clinician_speaker": "T"}).json()["status"] == "ready"
    saved = services.repository.get_upload(body["upload_id"])
    assert read_json(services.session_bucket, saved["transcript_path"])["turns"][1]["role"] == "client"


def test_conflicting_speaker_roles_reject_transcript_upload_before_writes(services):
    data = transcript()
    data["turns"].append({**data["turns"][0], "id": "t3", "role": "client"})
    response = upload(client(services=services), raw=json.dumps(data).encode())
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "transcript_invalid"
    assert error["message"] == "The transcript could not be read."
    assert services.session_bucket.list_keys("") == [] and services.enqueued == []


@pytest.mark.parametrize(
    "name,mime,data,extra,status",
    [
        ("x.exe", "application/octet-stream", b"bad", {}, 415),
        ("x.json", "application/json", b"secret bad json", {}, 422),
        ("x.json", "application/json", None, {"coded_span": '{"start_turn":0,"end_turn":99}'}, 422),
    ],
)
def test_invalid_upload_has_no_writes(services, name, mime, data, extra, status):
    response = upload(client(services=services), name, data, mime, data=extra)
    assert response.status_code == status
    assert "secret" not in response.text
    assert services.session_bucket.list_keys("") == [] and services.enqueued == []


def test_bad_gold_before_any_write(services):
    c = client(services=services)
    response = c.post(
        "/v1/uploads",
        headers=AUTH,
        files={
            "file": ("ok.json", json.dumps(transcript()), "application/json"),
            "gold": ("gold.json", b'{"PHI":"secret"}', "application/json"),
        },
    )
    assert response.status_code == 422 and "secret" not in response.text
    assert services.session_bucket.list_keys("") == [] and services.enqueued == []


def test_body_and_file_limits(services, monkeypatch):
    from onolys_eval_backend.uploads import direct, validation

    monkeypatch.setattr(validation, "MAX_BODY_BYTES", 100)
    response = upload(client(services=services))
    assert response.status_code == 413
    assert services.session_bucket.list_keys("") == []
    monkeypatch.setattr(validation, "MAX_BODY_BYTES", 100000)
    monkeypatch.setattr(direct, "MAX_TRANSCRIPT_BYTES", 10)
    assert upload(client(services=services)).status_code == 413
    assert services.session_bucket.list_keys("") == []


@pytest.mark.parametrize("invalid", [None, "id", "span"])
def test_gold_validates_ids_and_span_before_writes(services, invalid):
    data = gold()
    if invalid == "id":
        data["utterance_codes"][0]["turn_id"] = "unknown"
    if invalid == "span":
        data["coded_span"]["end_turn"] = 999
    response = client(services=services).post(
        "/v1/uploads",
        headers=AUTH,
        files={
            "file": ("session.json", json.dumps(transcript()), "application/json"),
            "gold": ("gold.json", json.dumps(data), "application/json"),
        },
    )
    if invalid:
        assert response.status_code == 422
        assert services.session_bucket.list_keys("") == []
    else:
        assert response.status_code == 200
        assert response.json()["has_gold"] is True
        saved = services.repository.get_upload(response.json()["upload_id"])
        assert read_json(services.session_bucket, saved["gold_path"])["schema"] == "gold.v1"


def test_malformed_multipart_has_no_writes(services):
    response = client(services=services).post(
        "/v1/uploads",
        headers={**AUTH, "Content-Type": "multipart/form-data; charset=utf-8"},
        content=b"missing boundary",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameters"
    assert services.session_bucket.list_keys("") == []


def test_oversized_gold_has_no_writes(services):
    response = client(services=services).post(
        "/v1/uploads",
        headers=AUTH,
        files={
            "file": ("session.json", json.dumps(transcript()), "application/json"),
            "gold": ("gold.json", b" " * (MAX_GOLD_BYTES + 1), "application/json"),
        },
    )
    assert response.status_code == 413
    assert response.json()["error"] == {
        "code": "body_too_large", "message": "Request body too large."
    }
    assert services.session_bucket.list_keys("") == []


def test_streamed_body_limit_without_content_length(services):
    chunks = [
        b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="x.txt"\r\n',
        b"Content-Type: text/plain\r\n\r\n",
        b"x" * MAX_BODY_BYTES,
        b"\r\n--boundary--\r\n",
    ]
    response = client(services=services).post(
        "/v1/uploads",
        headers={**AUTH, "Content-Type": "multipart/form-data; boundary=boundary"},
        content=iter(chunks),
    )
    assert response.status_code == 413
    assert response.json()["error"]["message"] == "Request body too large."
    assert services.session_bucket.list_keys("") == []


def test_named_text_speakers_and_explicit_span(services):
    raw = ("Alex: " + "actual words " * 30 + "\nMorgan: yes").encode()
    response = upload(
        client(services=services),
        "session.txt",
        raw,
        "text/plain",
        data={"coded_span": '{"start_turn": 0, "end_turn": 1}'},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "awaiting_speakers"
    assert [row["speaker"] for row in body["speakers"]] == ["Alex", "Morgan"]
    assert services.repository.get_upload(body["upload_id"])["coded_span"] == {
        "start_turn": 0,
        "end_turn": 1,
    }


def test_change_goal_limit_matches_run_request(services):
    c = client(services=services)
    assert upload(c, data={"change_goal": "g" * MAX_CHANGE_GOAL_CHARS}).status_code == 200
    assert upload(c, data={"change_goal": "g" * (MAX_CHANGE_GOAL_CHARS + 1)}).status_code == 422


@pytest.mark.parametrize(
    "name,mime,raw",
    [
        ("x.wav", "audio/wav", b"RIFF1234WAVEdata"),
        ("x.mp3", "audio/mpeg", b"ID3abc"),
        ("x.m4a", "audio/mp4", b"1234ftyp"),
        ("x.webm", "audio/webm", bytes.fromhex("1a45dfa3")),
        ("x.ogg", "audio/ogg", b"OggS"),
    ],
)
def test_multipart_rejects_recordings_without_writes(services, name, mime, raw):
    before = {doc.id for doc in services.repository.uploads.stream()}
    response = upload(client(services=services), name, raw, mime)
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"
    assert {doc.id for doc in services.repository.uploads.stream()} == before
    assert services.session_bucket.list_keys("") == [] and services.enqueued == []


def test_rejection_message_is_the_registry_text_and_detail_is_only_logged(services, caplog):
    data = transcript()
    data["turns"].append({**data["turns"][0], "id": "t3", "role": "client"})
    with caplog.at_level("WARNING"):
        response = upload(client(services=services), raw=json.dumps(data).encode())
    error = response.json()["error"]
    assert error["message"] == "The transcript could not be read."
    assert "detail" not in error and "belong to the clinician" not in response.text
    assert set(error) == {"code", "message"}
    (record,) = [r for r in caplog.records if r.getMessage() == "api_error"]
    assert "belong to the clinician" in record.fields["detail"]
