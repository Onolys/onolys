import logging

import jsonschema
import pytest
from fastapi import HTTPException
from helpers.logging import Capture

from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import (
    ERROR_CODES,
    ApiError,
    allowed_value_label,
    code_for_status,
    error_body,
    log_request_validation,
)

pytestmark = pytest.mark.unit


def test_schema_enum_matches_codes_and_has_public_codes(schema):
    enum = schema["properties"]["details"]["items"]["properties"]["code"]["enum"]
    assert list(enum) == list(ERROR_CODES)
    for new in (
        "unauthenticated",
        "forbidden",
        "invalid_state",
        "rating_final",
        "unsupported_audio",
        "audio_too_long",
        "audio_too_large",
        "audio_unreadable",
        "no_speech",
        "speakers_not_separated",
        "transcription_failed",
        "rating_invalid",
        "monthly_cap_reached",
        "interview_cap_reached",
        "email_unverified",
        "conflict",
        "interview_too_long",
        "feature_disabled",
        "no_access",
    ):
        assert new in enum
    assert schema["properties"]["schema_version"] == {"const": "0.0.1"}


def test_error_body_validates(schema):
    body = error_body(429, "Monthly cap.", [{"code": "monthly_cap_reached", "message": "x"}], "r1")
    jsonschema.validate(body, schema)
    assert body["request_id"] == "r1"
    assert "request_id" not in error_body(400, "m", [{"code": "conflict", "message": "m"}])


@pytest.mark.parametrize("code", ["monthly_cap_reached", "interview_cap_reached"])
@pytest.mark.parametrize("period", ["month"])
def test_cap_codes_accept_period(schema, code, period):
    member = ErrorCode(code)
    err = ApiError(member, period=period)
    assert err.status == 429
    assert err.details == [{"code": code, "message": member.message, "period": period}]
    body = error_body(err.status, err.message, err.details)
    assert body["details"][0]["period"] == period
    jsonschema.validate(body, schema)


def test_period_omitted_by_default(schema):
    assert "period" not in ApiError(ErrorCode.MONTHLY_CAP_REACHED).details[0]


@pytest.mark.parametrize("bad", ["week", "year", "", None, 1])
def test_schema_rejects_bad_period(schema, bad):
    body = error_body(429, "m", [{"code": "monthly_cap_reached", "message": "m", "period": bad}])
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(body, schema)


async def test_period_serialised_in_response(client, schema, app):
    @app.get("/v1/_cap")
    async def cap():
        raise ApiError(ErrorCode.MONTHLY_CAP_REACHED, period="month")

    r = await client.get("/v1/_cap")
    assert r.status_code == 429
    jsonschema.validate(r.json(), schema)
    assert r.json()["details"][0] == {
        "code": "monthly_cap_reached",
        "message": ErrorCode.MONTHLY_CAP_REACHED.message,
        "period": "month",
    }


async def test_not_found_validates_and_echoes_request_id(client, schema):
    r = await client.get("/v1/nope", headers={"X-Request-ID": "req-123"})
    assert r.status_code == 404
    jsonschema.validate(r.json(), schema)
    assert r.json()["request_id"] == "req-123" and r.json()["status"] == 404
    assert r.headers["x-request-id"] == "req-123"


async def test_generated_request_id_when_absent_or_unsafe(client, schema):
    r = await client.get("/v1/nope", headers={"X-Request-ID": "bad id\twith space"})
    jsonschema.validate(r.json(), schema)
    assert r.json()["request_id"] == r.headers["x-request-id"] != "bad id\twith space"


async def test_validation_error_is_422_without_values(client, schema, app):
    @app.get("/v1/_t/{n}")
    async def t(n: int):  # pragma: no cover
        return n

    r = await client.get("/v1/_t/SECRET-VALUE")
    assert r.status_code == 422
    jsonschema.validate(r.json(), schema)
    assert "SECRET-VALUE" not in r.text


async def test_api_error_http_exception_and_unhandled(client, schema, app):
    @app.get("/v1/_api")
    async def a():
        raise ApiError(ErrorCode.CONFLICT)

    @app.get("/v1/_auth")
    async def b():
        raise HTTPException(401)

    @app.get("/v1/_boom")
    async def c():
        raise RuntimeError("secret detail")

    for path, status, code in (
        ("/v1/_api", 409, "conflict"),
        ("/v1/_auth", 401, "unauthenticated"),
        ("/v1/_boom", 500, "internal_error"),
    ):
        r = await client.get(path, headers={"X-Request-ID": "rid"})
        assert r.status_code == status
        jsonschema.validate(r.json(), schema)
        assert r.json()["details"][0]["code"] == code and r.json()["request_id"] == "rid"
        assert "secret detail" not in r.text


async def test_method_not_allowed(client, schema):
    r = await client.post("/v1/healthz")
    assert r.status_code == 405
    jsonschema.validate(r.json(), schema)


