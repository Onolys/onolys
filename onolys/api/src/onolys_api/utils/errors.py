"""Public error bodies. Messages are the registry text of the code, never instance values."""

import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any, Literal, NotRequired, TypedDict

from onolys_engine import EngineError
from pydantic import BaseModel, Field

from onolys_api.utils.constants import ERROR_SCHEMA_VERSION
from onolys_api.utils.error_codes import ErrorCode


class AdapterError(EngineError):
    """A provider call failed with a stable code, without private response text.

    `code` is the wire string (the `EngineError.code` contract); the constructor takes the
    `ErrorCode` member.
    """

    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code.code)
        self.code = code.code


# Wire values of the registry: the enum of
# docs/contracts/public/errors/public-error-response.schema.json.
ERROR_CODES = tuple(m.code for m in ErrorCode)
ErrorCodeLiteral = Literal[ERROR_CODES]  # type: ignore[valid-type]


class ErrorDetail(TypedDict):
    """One structured failure reason, with optional information about what the caller can fix."""
    code: str
    message: str
    issue: NotRequired[str]
    period: NotRequired[Literal["month"]]


class ErrorDetailModel(BaseModel):
    """One failure reason exposed to API clients, with a stable code and optional context."""
    code: ErrorCodeLiteral
    message: str
    issue: (
        Literal[
            "invalid_type",
            "too_long",
            "out_of_range",
            "required",
            "unknown_key",
            "invalid",
            "order",
            "too_large",
        ]
        | None
    ) = Field(
        None,
        description=(
            "What is wrong with the rating card or transcript. Set on `rating_invalid` and transcript upload errors."  # noqa: E501
        ),
    )
    period: Literal["month"] | None = Field(
        None,
        description=(
            "Which usage period was exhausted. Set on `monthly_cap_reached` and `interview_cap_reached`."  # noqa: E501
        ),
    )


class ErrorResponse(BaseModel):
    """
    Body of every non-2xx response (docs/contracts/public/errors/public-error-response.schema.json).
    """

    schema_version: Literal["0.0.1"] = ERROR_SCHEMA_VERSION  # type: ignore[assignment]
    request_id: str | None = None
    status: int
    message: str
    details: list[ErrorDetailModel]


ERROR_RESPONSES = {"default": {"model": ErrorResponse, "description": "Error"}}


def error_detail(
    code: ErrorCode,
    *,
    issue: str | None = None,
    period: Literal["month"] | None = None,
) -> ErrorDetail:
    """One failure reason: the registry message of the code, plus the optional structured
    `issue` and `period`. Never free text."""
    reason: ErrorDetail = {"code": code.code, "message": code.message}
    if issue is not None:
        reason["issue"] = issue
    if period is not None:
        reason["period"] = period
    return reason


class ApiError(Exception):
    """A client-safe failure. Its status and its message come from the `ErrorCode` registry.

    `issue` and `period` are structured and go in the response. `detail` (a message built with
    the real instance values, e.g. `f"recording size {size} exceeds limit {limit}"`; never
    transcript text, filenames, emails or raw uids) and `exc` (the underlying exception) are
    internal: they are logged together in one event, never in the response body.
    `details` replaces the single reason when one request fails for several (build each with
    `error_detail`).
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        issue: str | None = None,
        period: Literal["month"] | None = None,
        details: list[ErrorDetail] | None = None,
        detail: str | None = None,
        exc: BaseException | None = None,
        request_id: str | None = None,
    ):
        super().__init__(code.message)
        self.code = code
        self.status = code.http_status
        self.message = code.message
        self.details = details or [error_detail(code, issue=issue, period=period)]
        self.detail = detail
        self.exc = exc
        self.request_id = request_id


STATUS_TEXT = {
    401: "`unauthenticated`: missing, invalid or revoked credentials",
    403: (
        "`email_unverified`: valid sign-in, email address not verified yet; `feature_disabled`: the feature is switched off for this account; `no_access`: the account is not on the access list"  # noqa: E501
    ),
    404: "`not_found`: no such resource for this user (never 403, so ids cannot be probed)",
    409: (
        "`invalid_state` or `conflict`: not allowed in the session's current state; `rating_final`: the rating cannot be changed after submission"  # noqa: E501
    ),
    422: (
        "`invalid_parameters` (incl. a malformed id, cursor or body), `unsupported_audio`, "
        "`audio_too_large`, `rating_invalid`, `invalid_coded_span`, `session_too_long` or "
        "`speakers_not_separated` (an uploaded transcript with under two speakers)"
    ),
    429: (
        "`monthly_cap_reached` (monthly cap) or `rate_limited`"
    ),
    500: "`internal_error`",
    502: "`clinician_detection_failed`: the clinician could not be identified; nothing was charged",
    503: "`upstream_unavailable`: retry shortly",
}


def error_body(
    status: int, message: str, details: list[ErrorDetail], request_id: str | None = None
) -> dict:
    """Build the versioned failure payload, including the request ID when available."""
    body: dict = {
        "schema_version": ERROR_SCHEMA_VERSION,
        "status": status,
        "message": message,
        "details": details,
    }
    if request_id:
        body["request_id"] = request_id
    return body


_CODE_BY_STATUS = {
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.BODY_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    422: ErrorCode.INVALID_PARAMETERS,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.UPSTREAM_UNAVAILABLE,
    504: ErrorCode.DEADLINE_EXCEEDED,
}


def code_for_status(status: int) -> ErrorCode:
    """The registry code of a framework-raised HTTP status (product and eval share this map)."""
    if status in _CODE_BY_STATUS:
        return _CODE_BY_STATUS[status]
    return ErrorCode.INTERNAL_ERROR if status >= 500 else ErrorCode.REQUEST_REJECTED


def log_request_validation(
    emit: Callable[..., None], errors: Sequence[Mapping[str, Any]], **fields: Any
) -> None:
    """Log the validation count, request source and error types without input or body keys."""
    sources = {"body", "cookie", "header", "path", "query"}
    issues = []
    for error in errors[:5]:
        loc = error["loc"]
        source = loc[0] if loc and loc[0] in sources else "request"
        issues.append(f"{source} ({error['type']})")
    emit(
        "request_invalid", logging.WARNING, status=ErrorCode.INVALID_PARAMETERS.http_status,
        detail=f"{len(errors)} invalid: {'; '.join(issues)}", **fields,
    )  # fmt: skip


def allowed_value_label(value: str, allowed: Collection[str]) -> str:
    """Describe an upload type without including an arbitrary extension or media type."""
    return value if value in allowed else f"unrecognised ({len(value)} chars)"
