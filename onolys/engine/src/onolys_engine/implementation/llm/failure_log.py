"""Diagnostics for rejected model replies in enabled internal services."""

import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import uuid4

from pydantic import ValidationError

from ..utils.constants import MODEL_FAILURE_OUTPUT_PART_CHARS
from ..utils.safe_log import (
    environment_credentials,
    model_failure_logging_enabled,
    redact_credentials,
)

log = logging.getLogger("onolys_engine.model_failure")
model_stage: ContextVar[str | None] = ContextVar("model_stage", default=None)


@dataclass
class ReplyDiagnostic:
    """Hold a reply during validation so an unsuccessful attempt can be inspected."""

    model_id: str
    unit: str | None
    attempt: int
    output: str | None = field(repr=False)
    finish_reason: str | None = None
    key_env: str | None = None

    def reject(self, reason: str, error: BaseException | None = None) -> None:
        """Write the reply in ordered chunks with validation metadata and credential redaction."""
        if not model_failure_logging_enabled():
            return
        secrets = environment_credentials(self.key_env)
        provider, _, model = self.model_id.partition("/")
        issue_details = None
        if isinstance(error, ValidationError):
            # Pydantic messages and inputs may contain provider values. Structural facts suffice.
            issues = error.errors(include_url=False, include_context=False, include_input=False)
            issue_details = json.dumps([
                {"type": issue["type"], "loc": issue["loc"]} for issue in issues
            ])
            issue_details = redact_credentials(issue_details, secrets)
        elif isinstance(error, json.JSONDecodeError):
            issue_details = f"{error.msg} at line {error.lineno}, column {error.colno}"
        output = redact_credentials(self.output, secrets) if self.output is not None else None
        size = MODEL_FAILURE_OUTPUT_PART_CHARS
        parts = [output[i:i + size] for i in range(0, len(output), size)] if output else [output]
        fields = {
            "diagnostic_id": uuid4().hex,
            "provider": provider,
            "model": model or self.model_id,
            "stage": model_stage.get() or self.unit or "chat",
            "unit": self.unit,
            "attempt": self.attempt,
            "reason": reason,
            "finish_reason": self.finish_reason,
            "error_type": type(error).__name__ if error is not None else None,
            "validation_issues": issue_details,
            "output_parts": len(parts),
        }
        fields = {name: value for name, value in fields.items() if value is not None}
        for i, part in enumerate(parts, 1):
            log.error("model_output_failed", extra={
                "fields": {**fields, "output_part": i}, "failed_model_output": part,
            })
