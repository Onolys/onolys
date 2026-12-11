"""Every eval failure carries a registry code and message; the detail is only logged."""

import json
import logging
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from helpers.app import AUTH, client
from helpers.errors import assert_registry_error
from onolys_api.utils.constants import MAX_UPLOAD_BYTES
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
            {"method": "POST", "url": "/v1/uploads/audio", "json": {
                "filename": f"{SECRET}.wav", "size": MAX_UPLOAD_BYTES + 1,
            }},
            ErrorCode.BODY_TOO_LARGE, f"recording size {MAX_UPLOAD_BYTES + 1}",
            id="signed_recording_size",
        ),
        pytest.param(
            {"method": "POST", "url": "/v1/runs/saved/delete",
             "json": {"confirm_run_id": SECRET}},
            ErrorCode.INVALID_PARAMETERS, "confirm_run_id does not match",
            id="delete_confirmation",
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


def test_compare_error_logs_its_context_and_class_with_the_registry_response(caplog):
    with caplog.at_level(logging.WARNING):
        response = client().get("/v1/compare/reports", params={"runs": "a,a"}, headers=AUTH)

    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    (record,) = _api_errors(caplog)
    assert record.fields["exc_class"] == "CompareError"
    assert record.fields["detail"] == "2 run ids (1 distinct) include an empty, repeated or malformed id"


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
        "task": "coding",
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


@pytest.mark.parametrize(
    ("path", "params", "code", "context"),
    [
        (f"/reports/{SECRET}", {}, ErrorCode.NOT_FOUND, "tab_id"),
        ("/reasoning", {"combo": SECRET, "code": SECRET, "kind": SECRET},
         ErrorCode.INVALID_PARAMETERS, "combo, code, kind"),
        ("/reasoning", {"session": SECRET}, ErrorCode.NOT_FOUND, "session filter"),
    ],
)
def test_compare_rejections_keep_filter_context_without_input(caplog, path, params, code, context):
    from onolys_eval_backend.reports_routes import load_report_view, load_view

    c = client()
    view = SimpleNamespace(
        keys=["run"],
        projection=SimpleNamespace(group={"combos": [{"engine": "miti"}]}, sessions={}),
    )
    c.app.dependency_overrides[load_view] = lambda: view
    c.app.dependency_overrides[load_report_view] = lambda: view  # report routes load either kind

    assert_registry_error(c.get(f"/v1/compare{path}", params=params, headers=AUTH), code)
    (event,) = _api_errors(caplog)
    assert context in event.fields["detail"]
    assert SECRET not in event.fields["detail"]


@pytest.mark.parametrize("rerun", [False, True])
def test_launch_failure_logs_context_without_exception_text(caplog, monkeypatch, rerun):
    from onolys_eval_backend import read_runs
    from onolys_eval_backend.runs import routes
    from onolys_eval_backend.runs.responses import ModelKindMismatch

    def reject(*args):
        raise ModelKindMismatch(SECRET, SECRET)

    # This test exercises the route's error handling. The lookup is stubbed below.
    c = client(services=SimpleNamespace(repository=object()))
    if rerun:
        monkeypatch.setattr(read_runs, "require_run", lambda *args, **kwargs: {})
        monkeypatch.setattr(read_runs, "rerun_saved", reject)
        response = c.post("/v1/runs/saved/rerun", headers=AUTH)
    else:
        monkeypatch.setattr(routes, "create_run", reject)
        response = c.post("/v1/runs", headers=AUTH, json={
            "input": {"dataset_id": "dataset", "session_ids": ["one"]},
            "task": "coding",
            "engines": ["miti"], "selection": {"models": ["fixture"]},
        })

    assert_registry_error(response, ErrorCode.INVALID_PARAMETERS)
    (event,) = _api_errors(caplog)
    assert "model kind" in event.fields["detail"]
    assert SECRET not in event.fields["detail"]


@pytest.mark.parametrize("code", [ErrorCode.ENQUEUE_FAILED.code, None, 123, "not_registered"])
def test_saved_run_exposes_only_a_registered_error_code(code):
    from onolys_eval_backend.read_runs import run_summary

    summary = run_summary("saved", {"engine": "miti", "error_code": code}, "owner", b"test-secret")
    assert summary["error_code"] == (code if code == ErrorCode.ENQUEUE_FAILED.code else None)


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (ErrorCode.TRANSCRIPTION_FAILED.code, ErrorCode.TRANSCRIPTION_FAILED),
        (ErrorCode.DEADLINE_EXCEEDED.code, ErrorCode.DEADLINE_EXCEEDED),
        ("not_registered", ErrorCode.INTERNAL_ERROR),
        (None, ErrorCode.INTERNAL_ERROR),
    ],
)
def test_upload_status_uses_the_registry_for_saved_errors(stored, expected):
    from onolys_eval_backend.uploads.common import response

    saved = {"status": "failed", "has_gold": False, "error_code": stored}
    assert response("upload", saved)["error"] == {
        "code": expected.code, "message": expected.message,
    }
