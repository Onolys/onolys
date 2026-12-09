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
        pytest.param(
            {"method": "POST", "url": "/v1/runs", "json": {"input": SECRET}},
            ErrorCode.INVALID_PARAMETERS, "invalid: ",
            id="request_validation",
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
