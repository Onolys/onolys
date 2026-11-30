"""Model-route registry and presets.

Model choice is data: the default routes in `constants.py`, overridden by the routes and presets
a YAML file (the path in env ROUTES_FILE) defines. A run uses one route, a tier name
(`cheap|mid|strong`), chosen by its preset or override. Env overrides (applied to the base
routes, before a preset's overrides):
LLM_PROVIDER + LLM_MODEL (both or neither; validated against models.yaml) set the text routes'
`litellm_id`, `api_key_env` and `caching_mode`;
LLM_EFFORT overrides reasoning_effort on concrete text routes, validated for their models;
LLM_RESPONSE_FORMAT sets `structured_output_mode` on every full route.
"""

import copy
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import yaml

from onolys_engine.constants import (
    CACHING_MODES,
    COMBO_TIMEOUT_S,
    DEFAULT_BACKOFF_S,
    DEFAULT_CONTEXT_TOKENS,
    DEFAULT_MAX_CONCURRENCY,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_PRESET_ENV,
    DEFAULT_PRESET_NAME,
    DEFAULT_PRESETS,
    DEFAULT_ROUTES,
    DEFAULT_TIMEOUT_S,
    EFFORT_ENV,
    MODEL_ENV,
    MODELS_ENV,
    PROVIDER_ENV,
    RESPONSE_FORMAT_ENV,
    ROUTES_ENV,
    STRUCTURED_OUTPUT_MODES,
    TIMEOUT_TOKENS,
)
from onolys_engine.errors import ConfigError, InputError
from onolys_engine.llm.models import Model, find_model, load_models

# Routes overridden by LLM_PROVIDER/LLM_MODEL.
_TEXT_ROUTES = ("cheap", "mid", "strong")
_FIELDS = {
    "litellm_id",
    "api_key_env",
    "structured_output_mode",
    "caching_mode",
    "supports_temperature",
    "max_output_tokens",
    "context_tokens",
    "timeout_s",
    "max_concurrency",
    "max_retries",
    "backoff_s",
    "extra_params",
}


@dataclass(frozen=True)
class Route:
    litellm_id: str
    api_key_env: str | None = None
    structured_output_mode: Literal[*STRUCTURED_OUTPUT_MODES] = "json_object"
    caching_mode: Literal[*CACHING_MODES] = "none"
    supports_temperature: bool = True
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    context_tokens: int = DEFAULT_CONTEXT_TOKENS
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY
    max_retries: int = DEFAULT_MAX_RETRIES
    backoff_s: float = DEFAULT_BACKOFF_S
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Preset:
    routes: dict[str, dict]
    extra: dict[str, Any] = field(default_factory=dict)  # any other key (e.g. `stt`), passed on


@dataclass(frozen=True)
class RouteRegistry:
    raw_routes: dict[str, dict]
    presets: dict[str, Preset]

    def routes(self) -> dict[str, Route]:
        return _resolve_all(self.raw_routes)


def routes_path() -> Path | None:
    """The routes file named by env ROUTES_FILE, or None (the defaults in `constants.py`)."""
    env = os.environ.get(ROUTES_ENV)
    if not env:
        return None
    p = Path(env)
    if not p.is_file():
        raise ConfigError(f"{ROUTES_ENV}={env!r} is not a file")
    return p


def _llm_override(env: dict[str, str], models_path: Path | None) -> dict[str, str] | None:
    """Validate LLM_PROVIDER/LLM_MODEL against models.yaml; None when neither is set."""
    provider = env.get(PROVIDER_ENV) or ""
    model = env.get(MODEL_ENV) or ""
    if not provider and not model:
        return None
    if not provider or not model:
        raise ConfigError(f"{PROVIDER_ENV} and {MODEL_ENV} must be set together")
    path = Path(env[MODELS_ENV]) if env.get(MODELS_ENV) else models_path
    if path is None or not path.is_file():
        # Packaged default routes have no models.yaml beside them; say what to set.
        raise ConfigError(
            f"{PROVIDER_ENV}/{MODEL_ENV} need a models file: set MODELS_FILE (looked for {path})"
        )
    entries = load_models(path)
    providers = sorted({m.provider for m in entries.values()})
    owners = [m for m in entries.values() if m.provider == provider]
    if not owners:
        raise ConfigError(f"{PROVIDER_ENV}={provider!r} unknown; expected one of {providers}")
    if m := find_model(entries, provider, model):
        if m.kind == "classifier":
            raise ConfigError(
                f"{PROVIDER_ENV}/{MODEL_ENV} require a chat model. "
                f"{provider}/{model} is a classifier."
            )
        return {
            "litellm_id": f"{provider}/{model}",
            "api_key_env": m.api_key_env,
            "caching_mode": m.caching_mode,
        }
    known = sorted(t for m in owners for t in m.tiers)
    raise ConfigError(f"{MODEL_ENV}={model!r} unknown for provider {provider!r}; expected {known}")


