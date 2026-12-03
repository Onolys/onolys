"""Typed errors shared by all engines. The engines and the API map them to results or HTTP."""

from dataclasses import asdict
from typing import TYPE_CHECKING

from onolys_engine.implementation.utils.constants import (
    INVALID_CODED_SPAN_CODE,
    MAX_FIRST_ISSUES,
    OUTPUT_INVALID_CODE,
    RUN_FAILED_CODE,
    SESSION_TOO_LONG_CODE,
)

from .validate import ValidationIssue

if TYPE_CHECKING:  # the provenance models import the route loader, which imports this module
    from ..scoring.provenance import RunUsage


class EngineError(Exception):
    """Base class for all Onolys errors."""


class RunAborted(Exception):
    """Raised by a progress callback to stop a run on purpose (e.g. the user cancelled).

    Engines must let it propagate out of the callback; every other callback error is ignored.
    Deliberately not an `EngineError`: it is a stop signal, not a failure to map."""


class InputError(EngineError):
    """The caller supplied invalid input (bad transcript, unknown preset, ...)."""


class ConfigError(EngineError):
    """Deployment configuration is invalid (bad routes file, unset API-key variable)."""


class InvalidCodedSpan(EngineError):
    """An explicit coded span cannot be applied to this transcript (an input problem, but not an
    `InputError`: callers map it to its own code)."""

    code = INVALID_CODED_SPAN_CODE


class SessionTooLong(EngineError):
    """The selected portion exceeds the engine's coding limits (an input problem, but not an
    `InputError`: callers map it to its own code)."""

    code = SESSION_TOO_LONG_CODE


class StepFailed(EngineError):
    """A pipeline step could not finish its work."""

    code = RUN_FAILED_CODE


class AllRunsFailed(EngineError):
    """Every run failed, so there is nothing trustworthy to return."""

    code = RUN_FAILED_CODE


class OutputInvalid(EngineError):
    """An engine exhausted its schema-validation attempts; no raw output is retained.

    ``validation`` is safe for run details. ``usage`` includes every completed
    attempt, including invalid outputs, so failed evaluations can account for cost.
    """

    code = OUTPUT_INVALID_CODE
    retryable = False

    def __init__(
        self, attempts: int, issues: list[ValidationIssue], usage: "RunUsage | None" = None,
    ):
        super().__init__("The engine returned an answer that did not match its schema.")
        self.attempts = attempts
        self.first_issues = issues[:MAX_FIRST_ISSUES]
        self.usage = usage

    @property
    def validation(self) -> dict:
        """Expose the attempt count and first sanitized issues for run diagnostics."""
        return {
            "attempts": self.attempts,
            "first_issues": [asdict(issue) for issue in self.first_issues],
        }
