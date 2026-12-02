"""Report details: summary values, representative instances and explanations."""

import pytest
from helpers.report_fixtures import load

from onolys_engine.implementation.report import details
from onolys_engine.implementation.report.base import Line
from onolys_engine.implementation.report.config import load_report_config
from onolys_engine.implementation.scoring.result import MitiResult, SummaryStat
from onolys_engine.implementation.scoring.tone import ToneRules
from onolys_engine.implementation.utils.constants import SHARED_DIR

pytestmark = pytest.mark.unit

RULES = load_report_config(SHARED_DIR / "report.yaml").tone


def test_templates_pass_the_tone_lint():
    assert all(RULES.lint(t) == [] for t in details.template_strings())


def test_summaries_carry_values_and_reference_levels():
    spec = [{"id": "s", "label": "S", "reference": {"fair": 1, "good": 2}}, {"id": "t", "label": "T"}]
    onolys = {
        "s": SummaryStat(mean=1.5, min=1, max=2, values=[1, 2], label="fair"),
        "t": SummaryStat(mean=None, min=None, max=None, values=[None]),
    }
    s, t = details.onolys_summaries(spec, onolys)
    assert s.onolys.value == 1.5 and s.onolys.label == "fair"
    assert (s.reference.fair, s.reference.good) == (1, 2) and t.reference is None


def test_representative_instances_are_the_counted_ones_of_that_code():
    result = MitiResult.model_validate(load("miti_result.json"))
    run = next(r for r in result.results if r.run_index == result.aggregate.representative_run)
    for code in run.counts:
        got = details.representative_instances(result, code)
        assert len(got) == sum(1 for i in run.instances if i.counted and i.code == code)


def test_explain_counts_scores_and_withholds_reasons_that_fail_the_tone_lint():
    line = Line(turn_id="t1", start=0, end=3, quote="abc")
    e, w = details.explain(item_id="g", kind="global", onolys_value=3.0,
                           reason="Clear partnership.", onolys_lines=[line], rules=RULES)
    assert e.body == ["Onolys scored 3.", "Clear partnership."] and w == []
    assert e.onolys_lines == [line]
    e, w = details.explain(item_id="g", kind="global", onolys_value=3.0,
                           reason="That was a mistake.", onolys_lines=[], rules=RULES)
    assert e.body == ["Onolys scored 3."] and [(x.code, x.item_id) for x in w] == [
        ("reason_withheld_tone", "g")]
    e, _ = details.explain(item_id="b", kind="count", onolys_value=2.5, reason=None,
                           onolys_lines=[], rules=ToneRules((), ()))
    assert e.body == ["Onolys counted 2.5."]
    e, _ = details.explain(item_id="b", kind="count", onolys_value=None, reason=None, onolys_lines=[], rules=RULES)
    assert e.body == []
