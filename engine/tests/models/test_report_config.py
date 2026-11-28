"""`report.yaml` parsing: layout, static strings, tone list."""

import pytest
import yaml

from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.models.report_config import (
    ReportConfigError,
    load_report_config,
    parse_report_config,
)

pytestmark = pytest.mark.unit

REPORT_YAML = EVALUATIONS_DIR / "miti" / "report.yaml"


def _good(**over):
    base = {
        "headline": "h", "max_instances_shown": 3,
        "method": {"statement": "s", "limits": ["l"], "citation": "c"},
        "sections": [{"id": "a", "label": "A", "items": ["x"]}],
        "tone": {"banned": {"phrases": ["nope"]}},
    }
    return {**base, **over}


def test_miti_layout_loads_from_the_evaluation():
    cfg = load_report_config(REPORT_YAML)
    raw = yaml.safe_load(REPORT_YAML.read_text(encoding="utf-8"))
    assert cfg.headline == "Onolys's reading of the session"
    assert [s.id for s in cfg.sections] == [s["id"] for s in raw["sections"]]
    assert cfg.max_instances_shown >= 1 and cfg.method.limits and cfg.method.citation
    assert all(isinstance(s.enabled, bool) for s in cfg.sections)
    assert cfg.layout()[0] == {
        "section": "globals", "title": "Global ratings",
        "items": ["cct", "sst", "partnership", "empathy"],
    }
    assert cfg.tone.phrases and cfg.tone.patterns


def test_disabled_section_is_dropped_from_the_layout():
    cfg = parse_report_config(_good(sections=[
        {"id": "a", "label": "A", "items": ["x"]},
        {"id": "b", "label": "B", "enabled": False}]))
    assert [e["section"] for e in cfg.layout()] == ["a"]


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: d.pop("headline"), "headline"),
    (lambda d: d.update(max_instances_shown=0), "max_instances_shown"),
    (lambda d: d.update(max_instances_shown="3"), "max_instances_shown"),
    (lambda d: d.update(method={"statement": "s"}), "method"),
    (lambda d: d.update(method={"statement": "s", "limits": "no", "citation": "c"}), "limits"),
    (lambda d: d.update(sections=[]), "sections"),
    (lambda d: d.update(sections=[{"id": "a"}]), "label"),
    (lambda d: d.update(sections=[{"id": "a", "label": "A"}, {"id": "a", "label": "B"}]), "duplicate"),
    (lambda d: d.update(sections="x"), "sections"),
    (lambda d: d.pop("tone"), "tone.banned"),
    (lambda d: d.update(tone={"banned": {"patterns": ["("]}}), "bad regex"),
])
def test_malformed_config_gives_a_clear_error(mutate, needle):
    d = _good()
    mutate(d)
    with pytest.raises(ReportConfigError, match=needle):
        parse_report_config(d)


def test_non_mapping_bad_yaml_and_missing_file(tmp_path):
    with pytest.raises(ReportConfigError, match="mapping"):
        parse_report_config(["a"])
    p = tmp_path / "report.yaml"
    p.write_text("sections: [unclosed", encoding="utf-8")
    with pytest.raises(ReportConfigError, match="report.yaml"):
        load_report_config(p)
    with pytest.raises(ReportConfigError, match="not found"):
        load_report_config(tmp_path / "nope.yaml")
    p.write_text(yaml.safe_dump(_good()), encoding="utf-8")
    assert load_report_config(p).headline == "h"
