"""The one way eval fails a request: a code from the shared `ErrorCode` registry.

The response carries the registry's `code` and `message`, never instance values. `detail` (a
message built with the real values of the failure, e.g. `f"upload {id} is {status}"`; never
transcript text, filenames, emails or raw uids) and `exc` (the underlying exception) are logged
together in one event and never sent.
"""

import logging
from functools import partial
from typing import NoReturn, NotRequired, TypedDict

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import code_for_status, log_request_validation
from starlette.exceptions import HTTPException as StarletteHTTPException

from onolys_eval_backend.logs import emit

logger = logging.getLogger(__name__)


class ErrorDetail(TypedDict):
    """Public registry code and message for an Eval failure."""
    code: str
    message: str


class ErrorResponse(TypedDict):
    """Eval's HTTP error envelope."""
    error: ErrorDetail


class _RequestError(ErrorDetail):
    """A request failure can carry existing runs when a launch conflicts."""
    matches: NotRequired[list[dict]]


def error_detail(code: ErrorCode) -> ErrorDetail:
    """Build the public error content from the registry."""
    return {"code": code.code, "message": code.message}


def _log(code: ErrorCode, detail: str | None, exc: BaseException | None) -> None:
    """Log the detail and the exception together in one event, when either is present."""
    if detail is None and exc is None:
        return
    emit(
        logger, "api_error", logging.ERROR if code.http_status >= 500 else logging.WARNING,
        exc=exc, status=code.http_status, error_code=code, detail=detail,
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
    body: _RequestError = {**error_detail(code)}
    if matches is not None:
        body["matches"] = matches
    raise HTTPException(code.http_status, detail=body)


def failed_update(code: ErrorCode, *, include_message: bool = False) -> dict:
    """Store the registry code for failed work, with the public message for upload status."""
    stored = error_detail(code) if include_message else {"code": code.code}
    return {"status": "failed", "error": stored}


def stored_error_code(stored: object) -> str | None:
    """Read only the code from a saved error, including historical scalar outcomes."""
    code = stored.get("code") if isinstance(stored, dict) else stored
    return code if isinstance(code, str) and code else None


def integer_label(value: object) -> str:
    """Describe an integer request field without logging text or a nested object."""
    return str(value) if type(value) is int else type(value).__name__


def install_error_handler(app: FastAPI) -> None:
    """Render every failure under the `error` key with a registry code and message."""

    def render(code: ErrorCode, status: int) -> JSONResponse:
        return JSONResponse(
            {"error": error_detail(code)}, status_code=status
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return render(code_for_status(exc.status_code), exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        log_request_validation(partial(emit, logger), exc.errors())
        return render(ErrorCode.INVALID_PARAMETERS, ErrorCode.INVALID_PARAMETERS.http_status)
