"""OpenAPI description and explicit error responses per operation."""

from typing import Any

from onolys_api.utils.error_codes import ErrorCode

DESCRIPTION = (
    "Internal integration reference for Onolys (`/v1`, JSON, scoped to the calling user). Documentation endpoints are available only in local/test environments. The contract is this document. The machine-readable schemas live in `docs/contracts/public/`.\n\nErrors share one body (`ErrorResponse`) with `status`, `message`, and `details[]`. Each detail has a stable `code` and, for `rating_invalid`, the `issue`. A `404` is never a `403`, so ids cannot be probed. A `422` includes a malformed id, cursor or body. Mutations return `202` immediately. The session `status` moves `created` → `uploading` (→ `upload_incomplete`, resumable) → `validating` → `transcribing` → `awaiting_input` → `running` → `report_ready` (or `failed`)."  # noqa: E501
)

# statuses every operation can return, plus per-operation ones (kept in step with the routes)
COMMON = (401, 403, 429, 500)
EXTRA: dict[str, tuple[int, ...]] = {
    "createSession": (409, 422),
    "listSessions": (422,),
    "deleteSession": (503,),
    "requestAudioUpload": (409, 422),
    "completeAudioUpload": (409, 503),
    "putRating": (422,),
    "getTranscript": (409,),
    "createInterview": (422,),
}
# Codes that are registry rows but never a reply of the product API: the eval site's own
# transcript upload and run/cell failures, and email delivery failures that only reach the logs.
NOT_ON_PRODUCT_API = frozenset({
    ErrorCode.UNSUPPORTED_MEDIA_TYPE.code, ErrorCode.EMPTY_TRANSCRIPT.code,
    ErrorCode.TRANSCRIPT_INVALID.code, ErrorCode.TRANSCRIPT_TOO_LARGE.code,
    ErrorCode.ENQUEUE_FAILED.code, ErrorCode.CONFIGURATION_ERROR.code,
    ErrorCode.ATTEMPTS_EXHAUSTED.code, ErrorCode.SCHEDULER_ERROR.code,
    ErrorCode.EMAIL_UNCONFIGURED.code, ErrorCode.EMAIL_SEND_FAILED.code,
    ErrorCode.AUTH_LINKS_FAILED.code,
})
# Operations whose reply shows a failed job's error code, and the field that carries it.
STATUS_CHECKS = {"getSession": "error.code", "listSessions": "error_code"}
_REF = {"$ref": "#/components/schemas/ErrorResponse"}


def _reply_text(status: int) -> str:
    """The registry codes a reply with this status can carry, one bullet each."""
    return "\n".join(
        f"- `{m.code}`: {m.message}"
        for m in ErrorCode
        if m.http_status == status and not m.job_only and m.code not in NOT_ON_PRODUCT_API
    )


def _job_text(field: str) -> str:
    """The codes a failed job can leave in `field`, read from the registry."""
    codes = "\n".join(
        f"- `{m.code}`: {m.message}"
        for m in ErrorCode
        if m.job_only and m.code not in NOT_ON_PRODUCT_API
    )
    return (
        f"\n\nA job that fails in the background still answers `200`, with `status: failed` and "
        f"`{field}` set to one of:\n{codes}\n\n"
        "server and provider errors (500/503) can also fail a job."
    )


def add_error_responses(schema: dict[str, Any]) -> dict[str, Any]:
    """Point every error status of every operation at `ErrorResponse`; drop the catch-all."""
    for path, item in schema["paths"].items():
        for op in item.values():
            responses = op["responses"]
            responses.pop("default", None)
            if op["operationId"] == "getHealthz":
                statuses: tuple[int, ...] = (500,)
            else:
                statuses = COMMON + EXTRA.get(op["operationId"], ())
                if "{" in path:  # ids are pattern-checked: a malformed one is a 422
                    statuses += (404, 422)
            for status in sorted(set(statuses)):
                responses[str(status)] = {
                    "description": _reply_text(status),
                    "content": {"application/json": {"schema": _REF}},
                }
            op["responses"] = dict(sorted(responses.items()))
            if op["operationId"] in STATUS_CHECKS:
                field = STATUS_CHECKS[op["operationId"]]
                op["description"] = op.get("description", "") + _job_text(field)
    return schema
