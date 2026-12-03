"""OpenAPI description and explicit error responses per operation."""

from typing import Any

DESCRIPTION = (
    "Internal integration reference for Onolys (`/v1`, JSON, scoped to the calling user). "
    "Documentation endpoints are available only in local/test environments. The contract is this "
    "document. The machine-readable schemas live in `docs/contracts/public/`.\n\n"
    "Errors share one body (`ErrorResponse`) with `status`, `message`, and `details[]`. "
    "Each detail has a stable `code` and, for `rating_invalid`, the card `field` path. "
    "Mutations return `202` immediately. The session `status` moves `created` → `uploading` "
    "(→ `upload_incomplete`, resumable) → `validating` → `transcribing` → `awaiting_input` → "
    "`running` → `report_ready` (or `failed`)."
)

# statuses every operation can return, plus per-operation ones (kept in step with the routes)
COMMON = (401, 403, 429, 500)
EXTRA: dict[str, tuple[int, ...]] = {
    "createSession": (409, 422),
    "listSessions": (422,),
    "deleteSession": (503,),
    "requestAudioUpload": (409, 422),
    "completeAudioUpload": (409, 503),
    "confirmSpeakers": (409, 422),
    "putRating": (422,),
    "startRun": (409, 422, 429, 503),
    "getTranscript": (409,),
    "getSpeakers": (409,),
    "createInterview": (422,),
}
_REF = {"$ref": "#/components/schemas/ErrorResponse"}


def add_error_responses(schema: dict[str, Any]) -> dict[str, Any]:
    """Point every error status of every operation at `ErrorResponse`; drop the catch-all."""
    from onolys_api.utils.errors import STATUS_TEXT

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
                    "description": STATUS_TEXT[status],
                    "content": {"application/json": {"schema": _REF}},
                }
            op["responses"] = dict(sorted(responses.items()))
    return schema
