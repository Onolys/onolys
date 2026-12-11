"""Engine logging: `log_event` and the static `LOG_FIELDS`.

The engine only names the fields it emits; the PHI allowlist (these names plus the API's own),
text-like name blocking, value caps and JSON output are enforced by the API's log handler.
"""

import json
import logging
import os
import re
from collections.abc import Iterable

from onolys_engine.implementation.utils.constants import (
    PROVIDER_ECHO_MARKERS,
    PROVIDER_ERROR_MAX_CHARS,
)

log = logging.getLogger("onolys_engine")



_CREDENTIALS = (
    re.compile(r"(?i)\bbearer\s+[^\s\"',;}]+"),
    re.compile(
        r"(?i)([\"']?(?:api[_-]?key|x-api-key|x-goog-api-key|access_token|key)[\"']?\s*[:=]\s*)"
        r"[\"']?[^\s,;}\"'&]+"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
)
_QUOTED = re.compile(r"\"[^\"]{21,}\"|'[^']{21,}'|`[^`]{21,}`")
_REPLY_CREDENTIAL = re.compile(
    r"(?i)(\b(?:api[_-]?key|x-goog-api-key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)"
    r"[\"']?\s*[:=]\s*[\"']?)[^\s,;}\"'&]+"
)


def sanitize_provider_text(text, secrets: Iterable[str] = ()) -> str:
    """The one redaction pass over provider error text. Known `secrets` (request text, key
    values) go first, in plain, repr and JSON form; then the first line only, echo markers cut,
    credentials and long quoted spans redacted, 300 chars."""
    out = _redact_values(str(text).strip(), secrets)
    out = (out.strip().splitlines() or [""])[0]
    for marker in PROVIDER_ECHO_MARKERS:
        out = out.split(marker, 1)[0]
    out = _redact_patterns(out, _CREDENTIALS[1])
    out = _QUOTED.sub('"<redacted>"', out)
    return out[:PROVIDER_ERROR_MAX_CHARS]


def redact_credentials(out: str, secrets: Iterable[str] = ()) -> str:
    """Remove known secrets and recognizable credentials while retaining the rest of the text."""
    return _redact_patterns(_redact_values(out, secrets), _REPLY_CREDENTIAL)


def _redact_patterns(out: str, labeled_credential: re.Pattern) -> str:
    """Remove recognizable bearer, labeled, and OpenAI credentials."""
    out = _CREDENTIALS[0].sub("Bearer <redacted>", out)
    out = labeled_credential.sub(r"\1<redacted>", out)
    return _CREDENTIALS[2].sub("<redacted>", out)


def environment_credentials(key_env: str | None) -> list[str]:
    """Read values from credential environment variables, including the route's named key."""
    return [
        value for name, value in os.environ.items()
        if value and (name == key_env or any(
            part in name.upper() for part in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        ))
    ]


def _redact_values(out: str, secrets: Iterable[str]) -> str:
    """Replace literal and escaped forms of named sensitive values."""
    forms = {f for s in secrets if s for f in (s, repr(s)[1:-1], json.dumps(s)[1:-1])}
    for value in sorted(forms, key=len, reverse=True):
        out = out.replace(value, "<redacted>")
    return out


def model_failure_logging_enabled() -> bool:
    """Allow response diagnostics only in explicitly enabled staging-profile services."""
    return (
        os.environ.get("ENV") == "staging" and os.environ.get("LOG_FAILED_MODEL_OUTPUTS") == "true"
    )


def log_event(event: str, level: int = logging.INFO, **fields) -> None:
    """Log one event with ids, counts and statuses only (``fields`` ride on ``record.fields``)."""
    log.log(level, "%s", event, extra={"fields": fields})
