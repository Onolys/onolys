"""The one registry of error codes: every code the API, its tasks and its adapters can fail with.

Each `ErrorCode` member carries, beside the wire value, everything the API knows about the code:

- `code`: the wire value, a lowercase string. It is public API: it never changes.
- `http_status`: the HTTP status of the response when a request fails with this code (also the
  natural status for codes that only fail a session or only reach the logs).
- `category`: `transient` (a blip), `permanent_internal` (our fault, or a request no retry can
  fix) or `user_file` (the input's fault).
- `message`: the one user-facing wording, fixed text with no instance values. Every API response
  and task failure shows exactly this text; instance facts go to logs as `detail`.
- `refund`: whether a session that FAILS with this code gets its monthly usage unit back.
- `job_only`: True when the code only ever happens inside background job work and shows on a
  failed job's `error` (a session read still answers 200 with `status: failed`); no endpoint
  replies with it. The per-endpoint reply docs list only the codes where this is False.
- `eval_error`: True when only the eval site raises the code, never the product API. The product's
  endpoint docs skip these codes.
- `log_only`: True when the code is logged server-side only and never returned to a client.

The wire enum of the public error contract (`ErrorDetailModel.code`), the messages and kinds of
task failures, and the retryable codes all derive from this table. Member order is the order of
the enum in docs/contracts/public/errors/public-error-response.schema.json.
"""

from enum import Enum

from onolys_engine import SESSION_TOO_LONG_MESSAGE

from onolys_api.utils.constants import (
    FAILURE_PERMANENT,
    FAILURE_TRANSIENT,
    FAILURE_USER_FILE,
    FailureKind,
)

_T, _P, _U = FAILURE_TRANSIENT, FAILURE_PERMANENT, FAILURE_USER_FILE


