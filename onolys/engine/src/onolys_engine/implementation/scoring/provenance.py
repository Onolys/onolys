"""Run provenance: the models a run reports (what it used, never any text or key values) and the
helpers that build them: content hashes, route facts and usage totals."""

import dataclasses
import hashlib
import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_serializer

from onolys_engine.implementation.llm.routes import Route
from onolys_engine.implementation.utils.constants import (
    FIXTURE_MODEL,
    GIT_SHA_ENV,
    HASH_LENGTH,
    STRUCTURED_OUTPUT_MODES,
    USAGE_COUNTERS,
)


# A docstring here would change the public product API schema.
# A record of the provider and settings used to transcribe audio.
class SttRun(BaseModel):  # noqa: D101
    provider: str
    model: str
    location: str | None = None
    language_requested: str
    language_detected: str | None = None
    adapter_version: str


class _Model(BaseModel):
    """Rejects unrecognized fields in the report's provenance records."""
    model_config = ConfigDict(extra="forbid")


class RouteFacts(_Model):
    """Records the provider model and effective settings used for an engine run."""
    litellm_id: str
    provider: str
    structured_output_mode: Literal[*STRUCTURED_OUTPUT_MODES]
    temperature_effective: float | None
    params_hash: str


class PackFacts(_Model):
    """Identifies the exact protocol release and content used to score the session."""
    id: str
    version: str
    hash: str


class RunUsage(_Model):
    """Totals calls and tokens for a stage. Cost is absent if any call has no price."""
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None


class SpanInfo(_Model):
    """How the coded span was chosen."""

    mode: Literal["whole", "explicit"]
    start_ms: int | None = None
    end_ms: int | None = None
    start_turn: int | None = None
    end_turn: int | None = None
    duration_s: int | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        # Whole-session provenance has no range bounds; explicit ranges carry their form.
        """Leave out unused time or turn bounds, including all bounds for a whole session."""
        return {key: value for key, value in handler(self).items()
                if key not in {"start_ms", "end_ms", "start_turn", "end_turn"} or value is not None}


class RunInfo(_Model):
    """Provenance of one engine run. Never holds text or key values."""

    engine: str
    code_version: str
    preset: str | None = None
    routes: dict[str, RouteFacts] = {}
    stt: SttRun | None = None
    pack: PackFacts | None = None
    prompt_hashes: dict[str, str] = {}
    n_runs: int = 1
    usage: RunUsage = RunUsage()
    span: SpanInfo | None = None


def hash_files(paths: Iterable[Path], length: int = HASH_LENGTH) -> str:
    """Truncated SHA-256 over the files in order, skipping YAML loader headers."""
    h = hashlib.sha256()
    for value in paths:
        path = Path(value)
        data = path.read_bytes()
        if path.suffix in {".yaml", ".yml"}:
            header = re.match(rb"# Loaded by [\w.]+:[\w.]+ -> \w+\r?\n", data)
            if header:
                data = data[header.end():]
        h.update(data)
    return h.hexdigest()[:length]


def code_version() -> str:
    """Read the deployed commit identifier, using 'unknown' when it was not recorded."""
    return os.environ.get(GIT_SHA_ENV) or "unknown"


def provider_of(litellm_id: str) -> str:
    """Take the prefix before the first slash in a LiteLLM ID, or use 'unknown'."""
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


def fixture_route_facts() -> RouteFacts:
    """Fixture replies are validated locally. There are no provider or sampling parameters."""
    return RouteFacts(
        litellm_id=FIXTURE_MODEL,
        provider=FIXTURE_MODEL,
        structured_output_mode="json_schema",
        temperature_effective=None,
        params_hash=hashlib.sha256(b"{}").hexdigest()[:HASH_LENGTH],
    )


def usage_of(records: Iterable[dict]) -> RunUsage:
    """Calls, tokens and cost of metrics records (cost is None if any record has no price)."""
    rows = list(records)
    prices = [r["cost_usd"] for r in rows]
    return RunUsage(
        calls=len(rows),
        cost_usd=None if any(p is None for p in prices) else sum(prices),
        **{k: sum(r[k] for r in rows) for k in USAGE_COUNTERS},
    )
