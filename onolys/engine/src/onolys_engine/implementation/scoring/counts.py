"""Rules and counts: "code decides" after the model proposes.

Protocol-agnostic: everything comes from the protocol's `rules[]` and `items[]`.
Violations never delete an instance: it stays with `counted=False` and an `uncounted_reason`.
Instances must be given in text order ("first in text order wins").

Reason strings (engine-derived, so protocols need not name them):
- `one_code_per_utterance`  -> `second_code_on_utterance`
- `max_per_unit` (volley)   -> `duplicate_in_volley`
- `exclusive_group`         -> `superseded_by_<winning code>`
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from onolys_engine.implementation.scoring.result import Instance
from onolys_engine.implementation.utils.constants import (
    EVALUATIONS_DIR,
    MITI_EVALUATION,
    VOLLEY_UNIT,
)

type RuleFn = Callable[[list[Instance], Mapping[str, Any]], None]

RULES: dict[str, RuleFn] = {}  # rule kind -> function, filled by `@rule_kind`


def rule_kind(kind: str) -> Callable[[RuleFn], RuleFn]:
    """Register `fn(instances, rule)` as the handler of protocol rule kind `kind`."""

    def register(fn: RuleFn) -> RuleFn:
        RULES[kind] = fn
        return fn

    return register


def _down(inst: Instance, reason: str) -> None:
    """Keep an instance as evidence and record why it no longer contributes to the tally."""
    inst.counted = False
    inst.uncounted_reason = reason


def _live(instances: Iterable[Instance]) -> list[Instance]:
    """Select coded instances still eligible to contribute to the tally."""
    return [i for i in instances if i.counted and i.code is not None]


@rule_kind("one_code_per_utterance")
def _one_code_per_utterance(instances: list[Instance], rule: Mapping[str, Any]) -> None:
    """Keep the first counted code for each exact span and mark later ones uncounted."""
    seen: set[tuple[str, int, int]] = set()
    for i in _live(instances):
        key = (i.turn_id, i.start, i.end)
        if key in seen:
            _down(i, "second_code_on_utterance")
        else:
            seen.add(key)


@rule_kind("max_per_unit")
def _max_per_unit(instances: list[Instance], rule: Mapping[str, Any]) -> None:
    """`code: any` caps each distinct code separately (a volley earns each code once)."""
    n, code = int(rule["n"]), rule["code"]
    taken: dict[tuple[str, str], int] = {}
    for i in _live(instances):
        if code != "any" and i.code != code:
            continue
        key = (i.volley_id, i.code)  # type: ignore[assignment]
        if taken.get(key, 0) >= n:
            _down(i, "duplicate_in_volley")
        else:
            taken[key] = taken.get(key, 0) + 1


@rule_kind("exclusive_group")
def _exclusive_group(instances: list[Instance], rule: Mapping[str, Any]) -> None:
    """Use the first present priority code per volley, falling back to the first code in text."""
    group = list(rule["codes"])
    precedence = list(rule.get("precedence") or [])
    by_volley: dict[str, list[Instance]] = {}
    for i in _live(instances):
        if i.code in group:
            by_volley.setdefault(i.volley_id, []).append(i)
    for members in by_volley.values():
        present = {m.code for m in members}
        if len(present) < 2:
            continue
        winner = next((c for c in precedence if c in present), members[0].code)
        for m in members:
            if m.code != winner:
                _down(m, f"superseded_by_{winner}")


def apply_rules(
    instances: Sequence[Instance], rules: Sequence[Mapping[str, Any]]
) -> list[Instance]:
    """Apply `rules` in order. Returns new instances (input untouched) in the same order."""
    out = [i.model_copy(deep=True) for i in instances]
    for spec in rules:
        kind = spec["kind"]
        if kind not in RULES:
            raise ValueError(f"unknown rule kind: {kind}")
        RULES[kind](out, spec)
    # Re-validate: `counted`/`uncounted_reason` were mutated in place.
    return [Instance.model_validate(i.model_dump()) for i in out]


def _is_volley_rule(rule: Mapping[str, Any]) -> bool:
    """Distinguish rules that merge codes across a volley from those that apply to one utterance."""
    return rule.get("unit") == VOLLEY_UNIT


def merge_codes(
    instances: Sequence[Instance], rules: Sequence[Mapping[str, Any]] | None = None
) -> list[Instance]:
    """The MITI merge: only the protocol's volley-unit rules (once per code per volley, CR
    beats SR, one persuasion slot). Utterance rules such as `one_code_per_utterance` are not
    applied, so callers with several codes on one turn and no real offsets (gold turns) can use it.

    `rules` defaults to the `rules[]` of the protocol the miti pipeline names."""
    if rules is None:
        from onolys_engine.implementation.core.loader import (
            load_pipeline,  # lazy: the loader imports the steps
        )
        from onolys_engine.implementation.core.protocol import (
            load_protocol,  # lazy: protocol imports scoring
        )

        name = load_pipeline(EVALUATIONS_DIR / MITI_EVALUATION).protocol
        rules = load_protocol(name).data["rules"]
    return apply_rules(instances, [r for r in rules if _is_volley_rule(r)])


def apply_protocol_rules(
    instances: Sequence[Instance], rules: Sequence[Mapping[str, Any]]
) -> list[Instance]:
    """All of a protocol's rules, in order: its utterance rules, then the volley merge."""
    return merge_codes(apply_rules(instances, [r for r in rules if not _is_volley_rule(r)]), rules)


def count_instances(instances: Iterable[Instance], count_ids: Iterable[str]) -> dict[str, int]:
    """Counted instances per count item id (zeros included, in `count_ids` order)."""
    counts = {cid: 0 for cid in count_ids}
    for i in instances:
        if i.counted and i.code in counts:
            counts[i.code] += 1
    return counts
