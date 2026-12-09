"""Eval's policy for content-free event codes, identifiers and counters."""

import logging
from typing import Literal

from onolys_api.utils.log import PhiFilter, install_handler, make_structured_handler
from onolys_engine import LOG_FIELDS

# The engine can log a provider message in the product. In eval, keep only its diagnostic codes
# and metrics, alongside the eval backend's own event fields.
_ALLOWED_FIELDS = (LOG_FIELDS - {"provider_error", "failure"}) | {
    "attempt",
    "cell",
    "dataset_id",
    "detail",
    "email_hash",
    "error_code",
    "failure_class",
    "eval_run_id",
    "n",
    "operation",
    "saved",
    "upload_id",
}


def configure_logging(code_version: str = "dev") -> None:
    """Route eval, engine, and server logs through the structured privacy filter."""
    install_handler(
        make_structured_handler(
            PhiFilter(
                code_version,
                allowed_fields=_ALLOWED_FIELDS,
                event_loggers=("onolys_eval_backend.", "onolys_engine"),
            )
        ),
        route_uvicorn=True,
    )


def emit(
    logger: logging.Logger,
    event: str,
    level: int = logging.INFO,
    *,
    exc_info: BaseException | None = None,
    **fields,
) -> None:
    """Log a fixed event name and content-free fields. `exc_info` is the standard logging
    argument: the handler's filters reduce it to the exception class."""
    kept = {name: value for name, value in fields.items() if value is not None}
    logger.log(level, event, extra={"fields": kept}, exc_info=exc_info)


def log_unavailable(
    logger: logging.Logger,
    operation: str,
    failure_class: Literal["absent", "invalid", "infrastructure"],
    error: BaseException | None = None,
    **ids,
) -> None:
    """Log why a request was refused: the operation, whether the data was absent, invalid
    or its store failed, and safe identifiers. Never the message or the content."""
    emit(
        logger,
        "request_unavailable",
        logging.ERROR if failure_class == "infrastructure" else logging.WARNING,
        operation=operation,
        failure_class=failure_class,
        exc_class=type(error).__name__ if error is not None else None,
        **ids,
    )
