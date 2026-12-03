"""Gold projection: allowed fields only.

Pure. Never carries `source` (URLs, hashes) or `parse` warnings. Missing or null counts/globals
mean "not labeled" and are omitted from the projection."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..gold import Gold


@dataclass(frozen=True)
class LineLabel:
    """Human codes and an optional annotation for one transcript turn."""
    turn_id: str
    codes: tuple[str, ...]
    note: str | None


@dataclass(frozen=True)
class GoldProjection:
    """Human scoring inputs after removing provenance and omitting missing count and rating labels."""
    coded_span: Mapping[str, int] | None
    counts: Mapping[str, int]  # labeled only
    globals: Mapping[str, int]  # labeled only
    quality_label: str | None
    utterance_codes: tuple[LineLabel, ...] | None  # None = no line labels

    def to_dict(self) -> dict[str, Any]:
        """Serialize plain containers while preserving the distinction between absent and empty line labels."""
        return {
            "coded_span": None if self.coded_span is None else dict(self.coded_span),
            "counts": dict(self.counts),
            "globals": dict(self.globals),
            "quality_label": self.quality_label,
            "utterance_codes": None if self.utterance_codes is None else [
                {"turn_id": u.turn_id, "codes": list(u.codes), "note": u.note}
                for u in self.utterance_codes],
        }


def project_gold(doc: Mapping[str, Any]) -> GoldProjection:
    """Project a stored gold.v1 JSON document. Raises ValidationError if it is not gold.v1."""
    gold = Gold.model_validate(doc)
    span = gold.coded_span.model_dump() if gold.coded_span is not None else None
    return GoldProjection(
        coded_span=span,
        counts={k: v for k, v in gold.counts.items() if v is not None},
        globals={k: v for k, v in (gold.globals or {}).items() if v is not None},
        quality_label=gold.quality_label,
        utterance_codes=None if gold.utterance_codes is None else tuple(
            LineLabel(u.turn_id, tuple(u.codes), u.note) for u in gold.utterance_codes))
