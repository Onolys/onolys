"""Public error bodies. Messages are the registry text of the code, never instance values."""

from typing import Literal, NotRequired, TypedDict

from onolys_engine import EngineError
from pydantic import BaseModel, Field

from onolys_api.utils.constants import ERROR_SCHEMA_VERSION
from onolys_api.utils.error_codes import AdapterCode, ErrorCode


class AdapterError(EngineError):
    """A provider call failed with a stable code, without private response text.

    `code` is the wire string (the `EngineError.code` contract); the constructor takes the enum
    member: an `ErrorCode` when the code is public, an `AdapterCode` when it is not.
    """

    def __init__(self, code: ErrorCode | AdapterCode) -> None:
        wire = code.code if isinstance(code, ErrorCode) else code.value
        super().__init__(wire)
        self.code = wire


# Wire values of the registry: the enum of
# docs/contracts/public/errors/public-error-response.schema.json.
ERROR_CODES = tuple(m.code for m in ErrorCode)
ErrorCodeLiteral = Literal[ERROR_CODES]  # type: ignore[valid-type]


class ErrorDetail(TypedDict):
    """One structured failure reason, with optional information about what the caller can fix."""
    code: str
    message: str
    field: NotRequired[str]
    issue: NotRequired[str]
    period: NotRequired[Literal["month"]]


class ErrorDetailModel(BaseModel):
    """One failure reason exposed to API clients, with a stable code and optional context."""
    code: ErrorCodeLiteral
    message: str
    field: str | None = Field(
        None,
        description=(
            "`/`-joined path of the offending field in the request, rating card or transcript "
            "(e.g. `preset`, `globals/cct/reason`); `$` is the whole input. Set when an error "
            "names a field, such as `invalid_parameters`, `rating_invalid` or transcript upload "
            "errors. A path only, never user text."
        ),
    )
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
        None, description="What is wrong at `field`. Set on rating or transcript upload errors."
    )
    period: Literal["month"] | None = Field(
        None,
        description=(
            "Which usage period was exhausted. Set on "
            "`monthly_cap_reached` and `interview_cap_reached`."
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
    field: str | None = None,
    issue: str | None = None,
    period: Literal["month"] | None = None,
) -> ErrorDetail:
    """One failure reason: the registry message of the code, plus the optional structured
    `field`, `issue` and `period`. Never free text."""
    reason: ErrorDetail = {"code": code.code, "message": code.message}
    if field is not None:
        reason["field"] = field
    if issue is not None:
        reason["issue"] = issue
    if period is not None:
        reason["period"] = period
    return reason


class ApiError(Exception):
    """A client-safe failure. Its status and its message come from the `ErrorCode` registry.

    `field`, `issue` and `period` are structured and go in the response. `detail` (a short note
    with ids or counts, never transcript text) and `exc` (the underlying exception) are internal:
    they are logged, never in the response body. `details` replaces the single reason when one
    request fails for several (build each with `error_detail`).
    """

    def __init__(
        self,
        code: ErrorCode,
        *,
        field: str | None = None,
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
        self.details = details or [error_detail(code, field=field, issue=issue, period=period)]
        self.detail = detail
        self.exc = exc
        self.request_id = request_id


STATUS_TEXT = {
    401: "`unauthenticated`: missing, invalid or revoked credentials",
    403: (
        "`email_unverified`: valid sign-in, email address not verified yet; "
        "`feature_disabled`: the feature is switched off for this account; "
        "`no_access`: the account is not on the access list"
    ),
    404: "`not_found`: no such resource for this user (never 403, so ids cannot be probed)",
    409: (
        "`invalid_state` or `conflict`: not allowed in the session's current state; "
        "`rating_final`: the report is ready, so the rating can no longer be changed or re-run"
    ),
    422: (
        "`invalid_parameters` (incl. a malformed id, cursor or body), `unsupported_audio`, "
        "`audio_too_large`, `rating_invalid`, `invalid_coded_span` or `session_too_long`"
    ),
    429: (
        "`monthly_cap_reached` (monthly cap) or `rate_limited`"
    ),
    500: "`internal_error`",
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