class ErrorCode(Enum):
    """A public error code with its category, user-facing message and refund rule."""

    code: str
    http_status: int
    category: FailureKind
    message: str
    refund: bool
    job_only: bool
    eval_error: bool
    log_only: bool

    def __new__(
        cls,
        code: str,
        http_status: int,
        category: FailureKind,
        message: str,
        refund: bool = True,
        job_only: bool = False,
        eval_error: bool = False,
        log_only: bool = False,
    ):
        """Store the wire value as the member's value, so `ErrorCode("no_speech")` also works."""
        member = object.__new__(cls)
        member._value_ = code
        member.code = code
        member.http_status = http_status
        member.category = category
        member.message = message
        member.refund = refund
        member.job_only = job_only
        member.eval_error = eval_error
        member.log_only = log_only
        return member

    @classmethod
    def from_code(cls, code: str | None) -> "ErrorCode | None":
        """The member for a wire value; an unknown or missing code gives None."""
        return _BY_CODE.get(code or "")

    UNSUPPORTED_MEDIA_TYPE = ("unsupported_media_type", 415, _U, "Unsupported media type.")
    EMPTY_TRANSCRIPT = (
        "empty_transcript", 422, _U, "The transcript is empty or too short.",
        True, False, True,  # refund, job_only, eval_error
    )
    INVALID_CODED_SPAN = (
        "invalid_coded_span",
        422,
        _U,
        "Choose a valid coded_span within the transcript; time spans require timestamps.",
    )
    SESSION_TOO_LONG = ("session_too_long", 422, _U, SESSION_TOO_LONG_MESSAGE)
    TRANSCRIPT_INVALID = (
        "transcript_invalid", 422, _U, "The transcript could not be read.",
        True, False, True,  # refund, job_only, eval_error
    )
    TRANSCRIPT_TOO_LARGE = (
        "transcript_too_large", 413, _U, "The transcript is too large.",
        True, False, True,  # refund, job_only, eval_error
    )
    INVALID_PARAMETERS = (
        "invalid_parameters", 422, _U, "The request could not be run with this input.",
    )
    OUTPUT_INVALID = (
        "output_invalid", 500, _P,
        "The engine returned an answer that did not match its schema.",
        True, True,  # refund, job_only
    )
    BODY_TOO_LARGE = ("body_too_large", 413, _U, "Request body too large.")
    RATE_LIMITED = ("rate_limited", 429, _T, "Too many requests. Try again shortly.")
    NOT_FOUND = ("not_found", 404, _P, "Resource not found.")
    METHOD_NOT_ALLOWED = ("method_not_allowed", 405, _P, "Method not allowed.")
    CORS_REJECTED = ("cors_rejected", 400, _P, "CORS preflight rejected.")
    REQUEST_REJECTED = ("request_rejected", 400, _P, "Request could not be served.")
    UPSTREAM_UNAVAILABLE = (
        "upstream_unavailable", 503, _T,
        "A service we depend on is unavailable. Try again shortly.",
    )
    DEADLINE_EXCEEDED = (
        "deadline_exceeded", 504, _T,
        "This took too long. Try again, or start a new session.",
        True, True,  # refund, job_only
    )
    INTERNAL_ERROR = (
        "internal_error",
        500,
        _P,
        "Something went wrong on our side. Try again, or start a new session.",
    )
    RUN_FAILED = (
        "run_failed", 500, _P,
        "The run failed. Start a new session.",
        True, True,  # refund, job_only
    )
    UNAUTHENTICATED = ("unauthenticated", 401, _P, "Authentication required.")
    FORBIDDEN = ("forbidden", 403, _P, "Not allowed.")
    INVALID_STATE = (
        "invalid_state", 409, _P, "The session is not in a state that allows this.",
    )
    CHANGE_GOAL_REQUIRED = (
        "change_goal_required", 409, _P, "Save a final change goal before completing the upload.",
    )
    RATING_FINAL = (
        "rating_final", 409, _P,
        "The rating cannot be changed after submission.",
    )
    UNSUPPORTED_AUDIO = ("unsupported_audio", 422, _U, "The audio type is not supported.")
    AUDIO_TOO_LONG = (
        "audio_too_long", 422, _U,
        "The recording is too long.",
        True, True,  # refund, job_only
    )
    AUDIO_TOO_LARGE = ("audio_too_large", 422, _U, "The audio file is larger than 300 MB.")
    AUDIO_UNREADABLE = (
        "audio_unreadable", 422, _U,
        "The audio file could not be read.",
        True, True,  # refund, job_only
    )
    NO_SPEECH = (
        "no_speech", 422, _U,
        "No usable speech was found in the recording.",
        False, True,  # refund, job_only
    )
    SPEAKERS_NOT_SEPARATED = (
        "speakers_not_separated", 422, _U,
        "The speakers could not be told apart.",
        True, True,  # refund, job_only
    )
    TRANSCRIPTION_FAILED = (
        "transcription_failed", 500, _P,
        "The recording could not be transcribed. Upload a different file.",
        True, True,  # refund, job_only
    )
    RATING_INVALID = ("rating_invalid", 422, _U, "The rating card is not valid.")
    MONTHLY_CAP_REACHED = ("monthly_cap_reached", 429, _P, "Monthly run limit reached.")
    INTERVIEW_CAP_REACHED = (
        "interview_cap_reached", 429, _P, "AI interview limit reached for this month.",
    )
    EMAIL_UNVERIFIED = ("email_unverified", 403, _P, "Verify your email address to continue.")
    CONFLICT = ("conflict", 409, _P, "Conflict.")
    INTERVIEW_TOO_LONG = (
        "interview_too_long", 422, _U,
        "The interview recording is too long.",
        True, True,  # refund, job_only
    )
    EMAIL_UNAVAILABLE = ("email_unavailable", 503, _P, "Email is temporarily unavailable.")
    FEATURE_DISABLED = ("feature_disabled", 403, _P, "This feature is not available right now.")
    NO_ACCESS = ("no_access", 403, _P, "This account does not have access.")
    PROVIDER_CREDITS_EXHAUSTED = (
        "provider_credits_exhausted", 503, _P,
        "Something went wrong on our side. Try again later.",
        True, True,  # refund, job_only
    )
    CLINICIAN_DETECTION_FAILED = (
        "clinician_detection_failed", 502, _P,
        "Something went wrong on our side. Run again.",
        True, True,  # refund, job_only
    )
    EMAIL_UNCONFIGURED = (
        "email_unconfigured", 503, _P, "Email is not configured.",
        True, False, False, True,  # refund, job_only, eval_error, log_only
    )
    EMAIL_SEND_FAILED = (
        "email_send_failed", 503, _P, "The email could not be sent.",
        True, False, False, True,  # refund, job_only, eval_error, log_only
    )
    AUTH_LINKS_FAILED = (
        "auth_links_failed", 503, _P, "The sign-in link could not be created.",
        True, False, False, True,  # refund, job_only, eval_error, log_only
    )
    ENQUEUE_FAILED = (
        "enqueue_failed", 503, _T, "Run failed to start: could not queue it for processing.",
        True, False, True,  # refund, job_only, eval_error
    )
    CONFIGURATION_ERROR = (
        "configuration_error", 500, _P,
        "The saved model configuration could not be used to run this unit.",
        True, False, True,  # refund, job_only, eval_error
    )
    ATTEMPTS_EXHAUSTED = (
        "attempts_exhausted", 500, _P,
        "The worker could not finish this unit within its allowed processing attempts.",
        True, False, True,  # refund, job_only, eval_error
    )
    SCHEDULER_ERROR = (
        "scheduler_error", 503, _T,
        "The service could not safely start or check this unit after repeated attempts.",
        True, False, True,  # refund, job_only, eval_error
    )


_BY_CODE = {member.code: member for member in ErrorCode}

# Codes for which another attempt may help.
RETRYABLE_CODES = frozenset(m.code for m in ErrorCode if m.category == FAILURE_TRANSIENT)
