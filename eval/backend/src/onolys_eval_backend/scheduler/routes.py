"""Build a complete immutable execution route from one validated model selection."""
from onolys_engine import InputError
from onolys_engine.support import resolve_preset, route_for_combo

from onolys_eval_backend.eval_cells import RouteSnapshot


def route_snapshot(services, preset: str, combo: dict) -> RouteSnapshot:
    """Resolve the selected tier and effort against the preset's middle route for replay."""
    model = services.models.get(combo["model"])
    if model is None:
        raise InputError("Unknown eval model.")
    base = resolve_preset(preset, services.routes)[0]["mid"]
    return RouteSnapshot(route=route_for_combo(base, model, combo["tier"], combo["effort"]))
