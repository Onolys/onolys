"""The evaluation engines the API serves: the pipeline `miti` engine, and (eval only) the one-shot
variants."""

import os
from collections.abc import Mapping
from functools import cache
from importlib.metadata import version
from typing import Any

from onolys_engine import (
    EFFORTS,
    Engine,
    InputError,
    combo_routes,
    load_models,
    models_path,
    resolve_preset,
)
from onolys_oneshot import OneshotEngine, config_names

from onolys_api.config import Settings

MITI = "miti"


@cache
def miti_engine() -> Engine:
    """The loaded MITI evaluation (its pipeline and protocol are read once)."""
    return Engine.load(MITI)


def resolve_oneshot(settings: Settings, engine_id: str) -> OneshotEngine:
    """`oneshot:<variant>` -> a variant-bound one-shot engine, eval only.

    Anything else, or a one-shot id while `eval_mode` is off, is an `InputError`."""
    kind, _, variant = engine_id.partition(":")
    if kind == "oneshot" and settings.eval_mode and variant in config_names():
        return OneshotEngine(config=variant)
    raise InputError("Unknown eval engine.")


def engine_version(settings: Settings, engine_id: str) -> str:
    if engine_id == MITI:
        return version("onolys-engine")
    return resolve_oneshot(settings, engine_id).version


def override_routes(settings: Settings, base: dict, override: Mapping[str, Any]) -> dict:
    """Eval only: the preset's routes re-pointed at one (model, tier, effort) combo."""
    models = load_models(models_path(os.environ, settings.routes_file or None))
    model = models.get(override.get("model"))
    if model is None or override.get("tier") not in model.tiers:
        raise InputError("Unknown eval model or tier.")
    effort = override.get("effort")
    if effort not in EFFORTS or effort not in model.tiers[override["tier"]].efforts:
        raise InputError("Unknown eval effort.")
    return combo_routes(base, model, override["tier"], effort)


def eval_snapshot(settings, preset, engine_id, override) -> tuple[dict, str]:
    """(route snapshot, engine version) of an eval run: the single source of truth.

    Eval callers MUST build `EvalRunInfo.resolved_route` / `engine_version` with this function;
    the worker rebuilds the same pair from it and fails the run as `eval_config_drift` on any
    difference, so a second implementation would make every eval run fail."""
    routes, _ = resolve_preset(preset)
    if override:
        routes = override_routes(settings, routes, override)
    route = next(iter(routes.values()))
    effort = (override or {}).get("effort") or route.extra_params.get("reasoning_effort")
    snapshot = {
        "litellm_id": route.litellm_id,
        "effort": effort,
        "max_output_tokens": route.max_output_tokens,
        "context_tokens": route.context_tokens,
        "supports_temperature": route.supports_temperature,
        "caching_mode": route.caching_mode,
    }
    return snapshot, engine_version(settings, engine_id)
