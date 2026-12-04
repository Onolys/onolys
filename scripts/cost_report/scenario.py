"""Layer 7: design estimate beside measured unit costs, and the scenario table.

`build(measured, scenarios, design)` returns plain data:

    measured:  {"3": layer 3 dict | None, "5": layer 5 dict | None}  (layers.py output)
    scenarios: list of `--scenario` strings or dicts from `parse_scenario`
    result:    {"design": {...design.toml values + caps},
                "comparison": [{"name", "design", "measured", "used"}],
                "scenarios": [{"inputs", "per_user_month", "variable_usd", "fixed_usd", "cost_usd",
                               "price_usd", "worst_case", "sources"}]}

Unit costs use the measured value when present, else the design estimate (LLM only: list prices from
design.toml), else count as 0 and are labelled `unpriced`. Interviews are counted inside sessions.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

DESIGN_PATH = Path(__file__).resolve().parent / "design.toml"
MONTH_DAYS = 365.25 / 12
KEYS = ("users", "sessions", "interviews", "margin", "audio_min", "interview_min")
DESIGN_PROVIDER = "anthropic_sonnet"


class ScenarioError(ValueError):
    """Bad `--scenario` string."""


def load_design(path: Path = DESIGN_PATH) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def parse_scenario(text: str) -> dict:
    """Parse `users=50,sessions=20,interviews=10,margin=70[,audio_min=,interview_min=]`."""
    vals: dict[str, float] = {}
    for part in text.split(","):
        key, sep, raw = part.strip().partition("=")
        if not sep:
            raise ScenarioError(f"scenario '{text}': expected key=value, got '{part}'")
        if key not in KEYS:
            raise ScenarioError(f"scenario '{text}': unknown key '{key}' (allowed: {', '.join(KEYS)})")
        if key in vals:
            raise ScenarioError(f"scenario '{text}': duplicate key '{key}'")
        try:
            num = float(raw)
        except ValueError:
            raise ScenarioError(f"scenario '{text}': {key} must be a number, got '{raw}'") from None
        if num < 0:
            raise ScenarioError(f"scenario '{text}': {key} must be >= 0")
        vals[key] = int(num) if num == int(num) else num
    for req in ("users", "sessions"):
        if req not in vals:
            raise ScenarioError(f"scenario '{text}': {req}= is required")
    if vals.get("margin", 0) >= 100:
        raise ScenarioError(f"scenario '{text}': margin must be < 100")
    out = {k: vals.get(k) for k in KEYS}
    out["interviews"] = vals.get("interviews", 0)
    if out["interviews"] > vals["sessions"]:
        raise ScenarioError(
            f"scenario '{text}': interviews ({out['interviews']}) > sessions ({vals['sessions']}); "
            "interviews are counted inside sessions"
        )
    return out


def _design(d: dict) -> dict:
    a, p = d["assumptions"], d["prices"][DESIGN_PROVIDER]
    inp, out = a["input_tokens_per_run"]["value"], a["output_tokens_per_run"]["value"]
    return {
        "audio_min": a["audio_min_per_session"]["value"],
        "interview_min": a["interview_min"]["value"],
        "input_tokens": inp,
        "output_tokens": out,
        "llm_usd_per_run": (inp * p["input_usd_per_million"] + out * p["output_usd_per_million"]) / 1e6,
        "price_source": f"{DESIGN_PROVIDER}: {p['source']} ({p['as_of']})",
        "caps": {"session_cap_day": d["caps"]["session_cap_day"]["value"], "ai_cap_day": d["caps"]["ai_cap_day"]["value"]},
    }


def _units(l3: dict | None, design: dict) -> tuple[dict, dict, list[dict]]:
    """Per-unit $ used, label of each, and the design-vs-measured comparison rows."""
    l3 = l3 or {}
    fallback = {"usd_per_run": design["llm_usd_per_run"], "usd_per_audio_min": None, "usd_per_interview_min": None}
    used, labels, rows = {}, {}, []
    for name, fb in fallback.items():
        m = l3.get(name)
        used[name] = m if m is not None else (fb or 0.0)
        labels[name] = "measured" if m is not None else ("design estimate" if fb is not None else "unpriced")
        rows.append({"name": name, "design": fb, "measured": m, "used": labels[name]})
    return used, labels, rows


def _row(inp: dict, design: dict, unit: dict, labels: dict, fixed: float | None) -> dict:
    audio = inp["audio_min"] if inp["audio_min"] is not None else design["audio_min"]
    iv_min = inp["interview_min"] if inp["interview_min"] is not None else design["interview_min"]
    n_iv = inp["interviews"]
    n_up = inp["sessions"] - n_iv  # interviews are sessions too
    run = unit["usd_per_run"]
    up_usd = audio * unit["usd_per_audio_min"] + run
    iv_usd = iv_min * unit["usd_per_interview_min"] + run
    per_user = {
        "upload": {"count": n_up, "minutes": audio, "usd": n_up * up_usd},
        "interview": {"count": n_iv, "minutes": iv_min, "usd": n_iv * iv_usd},
    }
    users = inp["users"]
    variable = users * (per_user["upload"]["usd"] + per_user["interview"]["usd"])
    fixed_usd = fixed
    cost = variable + (fixed_usd or 0.0)
    margin = inp["margin"]
    caps = design["caps"]
    # daily caps: eval cap (upload sessions) and interview cap (its run is outside the eval cap)
    day = caps["session_cap_day"] * up_usd + caps["ai_cap_day"] * iv_usd
    w_var = users * day * MONTH_DAYS
    w_cost = w_var + (fixed_usd or 0.0)
    return {
        "inputs": {**inp, "audio_min": audio, "interview_min": iv_min},
        "per_user_month": per_user,
        "variable_usd": variable,
        "fixed_usd": fixed_usd,
        "cost_usd": cost,
        "price_usd": _price(cost, margin),
        "worst_case": {
            **caps,
            "per_user_day_usd": day,
            "per_user_month_usd": day * MONTH_DAYS,
            "variable_usd": w_var,
            "cost_usd": w_cost,
            "price_usd": _price(w_cost, margin),
        },
        "sources": dict(labels),
    }


def _price(cost: float, margin: float | None) -> float | None:
    return None if margin is None else cost / (1 - margin / 100)


def build(measured: dict, scenarios: list, design: dict | None = None) -> dict:
    """Design estimate, comparison against measured unit costs, and one row per scenario."""
    d = _design(design or load_design())
    unit, labels, comparison = _units(measured.get("3"), d)
    fixed = (measured.get("5") or {}).get("fixed_usd_per_month")
    rows = [_row(s if isinstance(s, dict) else parse_scenario(s), d, unit, labels, fixed) for s in scenarios]
    return {"design": d, "comparison": comparison, "scenarios": rows}
