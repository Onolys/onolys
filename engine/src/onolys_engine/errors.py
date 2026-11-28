"""Typed errors shared by all engines. The engines and the API map them to results or HTTP."""


from dataclasses import asdict

from .models.engine import RunUsage
from .validate import ValidationIssue

MAX_FIRST_ISSUES = 10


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


class InvalidCodedSpan(InputError):
    """An explicit coded span cannot be applied to this transcript."""

    code = "invalid_coded_span"


class SessionTooLong(InputError):
    """The selected portion exceeds the engine's coding limits."""

    code = "session_too_long"


class StepFailed(EngineError):
    """A pipeline step could not finish its work. In a repeated run the run is excluded."""

    code = "run_failed"


class AllRunsFailed(EngineError):
    """Every run failed, so there is nothing trustworthy to return."""

    code = "run_failed"


class OutputInvalid(EngineError):
    """An engine exhausted its schema-validation attempts; no raw output is retained.

    ``validation`` is safe for run details. ``usage`` includes every completed
    attempt, including invalid outputs, so failed evaluations can account for cost.
    """

    code = "output_invalid"
    retryable = False

    def __init__(
        self, attempts: int, issues: list[ValidationIssue], usage: RunUsage | None = None,
    ):
        super().__init__("The engine returned an answer that did not match its schema.")
        self.attempts = attempts
        self.first_issues = issues[:MAX_FIRST_ISSUES]
        self.usage = usage

    @property
    def validation(self) -> dict:
        return {
            "attempts": self.attempts,
            "first_issues": [asdict(issue) for issue in self.first_issues],
        }
