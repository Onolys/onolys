"""Report families: one checked YAML per evaluation family, with nested tabs."""
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from onolys_engine import Engine
from onolys_eval.metrics import (  # noqa: F401  (register)
    detection,
    lines,
    operations,
    reliability,
    report_metrics,
)
from onolys_eval.metrics.registry import METRICS, MetricResult, run_metric
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from onolys_eval_backend.compare import confusion  # noqa: F401  (register)
from onolys_eval_backend.constants import DETECT_ENGINE

REPORTS_DIR = Path(__file__).parent / "reports"


class _Model(BaseModel):
    """Shared YAML validation policy that rejects unexpected keys."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class MetricRef(_Model):
    """A registered metric and its options for one report section."""

    use: str
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")

    @field_validator("use")
    @classmethod
    def registered(cls, value: str) -> str:
        """Reject unknown metric keys while loading the report specification."""
        if value not in METRICS:
            raise ValueError(f"unknown metric {value!r}")
        return value


class Chart(_Model):
    """The visualization and options used to render a section's results."""

    use: str
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")


class Section(_Model):
    """A report panel that groups metric results under one visualization."""

    id: str
    title: str
    caption: str = ""
    metrics: list[MetricRef]
    chart: Chart
    collapsed: bool = False

    @field_validator("metrics", mode="before")
    @classmethod
    def bare_ids(cls, value: list) -> list:
        """Expand shorthand metric keys into references with default options."""
        return [{"use": m} if isinstance(m, str) else m for m in value]


class ReportTab(_Model):
    """One navigable report page with ordered sections."""

    id: str
    title: str
    sections: list[Section]


def report_kinds() -> dict[str, list[str]]:
    """One report file per run kind: file stem -> the engine values its runs carry."""
    return {"miti": Engine.evaluations(), "detection": [DETECT_ENGINE]}


class ReportFile(_Model):
    """The YAML layout of one run kind: the MITI evaluations or clinician detection."""

    id: str
    title: str
    tabs: list[ReportTab] = Field(min_length=1)

    @computed_field
    @property
    def evaluations(self) -> list[str]:
        """The engine values (installed MITI evaluations, or the detection engine) it covers."""
        return report_kinds()[self.id]

    @model_validator(mode="after")
    def unique_ids(self) -> "ReportFile":
        """Require distinct tab IDs and distinct section IDs throughout the report."""
        tabs = [tab.id for tab in self.tabs]
        if len(tabs) != len(set(tabs)):
            raise ValueError("duplicate tab ids")
        sections = [section.id for tab in self.tabs for section in tab.sections]
        if len(sections) != len(set(sections)):
            raise ValueError("duplicate section ids")
        return self


def load_reports(directory: Path = REPORTS_DIR) -> dict[str, ReportFile]:
    """Load `miti.yaml` and `detection.yaml`, indexed by the engine values each covers."""
    kinds = report_kinds()
    expected = {directory / f"{stem}.yaml" for stem in kinds}
    unexpected = sorted(file.name for file in directory.glob("*.yaml") if file not in expected)
    if unexpected:
        names = ", ".join(path.name for path in sorted(expected))
        raise ValueError(f"Unexpected report files: {', '.join(unexpected)}. Use {names}.")
    indexed: dict[str, ReportFile] = {}
    for stem in kinds:
        path = directory / f"{stem}.yaml"
        if not path.is_file():
            raise ValueError(f"Missing report file: {path.name}.")
        try:
            report = ReportFile.model_validate({**yaml.safe_load(path.read_text()), "id": stem})
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        indexed.update(dict.fromkeys(report.evaluations, report))
    return indexed


def evaluate(report: ReportTab, data, combos: list[str]) -> dict[str, Any]:
    """Run every section's metrics and return `{title, sections: [...]}` for the web."""
    sections = []
    for section in report.sections:
        results: list[MetricResult] = [
            run_metric(ref.use, data, combos, **ref.with_) for ref in section.metrics]
        notes = list(dict.fromkeys(n for r in results for n in r.notes))
        sections.append({
            "id": section.id, "title": section.title, "caption": section.caption,
            "chart": {"use": section.chart.use, "with": section.chart.with_},
            "collapsed": section.collapsed,
            "rows": [asdict(row) for r in results for row in r.rows],
            "cohort": next((r.cohort for r in results if r.cohort), None), "notes": notes})
    return {"title": report.title, "sections": sections}
