"""Tone rules enforced in code. The banned list and every static report string live in the
evaluation's `report.yaml` (`tone.banned`); this module only applies them. A violation names the
rule, never the offending text."""

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToneViolation:
    """The blocked phrase or pattern that matched a coaching suggestion."""
    kind: str  # "phrase" | "pattern"
    rule: str


@dataclass(frozen=True)
class ToneRules:
    """The configured phrase and pattern checks for coaching language."""
    phrases: tuple[str, ...]
    patterns: tuple[str, ...]

    @classmethod
    def from_spec(cls, spec: Any) -> "ToneRules":
        """`spec` is `{phrases: [str], patterns: [regex]}` (both optional)."""
        if not isinstance(spec, dict):
            raise ValueError("tone.banned must be a mapping")
        out: dict[str, tuple[str, ...]] = {}
        for key in ("phrases", "patterns"):
            val = spec.get(key, [])
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                raise ValueError(f"tone.banned.{key} must be a list of strings")
            out[key] = tuple(x.strip() for x in val)
        for p in out["patterns"]:
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(
                    f"tone.banned.patterns: bad regex {p!r}: {exc}") from exc
        return cls(out["phrases"], out["patterns"])

    def lint(self, text: str) -> list[ToneViolation]:
        """Violations in `text` (empty = clean). Case-insensitive; phrases match whole words."""
        hits = [ToneViolation("phrase", ph) for ph in self.phrases
                if re.search(rf"(?<!\w){re.escape(ph)}(?!\w)", text, re.I)]
        hits += [ToneViolation("pattern", p) for p in self.patterns if re.search(p, text, re.I)]
        return hits
