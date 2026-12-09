"""Worker endpoint Cloud Tasks calls: POST /tasks/{kind}. Not in the public schema.

Auth: a Google-signed OIDC token whose audience is the worker URL and whose email is the
tasks-invoker SA (Cloud Run IAM already requires the SA; this checks the audience too).
Bypassed only when ENV is local or test.
`POST /tasks/sweep` is the Cloud Scheduler entry (no payload): see `sessions/sweep.py`.
"""

from fastapi import APIRouter, Header, Request, Response

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firebase_auth.verify import InvalidToken
from onolys_api.tasks.runner import TaskRunner
from onolys_api.utils.constants import KINDS, LOCAL_ENVS
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError

router = APIRouter(include_in_schema=False)


def _unauthenticated() -> ApiError:
    """Use the same 401 response for missing and rejected worker credentials."""
    return ApiError(ErrorCode.UNAUTHENTICATED)


def check_oidc(request: Request, authorization: str | None) -> None:
    """Require a verified worker bearer token outside local and test environments."""
    if request.app.state.settings.env in LOCAL_ENVS:
        return
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthenticated()
    try:
        request.app.state.oidc.verify(token)
    except InvalidToken:
        raise _unauthenticated() from None


@router.post("/tasks/sweep")
def run_sweep_route(
    request: Request, authorization: str | None = Header(default=None)
) -> dict[str, int]:
    """The periodic server sweep (Cloud Scheduler, same OIDC as the task routes): settle stale
    sessions, resume stuck deletions. Bounded and idempotent."""
    check_oidc(request, authorization)
    return request.app.state.run_sweep()


@router.post("/tasks/{kind}")
def run_task(
    kind: str,
    payload: TaskPayload,
    request: Request,
    authorization: str | None = Header(default=None),
    x_cloudtasks_taskretrycount: str | None = Header(default=None),
) -> Response:
    """Dispatch a verified queue request and reply with the worker's execution outcome."""
    check_oidc(request, authorization)
    if kind not in KINDS:
        raise ApiError(ErrorCode.NOT_FOUND)
    if payload.kind != kind:
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"payload kind {payload.kind!r} does not match path kind {kind!r}",
        )
    try:
        retry = max(0, int(x_cloudtasks_taskretrycount or 0))
    except ValueError:
        retry = 0
    runner: TaskRunner = request.app.state.runner
    result = runner.handle(payload, retry)
    return Response(status_code=result.status_code, content=result.outcome)
