"""Run provenance helpers: content hashes, route facts and usage totals."""

import dataclasses
import hashlib
import json
import os
from collections.abc import Iterable
from pathlib import Path

from onolys_engine.constants import GIT_SHA_ENV, HASH_LENGTH
from onolys_engine.llm.routes import Route
from onolys_engine.models.run_info import RouteFacts, RunUsage

_USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def hash_files(paths: Iterable[Path], length: int = HASH_LENGTH) -> str:
    """Truncated sha256 over the concatenated bytes of `paths`, in the order given."""
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:length]


def code_version() -> str:
    return os.environ.get(GIT_SHA_ENV) or "unknown"


def provider_of(litellm_id: str) -> str:
    return litellm_id.split("/", 1)[0] if "/" in litellm_id else "unknown"


def route_facts(route: Route, temperature: float = 0.0) -> RouteFacts:
    """Facts about a resolved route. `params_hash` covers the whole entry (the key's env var
    name at most, never its value). `temperature` is what the client sends by default."""
    entry = json.dumps(dataclasses.asdict(route), sort_keys=True, default=str)
    return RouteFacts(
        litellm_id=route.litellm_id,
        provider=provider_of(route.litellm_id),
        structured_output_mode=route.structured_output_mode,
        temperature_effective=temperature if route.supports_temperature else None,
        params_hash=hashlib.sha256(entry.encode()).hexdigest()[:HASH_LENGTH],
    )


def usage_of(records: Iterable[dict]) -> RunUsage:
    """Calls and token totals of metrics records."""
    rows = list(records)
    return RunUsage(calls=len(rows), **{k: sum(r[k] for r in rows) for k in _USAGE_KEYS})
