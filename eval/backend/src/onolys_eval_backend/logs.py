"""Eval's ordinary log allowlist and its shared failed-model-output policy."""

import logging

from onolys_api.utils.log import (
    LogException,
    PhiFilter,
    emit_event,
    install_handler,
    make_structured_handler,
)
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
    "eval_run_id",
    "n",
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
    exc: LogException | None = None,
    **fields,
) -> None:
    """Log an Eval event with content-free fields and an optional exception class."""
    emit_event(logger, event, level, fields, exc=exc)
