"""Named helpers for the eval harness; the product API does not import them.

`onolys_engine` (the package root) is the caller-facing surface: `Engine`, types and errors.
Eval rebuilds pipeline pieces (volleys, merged codes, formulas, routes, model catalog), so
those few helpers live here, listed once in `__all__`.
"""

from .implementation.core.state import RoleTurn
from .implementation.llm.models import find_model, load_models, models_path
from .implementation.llm.routes import load_registry, resolve_preset, route_for_combo
from .implementation.scoring.counts import merge_codes
from .implementation.scoring.formulas import evaluate, label_for
from .implementation.scoring.span import select_turns
from .implementation.steps.segment.segment import SegmentParams, build_volleys, segment_params

__all__ = [
    "RoleTurn",
    "SegmentParams",
    "build_volleys",
    "evaluate",
    "find_model",
    "label_for",
    "load_models",
    "load_registry",
    "merge_codes",
    "models_path",
    "resolve_preset",
    "route_for_combo",
    "segment_params",
    "select_turns",
]
