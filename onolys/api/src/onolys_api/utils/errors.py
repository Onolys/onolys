"""Public error bodies. Messages are fixed text only, never instance values."""

from typing import Literal, NotRequired, TypedDict

from onolys_engine import EngineError
from pydantic import BaseModel, Field

from onolys_api.utils.constants import ERROR_SCHEMA_VERSION


class AdapterError(EngineError):
    """A provider call failed with a stable code, without private response text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code



# Mirrors the enum of docs/contracts/public/errors/public-error-response.schema.json.
ERROR_CODES = (
    "unsupported_media_type",
    "empty_transcript",
    "invalid_coded_span",
    "session_too_long",
    "transcript_invalid",
    "transcript_too_large",
    "invalid_parameters",
    "output_invalid",
    "body_too_large",
    "rate_limited",
    "not_found",
    "method_not_allowed",
    "cors_rejected",
    "request_rejected",
    "upstream_unavailable",
    "deadline_exceeded",
    "internal_error",
    "run_failed",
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
    "email_unavailable",
    "feature_disabled",
    "provider_credits_exhausted",
    "clinician_detection_failed",
)
ErrorCode = Literal[ERROR_CODES]  # type: ignore[valid-type]


class ErrorDetail(TypedDict):
    """One structured failure reason, with optional information about what the caller can fix."""
    code: str
    message: str
    field: NotRequired[str]
    issue: NotRequired[str]
    period: NotRequired[Literal["month"]]


class ErrorDetailModel(BaseModel):
    """One failure reason exposed to API clients, with a stable code and optional context."""
    code: ErrorCode
    message: str
    field: str | None = Field(
        None,
        description=(
            "`/`-joined path of the offending field in the rating card or transcript (e.g. "
            "`globals/cct/reason`); `$` is the whole input. Set on `rating_invalid` "
            "or transcript upload errors. A path only, "
            "never user text."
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


class ApiError(Exception):
    """A client-safe failure that carries an HTTP status and structured reasons."""
    def __init__(
        self, status: int, message: str, details: list[ErrorDetail], request_id: str | None = None
    ):
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details
        self.request_id = request_id

    @classmethod
    def of(
        cls, status: int, code: str, message: str, period: Literal["month"] | None = None
    ) -> "ApiError":
        """Build a failure with one reason and an optional usage period."""
        detail: ErrorDetail = {"code": code, "message": message}
        if period is not None:
            detail["period"] = period
        return cls(status, message, [detail])


STATUS_TEXT = {
    401: "`unauthenticated`: missing, invalid or revoked credentials",
    403: (
        "`email_unverified`: valid sign-in, email address not verified yet; "
        "`feature_disabled`: the feature is switched off for this account"
    ),
    404: "`not_found`: no such resource for this user (never 403, so ids cannot be probed)",
    409: (
        "`invalid_state` or `conflict`: not allowed in the session's current state; "
        "`rating_final`: the report is ready, so the rating can no longer be changed or re-run"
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
