"""OpenAPI description and explicit error responses per operation."""

from http import HTTPStatus
from typing import Any

from onolys_api.utils.error_codes import ErrorCode

# Route-specific statuses beyond authentication, request validation, and server errors.
EXTRA: dict[str, tuple[int, ...]] = {
    "createSession": (404, 409),
    "requestAudioUpload": (409,),
    "completeAudioUpload": (409, 429),
    "cancelSession": (409,),
    "putRating": (409,),
    "getTranscript": (409,),
    "createInterview": (409, 429),
}
_REF = {"$ref": "#/components/schemas/ErrorResponse"}


def _error_catalog(job_only: bool) -> str:
    """List registry messages for product request or background errors."""
    return "\n".join(
        f"- `{member.code}`{'' if job_only else f' ({member.http_status})'}: {member.message}"
        for member in ErrorCode
        if member.job_only == job_only and not member.eval_error and not member.log_only
    )


DESCRIPTION = (
    "Internal integration reference for Onolys (`/v1`, JSON, scoped to the calling user). "
    "Documentation endpoints are available in local and test environments.\n\n"
    "## HTTP errors\n\n"
    "HTTP failures use `ErrorResponse` with `status`, `message`, and `details[]`. "
    "Each detail has a stable `code`. A rating validation error may carry an `issue`, "
    "and a monthly cap error may carry a `period`. The catalogue below spans the API. "
    "Each operation documents its own responses.\n\n"
    f"{_error_catalog(job_only=False)}\n\n"
    "## Background errors\n\n"
    "Reading a failed session returns `200`. In session detail, read `error.code`. "
    "In the session list, read `items[].error_code` on the failed row. Run reads carry "
    "their own `error` field. `run_failed` is recorded on the run when the session failure "
    "cut it short. A rejected upload leaves an `upload_failed` Firestore status record "
    "with `error_code` and discards the session.\n\n"
    "These codes are reserved for background work. The field that carries a code depends "
    "on where the work failed. Input errors (422) and server and provider errors (500/503) "
    "from the HTTP catalogue can also fail a job.\n\n"
    f"{_error_catalog(job_only=True)}"
)


def add_error_responses(schema: dict[str, Any]) -> dict[str, Any]:
    """Point each documented error status at the shared HTTP response model."""
    for path, item in schema["paths"].items():
        for op in item.values():
            responses = op["responses"]
            responses.pop("default", None)
            statuses = {500, *EXTRA.get(op["operationId"], ())}
            if op.get("security"):
                statuses.update((401, 503))
                if op["operationId"] not in ("getMe", "sendVerificationEmail"):
                    statuses.add(403)
            if "{" in path:
                statuses.add(404)
            if "requestBody" in op:
                statuses.add(413)
            if op.get("parameters") or "requestBody" in op:
                statuses.add(422)
            for status in sorted(statuses):
                responses[str(status)] = {
                    "description": HTTPStatus(status).phrase,
                    "content": {"application/json": {"schema": _REF}},
                }
            op["responses"] = dict(sorted(responses.items()))
    return schema
