"""The one price resolver: provider cost first, else token rates from onolys/infra/prices.yaml."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from onolys_engine.implementation.utils.constants import PRICES_ENV
from onolys_engine.implementation.utils.errors import ConfigError


@dataclass(frozen=True)
class CostEstimate:
    cost_usd: float | None
    is_estimate: bool
    source: str | None = None
    rate_as_of: str | None = None


class PriceBook:
    def __init__(self, models: Mapping[str, dict]):
        self.models = dict(models)

    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> "PriceBook":
        """Load rates from `prices.yaml` at `path` or the path in `PRICES_FILE`.
        Raise ConfigError if neither is set.
        """
        path = path or os.environ.get(PRICES_ENV)
        if not path:
            raise ConfigError(f"{PRICES_ENV} must name the prices file")
        data = yaml.safe_load(Path(path).read_text()) or {}
        return cls(data.get("models", {}))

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
    """USD cost of `usage` for `model`; None when unknown or the price data is unusable."""
    try:
        return (prices or price_book()).estimate(usage, model).cost_usd
    except Exception:  # missing or broken price data must never block a run
        reported = (usage.get("cost_usd") if isinstance(usage, Mapping)
                    else getattr(usage, "cost_usd", None))
        return None if reported is None else float(reported)
