"""The one way eval fails a request: a code from the shared `ErrorCode` registry.

The response carries the registry's `code` and `message`, never instance values. `detail` (a
message built with the real values of the failure, e.g. `f"upload {id} is {status}"`; never
transcript text, filenames, emails or raw uids) and `exc` (the underlying exception) are logged
together in one event and never sent.
"""

import logging
from typing import NoReturn

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from onolys_api.utils.error_codes import ErrorCode
from starlette.exceptions import HTTPException as StarletteHTTPException

from onolys_eval_backend.logs import emit

logger = logging.getLogger(__name__)

_BY_STATUS = {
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


def _log(code: ErrorCode, detail: str | None, exc: BaseException | None) -> None:
    """Log the detail and the exception together in one event, when either is present."""
    if detail is None and exc is None:
        return
    emit(
        logger, "api_error", logging.ERROR if code.http_status >= 500 else logging.WARNING,
        exc_info=exc, status=code.http_status, error_code=code, detail=detail,
    )  # fmt: skip


def error(
    code: ErrorCode,
    *,
    detail: str | None = None,
    exc: BaseException | None = None,
    matches: list[dict] | None = None,
) -> NoReturn:
    """Raise the HTTP error of a registry code: its status and message come from the registry.

    `matches` is structured data for a `conflict` over existing runs, sent in the body.
    """
    _log(code, detail, exc)
    body: dict = {"code": code.code, "message": code.message}
    if matches is not None:
        body["matches"] = matches
    raise HTTPException(code.http_status, detail=body)


def install_error_handler(app: FastAPI) -> None:
    """Render every failure under the `error` key with a registry code and message."""

    def render(code: ErrorCode, status: int) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": code.code, "message": code.message}}, status_code=status
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        code = _BY_STATUS.get(exc.status_code) or (
            ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.REQUEST_REJECTED
        )
        return render(code, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # Locations and types only: pydantic messages and inputs can embed request content.
        errors = exc.errors()
        where = "; ".join(f"{'/'.join(str(p) for p in e['loc'])} ({e['type']})" for e in errors[:5])
        _log(ErrorCode.INVALID_PARAMETERS, f"{len(errors)} invalid: {where}", None)
        return render(ErrorCode.INVALID_PARAMETERS, ErrorCode.INVALID_PARAMETERS.http_status)