def _apply_effort(raw: dict[str, dict], effort: str, entries: dict[str, Model]) -> None:
    """Apply effort before presets, checking the actual model of each concrete text route."""
    for name in _TEXT_ROUTES:
        if name not in raw or "alias" in raw[name]:
            continue
        entry = raw[name]
        provider, _, tier = entry.get("litellm_id", "").partition("/")
        model = find_model(entries, provider, tier)
        if model is None or effort not in model.tiers[tier].efforts:
            allowed = model.tiers[tier].efforts if model else ()
            raise ConfigError(
                f"{EFFORT_ENV}={effort!r} unsupported for route {name!r} "
                f"({provider}/{tier}); expected one of {allowed}"
            )
        entry["extra_params"] = {**entry.get("extra_params", {}), "reasoning_effort": effort}
        # Thinking tokens count against the output cap: raise (never lower) cap and timeout.
        cap = model.max_output_tokens
        base_cap = entry.get("max_output_tokens", Route.max_output_tokens)
        if cap > base_cap:
            entry["max_output_tokens"] = cap
            entry["timeout_s"] = max(entry.get("timeout_s", Route.timeout_s), output_timeout_s(cap))


def _apply_env(
    raw: dict[str, dict], env: dict[str, str], models_path: Path | None = None
) -> dict[str, dict]:
    # These values also cross the GitHub-output / Cloud Run env boundary. Exact tokens only;
    # trimming could hide newlines or whitespace that changes the deployed value.
    for key in (PROVIDER_ENV, MODEL_ENV, EFFORT_ENV):
        if value := env.get(key):
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", value):
                raise ConfigError(f"{key} must be a lowercase configuration token")
    out = {k: dict(v) for k, v in raw.items()}
    override = _llm_override(env, models_path)
    if override:
        # Aliases follow their target, so only concrete text routes are rewritten.
        for name in _TEXT_ROUTES:
            if name in out and "alias" not in out[name]:
                out[name].update(override)
    if effort := env.get(EFFORT_ENV):
        path = Path(env[MODELS_ENV]) if env.get(MODELS_ENV) else models_path
        if path is None or not path.is_file():
            raise ConfigError(f"{EFFORT_ENV} needs a models file: set MODELS_FILE")
        _apply_effort(out, effort, load_models(path))
    fmt = env.get(RESPONSE_FORMAT_ENV)
    if fmt:
        for entry in out.values():
            if "alias" not in entry:
                entry["structured_output_mode"] = fmt
    return out


def load_registry(path: Path | None = None, env: dict[str, str] | None = None) -> RouteRegistry:
    """The default routes and presets, overridden by the routes file (`path`, else ROUTES_FILE),
    with env overrides applied; validated."""
    env = dict(os.environ) if env is None else env
    src = path or routes_path()
    data: dict[str, Any] = {}
    if src is not None:
        data = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ConfigError(f"routes file {src} must be a mapping")
    presets_raw = {**copy.deepcopy(DEFAULT_PRESETS), **(data.pop("presets", None) or {})}
    if not isinstance(presets_raw, dict):
        raise ConfigError("`presets` must be a mapping")
    raw = {**copy.deepcopy(DEFAULT_ROUTES), **{k: v for k, v in data.items()
                                             if not str(k).startswith("_")}}
    for name, entry in raw.items():
        if not isinstance(entry, dict):
            raise ConfigError(f"route {name!r} must be a mapping")
    presets = {}
    for pname, p in presets_raw.items():
        p = dict(p or {})
        presets[str(pname)] = Preset(routes=dict(p.pop("routes", None) or {}), extra=p)
    models = src.parent.parent / "models.yaml" if src is not None else None
    reg = RouteRegistry(_apply_env(raw, env, models), presets)
    reg.routes()  # validate base
    for pname in presets:
        _resolve_all(_overlay(reg.raw_routes, presets[pname].routes))
    return reg


def _overlay(base: dict[str, dict], overrides: dict[str, dict]) -> dict[str, dict]:
    out = {k: dict(v) for k, v in base.items()}
    for name, ov in overrides.items():
        if name not in out:
            raise ConfigError(f"preset overrides unknown route {name!r}")
        if "alias" in ov:
            out[name] = dict(ov)
            continue
        cur = out[name]
        if "alias" in cur:
            cur = dict(_resolve_entry(out, name))
        out[name] = {**cur, **ov}
    return out


