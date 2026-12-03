"""Preset catalog metadata with effective model names and no provider credentials."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ..llm.routes import (
    RouteRegistry,
    allowed_presets,
    default_preset_name,
    load_registry,
    resolve_preset,
)
from ..utils.errors import InputError


class PresetInfo(BaseModel):
    """Resolved model names and settings for a catalog choice without provider secrets."""
    name: str
    prod: bool
    models: dict[str, str]
    # names (never values) of the env vars holding the keys; left out of every dump
    api_key_envs: list[str] = Field(default_factory=list, exclude=True)
    extra: dict[str, Any] = {}  # preset keys the engine does not read (e.g. `stt`), passed on


def list_presets(
    source: Path | RouteRegistry | None = None, prod_name: str | None = None
) -> list[PresetInfo]:
    """List every preset. `source` is
    a routes file (None: ROUTES_FILE; required); `prod_name` marks the default preset
    (None: env DEFAULT_PRESET, else `default`). API/eval callers apply their own availability
    filters."""
    registry = source if isinstance(source, RouteRegistry) else load_registry(source)
    selected = prod_name or default_preset_name()
    if selected not in registry.presets:
        raise InputError(f"unknown preset {selected!r}")
    catalog = []
    for name in allowed_presets(registry):
        routes, extra = resolve_preset(name, registry)
        catalog.append(
            PresetInfo(
                name=name,
                prod=name == selected,
                models={route_name: route.litellm_id for route_name, route in routes.items()},
                api_key_envs=sorted({r.api_key_env for r in routes.values() if r.api_key_env}),
                extra=extra,
            )
        )
    return catalog
