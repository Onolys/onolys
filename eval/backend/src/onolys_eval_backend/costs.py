"""Project pinned cell usage onto the engine's price resolver."""

from collections.abc import Mapping

from onolys_engine import CostEstimate, PriceBook


def estimate_route_cost(prices: PriceBook, run_doc: Mapping) -> CostEstimate:
    """Price saved cell usage with its pinned route; provider cost (even 0) wins."""
    usage = run_doc.get('usage') or {}
    route = run_doc['route_snapshot']['route']
    return prices.estimate(usage, route.get('litellm_id', ''))