def _resolve_entry(raw: dict[str, dict], name: str) -> dict:
    seen: list[str] = []
    cur = name
    while True:
        if cur not in raw:
            raise ConfigError(f"route {cur!r} not defined (referenced by {name!r})")
        entry = raw[cur]
        if "alias" not in entry:
            return entry
        if cur in seen:
            raise ConfigError(f"alias cycle at route {cur!r}")
        seen.append(cur)
        cur = entry["alias"]


def _build(name: str, entry: dict) -> Route:
    unknown = set(entry) - _FIELDS
    if unknown:
        raise ConfigError(f"route {name!r}: unknown field(s) {sorted(unknown)}")
    if not entry.get("litellm_id"):
        raise ConfigError(f"route {name!r}: `litellm_id` is required")
    route = Route(**entry)
    if route.structured_output_mode not in STRUCTURED_OUTPUT_MODES:
        raise ConfigError(
            f"route {name!r}: structured_output_mode must be one of {STRUCTURED_OUTPUT_MODES}"
        )
    if route.caching_mode not in CACHING_MODES:
        raise ConfigError(f"route {name!r}: caching_mode must be one of {CACHING_MODES}")
    if not isinstance(route.extra_params, dict):
        raise ConfigError(f"route {name!r}: extra_params must be a mapping")
    return replace(route, extra_params=dict(route.extra_params))


def _resolve_all(raw: dict[str, dict]) -> dict[str, Route]:
    return {name: _build(name, _resolve_entry(raw, name)) for name in raw}


def default_preset_name(env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    return env.get(DEFAULT_PRESET_ENV) or DEFAULT_PRESET_NAME


def resolve_preset(
    name: str | None = None,
    registry: RouteRegistry | None = None,
    env: dict[str, str] | None = None,
) -> tuple[dict[str, Route], dict[str, Any]]:
    """(routes view, the preset's extra keys, e.g. `stt`). `name` None -> DEFAULT_PRESET. Unknown
    name: InputError."""
    reg = registry or load_registry(env=env)
    pname = name or default_preset_name(env)
    preset = reg.presets.get(pname)
    if preset is None:
        if pname != DEFAULT_PRESET_NAME:
            raise InputError(f"unknown preset {pname!r}")
        preset = Preset(routes={})
    return _resolve_all(_overlay(reg.raw_routes, preset.routes)), dict(preset.extra)


def check_api_keys(routes: dict[str, Route], env: dict[str, str] | None = None) -> None:
    """Startup check: every route's `api_key_env` must be set; the error names the variable."""
    env = os.environ if env is None else env
    missing: dict[str, list[str]] = {}
    for name, r in routes.items():
        if r.api_key_env and not env.get(r.api_key_env):
            missing.setdefault(r.api_key_env, []).append(name)
    if missing:
        parts = [f"{var} (routes: {', '.join(sorted(n))})" for var, n in sorted(missing.items())]
        raise ConfigError("LLM API key environment variable not set: " + "; ".join(parts))


# Output cap (incl. reasoning) is the model's own max output: thinking tokens count against it and a
# truncated answer is a permanent LLMBadOutput. All current models allow >= 64000.


def output_timeout_s(max_output_tokens: int) -> float:
    """Timeout for a route with this output cap: COMBO_TIMEOUT_S per 64000 tokens, never less."""
    return max(COMBO_TIMEOUT_S, COMBO_TIMEOUT_S * max_output_tokens / TIMEOUT_TOKENS)


def route_for_combo(base: Route, model: Model, tier: str, effort: str) -> Route:
    """Apply one validated model selection while retaining the route's execution policy."""
    if tier not in model.tiers or effort not in model.tiers[tier].efforts:
        raise InputError("Unknown model tier or unsupported effort.")
    extra_params = dict(base.extra_params)
    if model.kind == "classifier":
        extra_params.pop("reasoning_effort", None)
    else:
        extra_params["reasoning_effort"] = effort
    return replace(
        base,
        litellm_id=f"{model.provider}/{tier}",
        api_key_env=model.api_key_env,
        caching_mode=model.caching_mode,
        supports_temperature=model.supports_temperature,
        context_tokens=model.context_tokens,
        max_output_tokens=model.max_output_tokens,
        timeout_s=output_timeout_s(model.max_output_tokens),
        max_concurrency=(
            model.max_concurrency if model.max_concurrency is not None else base.max_concurrency
        ),
        extra_params=extra_params,
    )


def allowed_presets(registry: RouteRegistry | None = None) -> list[str]:
    reg = registry or load_registry()
    return sorted(reg.presets) or [DEFAULT_PRESET_NAME]


__all__ = [
    "Preset",
    "Route",
    "RouteRegistry",
    "allowed_presets",
    "check_api_keys",
    "default_preset_name",
    "load_registry",
    "resolve_preset",
    "route_for_combo",
    "routes_path",
]
