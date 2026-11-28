"""The output and usage of an evaluation run."""

from typing import Any

from pydantic import BaseModel, ConfigDict


class RunUsage(BaseModel):
    """Common usage counters, with optional engine-specific cache counters."""

    model_config = ConfigDict(extra="allow")

    input_tokens: int
    output_tokens: int
    calls: int
    cost_usd: float | None = None


class RunInfo(BaseModel):
    """Common usage plus engine-specific run provenance."""

    model_config = ConfigDict(extra="allow")

    usage: RunUsage | None = None


class EngineResult(BaseModel):
    output: dict
    artifacts: Any = None
    run_info: RunInfo
