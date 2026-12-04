"""Map billing rows (service + SKU description) to cost categories.

Pure stdlib. Rules come from categories.toml: ordered, first match wins,
unmatched rows land in `other`.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / "categories.toml"
VARIABLE = ("llm", "stt", "voice")
FIXED = ("compute", "storage", "database", "logging", "other")
CATEGORIES = VARIABLE + FIXED
UNMAPPED = "other"
NON_USAGE = ("tax", "adjustment", "rounding_error")


@dataclass(frozen=True)
class Rule:
    category: str
    service: re.Pattern[str] | None
    sku: re.Pattern[str] | None

    def matches(self, service: str, sku: str) -> bool:
        return (self.service is None or bool(self.service.search(service))) and (
            self.sku is None or bool(self.sku.search(sku))
        )


def _compile(pattern: str | None) -> re.Pattern[str] | None:
    return re.compile(pattern, re.IGNORECASE) if pattern else None


def load_rules(path: Path = DEFAULT_PATH) -> list[Rule]:
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    rules = []
    for raw in data.get("rule", []):
        category = raw["category"]
        if category not in CATEGORIES:
            raise ValueError(f"unknown category {category!r} in {path}")
        rules.append(Rule(category, _compile(raw.get("service")), _compile(raw.get("sku"))))
    return rules


def categorize(service: str | None, sku: str | None, rules: list[Rule]) -> str:
    service, sku = service or "", sku or ""
    for rule in rules:
        if rule.matches(service, sku):
            return rule.category
    return UNMAPPED


def categorize_rows(rows: Iterable[Mapping], rules: list[Rule]) -> Iterator[tuple[Mapping, str | None]]:
    """(row, category) per billing row; category is None for tax/adjustment/rounding rows."""
    for row in rows:
        if row.get("cost_type", "usage") in NON_USAGE:
            yield row, None
        else:
            yield row, categorize(row.get("service"), row.get("sku"), rules)


def split_variable_fixed(totals: Mapping[str, float]) -> tuple[float, float]:
    """(variable, fixed): variable = llm+stt+voice, fixed = everything else billed."""
    variable = sum(v for k, v in totals.items() if k in VARIABLE)
    fixed = sum(v for k, v in totals.items() if k not in VARIABLE)
    return variable, fixed
