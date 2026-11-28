"""Run-provenance models: what a run used, never any text or key values."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_serializer


class SttRun(BaseModel):  # STT provenance carried in the report; the API's STT adapters fill it
    provider: str
    model: str
    location: str | None = None
    language_requested: str
    language_detected: str | None = None
    adapter_version: str


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RouteFacts(_Model):
    litellm_id: str
    provider: str
    structured_output_mode: Literal["json_object", "json_schema"]
    temperature_effective: float | None
    params_hash: str


class PackFacts(_Model):
    id: str
    version: str
    hash: str


class RunUsage(_Model):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None


class SpanInfo(_Model):
    """How the coded span was chosen."""

    mode: Literal["whole", "explicit", "random_window"]
    start_ms: int | None = None
    end_ms: int | None = None
    start_turn: int | None = None
    end_turn: int | None = None
    duration_s: int | None = None
    seed: str

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        # Whole-session provenance has no range bounds; explicit ranges carry their form.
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
