"""Every eval failure carries a registry code and message; the detail is only logged."""

import json
import logging

import pytest
from fastapi import HTTPException
from helpers.app import AUTH, client
from helpers.errors import assert_registry_error
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.errors import error
from onolys_eval_backend.logs import configure_logging

SECRET = "SECRET-REQUEST-TEXT"


def _api_errors(caplog):
    return [r for r in caplog.records if r.getMessage() == "api_error"]


@pytest.mark.parametrize(
    ("request_kwargs", "code", "detail_part"),
    [
        pytest.param(
            {"method": "GET", "url": "/v1/engine/changelog", "params": {"after": 4, "upto": 3}},
            ErrorCode.INVALID_PARAMETERS, "after 4 must be less than upto 3",
            id="engine_changelog",
        ),
        pytest.param(
            {"method": "POST", "url": "/tasks/tick", "json": {"eval_run_id": 7, "n": 0}},
            ErrorCode.INVALID_PARAMETERS, "eval_run_id is int, n is 0",
            id="scheduler_tasks",
        ),
        pytest.param(
            {"method": "POST", "url": "/v1/uploads/audio", "json": {
                "filename": "recording.wav", "size": {SECRET: 1},
            }},
            ErrorCode.INVALID_PARAMETERS, "size is dict",
            id="audio_invalid_size",
        ),
        pytest.param(
            {"method": "POST", "url": "/tasks/tick", "json": {"n": {SECRET: 1}}},
            ErrorCode.INVALID_PARAMETERS, "n is dict",
            id="scheduler_non_numeric_attempt",
        ),
        pytest.param(
            {"method": "POST", "url": "/tasks/delete", "json": {"n": 1}},
            ErrorCode.INVALID_PARAMETERS, "eval_run_id is NoneType",
            id="eval_delete_task",
        ),
        pytest.param(
            {"method": "GET", "url": "/v1/compare/reports", "params": {"runs": "a,a"}},
            ErrorCode.INVALID_PARAMETERS, "2 run ids (1 distinct)",
            id="compare",
        ),
        pytest.param(
            {"method": "GET", "url": "/v1/compare/reports", "params": {"runs": "a", "combos": "x"}},
            ErrorCode.INVALID_PARAMETERS, "combos query parameter",
            id="compare_combos",
        ),
    ],
)
def test_failure_body_is_registry_text_and_detail_is_logged_only(
    caplog, request_kwargs, code, detail_part
):
    with caplog.at_level(logging.WARNING):
        response = client().request(headers=AUTH, **request_kwargs)
    assert_registry_error(response, code)
    (record,) = _api_errors(caplog)
    assert detail_part in record.fields["detail"]
    assert record.fields["error_code"] == code
    assert detail_part not in response.text and SECRET not in response.text
    assert SECRET not in record.fields["detail"]


def test_request_validation_logs_request_invalid_without_the_users_keys(caplog):
    with caplog.at_level(logging.WARNING):
        response = client().request(
            "POST", "/v1/runs", headers=AUTH, json={"input": SECRET, SECRET: 1}
        )
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    assert _api_errors(caplog) == []
    (record,) = [r for r in caplog.records if r.getMessage() == "request_invalid"]
    assert "invalid: " in record.fields["detail"]
    assert SECRET not in record.fields["detail"] and SECRET not in response.text


def test_selection_error_logs_only_safe_detail_and_exception_class(caplog, capsys):
    response = client().post("/v1/runs", headers=AUTH, json={
        "input": {"dataset_id": "dataset", "session_ids": ["one"]},
        "engines": ["miti"],
        "selection": {"models": [SECRET]},
    })
    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    (record,) = _api_errors(caplog)
    assert record.fields["detail"] == "run creation rejected: invalid model selection"
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    (event,) = [row for row in events if row.get("event") == "api_error"]
    assert event["exc_class"] == "SelectionError"
    assert SECRET not in json.dumps(event)


def test_framework_bad_request_keeps_eval_response_code():
    test_client = client()

    @test_client.app.get("/v1/bad-request")
    def bad_request():
        raise HTTPException(400)

    response = test_client.get("/v1/bad-request", headers=AUTH)
    assert response.status_code == 400
    assert response.json() == {"error": {
        "code": ErrorCode.REQUEST_REJECTED.code,
        "message": ErrorCode.REQUEST_REJECTED.message,
    }}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/v1/uploads/audio", {"json": {
            "filename": f"recording.{SECRET}", "content_type": f"audio/{SECRET}", "size": 1,
        }}),
        ("/v1/uploads", {"files": {
            "file": (f"transcript.{SECRET}", b"transcript", f"text/{SECRET}"),
        }}),
    ],
)
def test_upload_rejection_logs_no_filename_or_unknown_media_type(caplog, path, body):
    with caplog.at_level(logging.WARNING):
        response = client().post(path, headers=AUTH, **body)

    assert_registry_error(response, ErrorCode.UNSUPPORTED_MEDIA_TYPE)
    (record,) = _api_errors(caplog)
    assert SECRET.lower() not in record.fields["detail"].lower()


def test_all_sessions_reports_unavailable_without_logging_an_error(caplog):
    from types import SimpleNamespace

    from onolys_eval.summary.source import SourceNotFound
    from onolys_eval.summary.transcript_view import TranscriptChanged

    from onolys_eval_backend.reports_routes import _all_sessions

    def build(sid):
        if sid == "a":
            raise TranscriptChanged(sid)
        if sid == "b":
            raise SourceNotFound(sid)
        return sid

    with caplog.at_level(logging.WARNING):
        out = _all_sessions(SimpleNamespace(sessions=["a", "b", "c"]), build)
    assert out == {
        "sessions": ["c"],
        "unavailable": [
            {"session_id": "a", "reason": "conflict"},
            {"session_id": "b", "reason": "not_found"},
        ],
    }
    assert caplog.records == []


def test_unknown_route_is_a_registry_not_found(caplog):
    assert_registry_error(client().get("/v1/no-such-route", headers=AUTH), ErrorCode.NOT_FOUND)


def test_wrong_method_is_a_registry_method_not_allowed():
    assert_registry_error(
        client().post("/v1/engine/changelog", headers=AUTH), ErrorCode.METHOD_NOT_ALLOWED
    )


def test_detail_and_exception_are_logged_together_and_exception_text_is_dropped(
    caplog, capsys
):
    configure_logging()
    with caplog.at_level(logging.WARNING), pytest.raises(HTTPException) as raised:
        error(ErrorCode.UPSTREAM_UNAVAILABLE, detail="store 7 failed", exc=KeyError(SECRET))
    assert raised.value.detail == {
        "code": "upstream_unavailable", "message": ErrorCode.UPSTREAM_UNAVAILABLE.message,
    }
    (record,) = _api_errors(caplog)
    assert record.levelno == logging.ERROR
    assert record.fields["detail"] == "store 7 failed"
    line = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert line["event"] == "api_error" and line["detail"] == "store 7 failed"
    assert line["exc_class"] == "KeyError" and SECRET not in json.dumps(line)


def test_no_detail_and_no_exception_logs_nothing(caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(HTTPException):
        error(ErrorCode.NOT_FOUND)
    assert _api_errors(caplog) == []
