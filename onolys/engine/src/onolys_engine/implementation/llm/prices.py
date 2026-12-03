"""The one price resolver: provider cost first, else token rates from onolys/infra/prices.yaml."""

import logging
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from onolys_engine.implementation.utils.constants import PRICES_ENV
from onolys_engine.implementation.utils.errors import ConfigError
from onolys_engine.implementation.utils.safe_log import log_event

type PriceRate = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class ModelPrice(BaseModel):
    """Token pricing metadata, with a snapshot date when a rate is known."""
    model_config = ConfigDict(extra="forbid", strict=True)

    input_usd_per_million: PriceRate | None = None
    output_usd_per_million: PriceRate | None = None
    rate_as_of: str | date | None = None
    source: str | None = None

    @model_validator(mode="after")
    def require_rate_snapshot(self) -> Self:
        """Require a nonblank snapshot date as soon as either token rate is set."""
        has_rate = self.input_usd_per_million is not None or self.output_usd_per_million is not None
        if has_rate and (self.rate_as_of is None or not str(self.rate_as_of).strip()):
            raise ValueError("rate_as_of is required when a rate is set")
        return self


class PriceFile(BaseModel):
    """The catalog of token rate records, including models with no quoted rate."""
    model_config = ConfigDict(extra="forbid")

    models: dict[str, ModelPrice | None]


@dataclass(frozen=True)
class CostEstimate:
    """A call cost with its source and whether it was estimated from token counts."""
    cost_usd: float | None
    is_estimate: bool
    source: str | None = None
    rate_as_of: str | None = None


class PriceBook:
    """Holds per-model token rates for estimating USD costs when the provider omits the cost."""
    def __init__(self, models: Mapping[str, dict | None]):
        self.models = dict(models)

    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> "PriceBook":
        """Load rates from `prices.yaml` at `path` or the path in `PRICES_FILE`.
        Raise ConfigError if the file is missing, unreadable, or invalid.
        """
        path = path or os.environ.get(PRICES_ENV)
        if not path:
            raise ConfigError(f"{PRICES_ENV} must name the prices file")
        try:
            data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
            price_file = PriceFile.model_validate(data)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            raise ConfigError(f"cannot load prices file {path}: {exc}") from exc
        return cls(price_file.model_dump(mode="json", exclude_unset=True)["models"])

    def estimate(self, usage: Any, model: str) -> CostEstimate:
        """Prefer reported provider cost, including zero, over token estimates.

        input_tokens already includes cached input. Cache counters are intentionally
        not added again. A mixed-model total must not be priced as one model: callers
        should pass per-model usage, or leave mixed/unknown models unpriced. A model
        without explicit rates is unpriced (None), never free.
        """
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump()
        elif hasattr(usage, "__dataclass_fields__"):
            usage = {k: getattr(usage, k) for k in usage.__dataclass_fields__}
        usage = usage or {}
        reported = usage.get("cost_usd")
        if reported is not None:
            return CostEstimate(float(reported), False, "usage.cost_usd")
        entry = self.models.get(model) or {}
        input_rate = entry.get("input_usd_per_million")
        output_rate = entry.get("output_usd_per_million")
        if input_rate is None or output_rate is None:
            return CostEstimate(None, True, entry.get("source"), entry.get("rate_as_of"))
        rates = (float(input_rate), float(output_rate))
        if any(not math.isfinite(rate) or rate < 0 for rate in rates):
            raise ValueError("Prices must be finite and non-negative")
        cost = (usage.get("input_tokens", 0) * rates[0]
                + usage.get("output_tokens", 0) * rates[1]) / 1_000_000
        return CostEstimate(cost, True, entry.get("source"), str(entry.get("rate_as_of", "")))


@cache
def price_book() -> PriceBook:
    """The book for `PRICES_FILE` (empty when unset); read once per process."""
    return PriceBook.from_yaml() if os.environ.get(PRICES_ENV) else PriceBook({})


def resolve_cost(usage: Any, model: str, prices: PriceBook | None = None) -> float | None:
    """Keep a reported USD cost or estimate it from rates when available."""
    reported = (usage.get("cost_usd") if isinstance(usage, Mapping)
                else getattr(usage, "cost_usd", None))
    if reported is not None:
        return float(reported)
    try:
        return (prices or price_book()).estimate(usage, model).cost_usd
    except ConfigError:
        log_event("price_rates_unavailable", logging.WARNING)
    except Exception:  # Estimation may fail on unvalidated usage or direct PriceBook entries.
        pass
    return None