async def test_cors_preflight_rejected_has_error_body(client, schema):
    r = await client.options(
        "/v1/healthz",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 400
    jsonschema.validate(r.json(), schema)
    assert r.json()["details"][0]["code"] == "cors_rejected"


@pytest.mark.parametrize("member", list(ErrorCode), ids=lambda m: m.name)
def test_status_and_message_come_from_the_registry(member):
    err = ApiError(member)
    assert err.status == member.http_status
    assert err.message == member.message
    assert err.details == [{"code": member.code, "message": member.message}]


def test_issue_is_structured(schema):
    err = ApiError(ErrorCode.INVALID_PARAMETERS, issue="invalid")
    assert err.details == [
        {
            "code": "invalid_parameters", "message": ErrorCode.INVALID_PARAMETERS.message,
            "issue": "invalid",
        }
    ]
    jsonschema.validate(error_body(err.status, err.message, err.details), schema)


@pytest.fixture
def cap():
    handler, root = Capture(), logging.getLogger()
    old = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield handler
    root.removeHandler(handler)
    root.setLevel(old)


async def test_detail_and_exc_are_logged_together_and_never_in_the_response(
    client, schema, app, cap
):
    @app.get("/v1/_detail")
    async def d():
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS, detail="unknown preset 'x-1'",
            exc=KeyError("secret-exc-text"),
        )

    r = await client.get("/v1/_detail", headers={"X-Request-ID": "rid"})
    assert r.status_code == 422
    jsonschema.validate(r.json(), schema)
    assert r.json()["message"] == ErrorCode.INVALID_PARAMETERS.message
    assert "field" not in r.json()["details"][0]
    assert "unknown preset" not in r.text and "secret-exc-text" not in r.text
    assert "detail" not in r.json() and "detail" not in r.json()["details"][0]
    (line,) = [d for d in cap.out if d.get("error_code") == "invalid_parameters"]
    # one record carries the constructed detail and the exception class
    assert line["detail"] == "unknown preset 'x-1'"
    assert line["exc_class"] == "KeyError" and line["request_id"] == "rid"
    # the PHI filter reduces exception output to its class: no message, no traceback
    assert "secret-exc-text" not in str(cap.out) and "Traceback" not in str(cap.out)


@pytest.mark.parametrize(
    ("kwargs", "has_detail", "exc_class"),
    [
        ({"detail": "size 5 exceeds limit 4"}, True, None),
        ({"exc": ValueError("private")}, False, "ValueError"),
    ],
)
async def test_detail_or_exc_alone_is_logged(client, app, cap, kwargs, has_detail, exc_class):
    @app.get("/v1/_one")
    async def d():
        raise ApiError(ErrorCode.CONFLICT, **kwargs)

    assert (await client.get("/v1/_one")).status_code == 409
    (line,) = [d for d in cap.out if d.get("error_code") == "conflict"]
    assert ("detail" in line) is has_detail
    assert line.get("exc_class") == exc_class
    assert "private" not in str(cap.out)


async def test_no_detail_no_exc_is_not_logged(client, app, cap):
    @app.get("/v1/_none")
    async def d():
        raise ApiError(ErrorCode.CONFLICT)

    assert (await client.get("/v1/_none")).status_code == 409
    assert not [d for d in cap.out if d.get("error_code") == "conflict"]


def test_validation_log_omits_request_keys_at_every_level():
    from unittest.mock import Mock

    emit = Mock()
    errors = [
        {"loc": ("body", "USER-TYPED-PARENT", "USER-TYPED-KEY"), "type": "extra_forbidden"},
        {"loc": ("body", "USER-TYPED-PARENT"), "type": "int_parsing"},
    ]

    log_request_validation(emit, errors)

    assert emit.call_args.kwargs["detail"] == "2 invalid: body (extra_forbidden); body (int_parsing)"


def test_code_for_status_is_the_one_shared_map():
    assert code_for_status(422) is ErrorCode.INVALID_PARAMETERS
    assert code_for_status(409) is ErrorCode.CONFLICT
    assert code_for_status(400) is code_for_status(418) is ErrorCode.REQUEST_REJECTED
    assert code_for_status(502) is ErrorCode.INTERNAL_ERROR


def test_allowed_value_label_only_names_known_values():
    assert allowed_value_label("mp3", {"mp3"}) == "mp3"
    assert allowed_value_label(".SECRET-NAME", {"mp3"}) == "unrecognised (12 chars)"


def test_validation_failure_logs_one_request_invalid_event_without_the_key(caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from pydantic import BaseModel, ConfigDict

    from onolys_api.utils.http import register_error_handlers

    class Body(BaseModel):
        model_config = ConfigDict(extra="forbid")
        a: int = 0

    app = FastAPI()
    register_error_handlers(app)

    @app.post("/x")
    def x(body: Body):  # pragma: no cover
        return body

    with caplog.at_level("WARNING"):
        r = TestClient(app).post("/x", json={"USER-TYPED-KEY": 1})
    assert r.status_code == 422
    (record,) = [r for r in caplog.records if r.getMessage() == "request_invalid"]
    assert "USER-TYPED-KEY" not in str(record.fields)
    assert record.fields["detail"] == "1 invalid: body (extra_forbidden)"
