"""Load backend pricing configuration and project pinned cell usage."""

import os
from collections.abc import Mapping
from pathlib import Path

import yaml
from onolys_eval.metrics.prices import CostEstimate
from onolys_eval.metrics.prices import PriceBook as TokenPriceBook


class PriceBook(TokenPriceBook):
    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> 'PriceBook':
        # Single source: onolys/infra/prices.yaml (image: /app/config/prices.yaml) via PRICES_FILE.
        text = Path(path or os.environ['PRICES_FILE']).read_text()
        data = yaml.safe_load(text) or {}
        return cls(data.get('models', {}))


def estimate_route_cost(prices: PriceBook, run_doc: Mapping) -> CostEstimate:
    """Price saved cell usage with its pinned route; provider cost (even 0) wins."""
    usage = run_doc.get('usage') or {}
    route = run_doc['route_snapshot']['route']
    return prices.estimate(usage, route.get('litellm_id', ''))
