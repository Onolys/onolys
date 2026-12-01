"""Combo load check: segment + coder + add-on must be a row of the combos table."""

import shutil

import pytest
import yaml

from onolys_engine import Engine
from onolys_engine.combos import Combo
from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.errors import ConfigError
from onolys_engine.loader import calls_of, load_pipeline
from onolys_engine.runner import STEPS, Repeat, Step

pytestmark = pytest.mark.unit

BATCH = {"prompt": "p.md", "fewshot": "f", "batch": {"volleys": 5}, "max_drop_rate": 0.1, "context_turns": 2}


VOLLEYS = {"use": "segment.volleys", "with": {"min_other_words": 3, "min_other_chars": 6,
                                              "break_on": ["question"]}}


def step(name, **with_):
    return {"use": name, "with": with_} if with_ else {"use": name}


OMITTED = object()


def coder(addon=None, *, batch=None, max_drop_rate=0.1):
    with_ = dict(BATCH)
    if batch is not None:
        with_["batch"] = batch
    if max_drop_rate is OMITTED:
        del with_["max_drop_rate"]
    else:
        with_["max_drop_rate"] = max_drop_rate
    if addon is not None:
        with_["addon"] = addon
    return step("llm.code_batches", **with_)


def make(tmp_path, steps, rows=(), addons=None):
    combos = tmp_path / "combos"
    combos.mkdir()
    (combos / "combos.yaml").write_text(yaml.safe_dump(list(rows)))
    for name, text in (addons or {}).items():
        (combos / name).write_text(text, encoding="utf-8")
    pipe = tmp_path / "pipe"
    pipe.mkdir()
    (pipe / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}))
    return pipe, combos


def row(segment, coder_name, addon, model_kind="chat"):
    return {"segment": segment, "coder": coder_name, "addon": addon, "model_kind": model_kind}


def test_allowed_triple_loads_and_exposes_addon_text(tmp_path):
    pipe, combos = make(
        tmp_path,
        [VOLLEYS, step("segment.parts"), coder("a.md", max_drop_rate=OMITTED)],
        [row("parts", "llm.code_batches", "a.md")],
        {"a.md": "extra words\n"},
    )
    pl = load_pipeline(pipe, combos)
    assert (pl.combo.combo.segment, pl.combo.combo.coder, pl.combo.combo.addon) == (
        "parts", "llm.code_batches", "a.md")
    assert pl.combo.addon_text == "extra words\n"


def test_no_addon_means_none_with_no_text(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder()], [row("volley", "llm.code_batches", "none")]
    )
    pl = load_pipeline(pipe, combos)
    assert pl.combo.combo.addon == "none"
    assert pl.combo.addon_text == ""


def test_addon_not_allowed_for_pair(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder("a.md")],
        [row("volley", "llm.code_batches", "none")], {"a.md": "x"},
    )
    with pytest.raises(ConfigError, match=r"volley.*llm\.code_batches.*a\.md.*allowed.*none"):
        load_pipeline(pipe, combos)


def test_missing_addon_file(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder("gone.md")],
        [row("volley", "llm.code_batches", "gone.md")],
    )
    with pytest.raises(ConfigError, match=r"gone\.md"):
        load_pipeline(pipe, combos)


def test_unlisted_pair(tmp_path):
    pipe, combos = make(tmp_path, [step("segment.parts"), coder()], [])
    with pytest.raises(ConfigError, match=r"parts.*llm\.code_batches"):
        load_pipeline(pipe, combos)


def test_coder_without_segment(tmp_path):
    pipe, combos = make(tmp_path, [coder()], [row("volley", "llm.code_batches", "none")])
    with pytest.raises(ConfigError, match=r"llm\.code_batches.*segment"):
        load_pipeline(pipe, combos)


def test_parts_before_volleys(tmp_path):
    pipe, combos = make(
        tmp_path, [step("segment.parts"), VOLLEYS, coder()],
        [row("parts", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"segment\.volleys.*before.*segment\.parts"):
        load_pipeline(pipe, combos)


def test_two_coders(tmp_path):
    pipe, combos = make(
        tmp_path, [VOLLEYS, coder(), coder()],
        [row("volley", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"more than one coder.*llm\.code_batches"):
        load_pipeline(pipe, combos)


def test_no_coder_is_not_checked(tmp_path):
    pipe, combos = make(tmp_path, [VOLLEYS], [])
    assert load_pipeline(pipe, combos).combo is None
    assert Engine.load(pipe).combo is None


@pytest.fixture
def classifier_steps(monkeypatch):
    for name in ("code.test_classifier", "jev.test_globals", "llm.test_globals"):
        monkeypatch.setitem(STEPS, name, Step(
            name, lambda state: state, frozenset(), frozenset(), coder=name.startswith("code."),
        ))


@pytest.mark.parametrize(
    ("model_kind", "coding_step", "globals_step"),
    [
        ("chat", "llm.code_batches", "jev.test_globals"),
        ("classifier", "code.test_classifier", "llm.test_globals"),
    ],
)
def test_pipeline_rejects_a_step_for_the_wrong_model_kind(
    tmp_path, classifier_steps, model_kind, coding_step, globals_step,
):
    coding = coder() if coding_step == "llm.code_batches" else step(coding_step)
    pipe, combos = make(
        tmp_path,
        [VOLLEYS, coding, {"repeat": 1, "steps": [{"parallel": [step(globals_step)]}]}],
        [row("volley", coding_step, "none", model_kind)],
    )
    with pytest.raises(ConfigError) as exc:
        load_pipeline(pipe, combos)
    assert model_kind in str(exc.value) and globals_step in str(exc.value)


def test_classifier_pipeline_allows_jev_steps(tmp_path, classifier_steps):
    pipe, combos = make(
        tmp_path,
        [VOLLEYS, step("code.test_classifier"), step("jev.test_globals")],
        [row("volley", "code.test_classifier", "none", "classifier")],
    )
    assert load_pipeline(pipe, combos).combo.combo.model_kind == "classifier"


def test_real_pipelines_still_load():
    for name in ("miti", "miti-parts", "oneshot-single", "oneshot-split"):
        combo = Engine.load(name).combo
        assert combo is not None and combo.model_kind == "chat", name


def test_miti_parts_loads_with_its_own_prompt_and_shared_report():
    engine = Engine.load("miti-parts")
    assert "miti-parts" in Engine.evaluations()
    resolved = engine.pipeline.combo
    assert resolved.combo == Combo("parts", "llm.code_batches", "none", "chat")
    assert resolved.addon_text == ""
    prompt = (engine.folder / "prompts/code.md").read_text(encoding="utf-8")
    assert "supersede" not in prompt and "quote" not in prompt.lower()

    miti = Engine.load("miti")
    assert engine.output_schema() == miti.output_schema()
    for call in calls_of(engine.pipeline.entries):
        for key in ("prompt", "report", "layout"):
            if key in call.with_:
                assert (engine.folder / call.with_[key]).is_file()


def test_miti_parts_rejects_an_addon_naming_the_pair(tmp_path):
    pipeline = load_pipeline(EVALUATIONS_DIR / "miti-parts")
    coding = next(call for call in calls_of(pipeline.entries) if call.step.name == "llm.code_batches")
    coding.with_["addon"] = "wrong.md"
    folder = tmp_path / "evaluation"
    folder.mkdir()
    shutil.copytree(EVALUATIONS_DIR / "shared", tmp_path / "shared")
    (folder / "pipeline.yaml").write_text(yaml.safe_dump(pipeline.raw), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"parts.*llm\.code_batches.*allowed.*none"):
        load_pipeline(folder)


@pytest.mark.parametrize(
    ("segment", "batch", "drop_rate", "error"),
    [
        ("volley", {"volleys": 2}, 0.0, None),
        ("volley", {"volleys": "all"}, OMITTED, "required.*max_drop_rate|max_drop_rate.*required"),
        ("volley", {"parts": 1}, 0.1, "batch.*requires part mode"),
        ("parts", {"parts": 1}, OMITTED, None),
        ("parts", {"volleys": 2}, OMITTED, None),
        ("parts", {"volleys": "all"}, OMITTED, None),
        ("parts", {"parts": 1}, 0.0, "max_drop_rate.*not allowed"),
        ("parts", {"parts": 1}, None, "max_drop_rate.*not allowed"),
    ],
)
def test_batch_config_is_checked_against_the_resolved_combo(
    tmp_path, segment, batch, drop_rate, error,
):
    steps = [VOLLEYS]
    if segment == "parts":
        steps.append(step("segment.parts"))
    steps.append(coder(batch=batch, max_drop_rate=drop_rate))
    pipe, combos = make(tmp_path, steps, [row(segment, "llm.code_batches", "none")])
    if error:
        with pytest.raises(ConfigError, match=error):
            load_pipeline(pipe, combos)
    else:
        assert load_pipeline(pipe, combos).combo.combo.segment == segment


@pytest.mark.parametrize("placement", ["after_coder", "parallel_sibling", "inside_repeat"])
def test_part_coder_requires_parts_available_in_its_scope(tmp_path, placement):
    parts = step("segment.parts")
    coding = coder(max_drop_rate=OMITTED)
    if placement == "after_coder":
        tail = [coding, parts]
    elif placement == "parallel_sibling":
        tail = [{"parallel": [parts, coding]}]
    else:
        tail = [{"repeat": "n_runs", "steps": [parts]}, coding]
    pipe, combos = make(
        tmp_path, [VOLLEYS, *tail], [row("parts", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"segment\.parts.*before.*llm\.code_batches"):
        load_pipeline(pipe, combos)


def test_part_mode_rejects_fail_without_retry_at_load(tmp_path):
    coding = coder(max_drop_rate=OMITTED)
    coding["with"]["on_bad_output"] = "fail"
    pipe, combos = make(
        tmp_path, [VOLLEYS, step("segment.parts"), coding],
        [row("parts", "llm.code_batches", "none")],
    )
    with pytest.raises(ConfigError, match=r"on_bad_output.*halve.*part mode"):
        load_pipeline(pipe, combos)


JEV_CODER = step("code.jev", context_before=4, context_after=2)
JEV_GLOBALS = step("jev.rate_globals")
PARTS = step("segment.parts")


@pytest.mark.parametrize(
    ("tail", "error"),
    [
        ([JEV_CODER, PARTS], r"segment\.parts.*before.*code\.jev"),
        ([{"parallel": [PARTS, JEV_CODER]}], r"segment\.parts.*before.*code\.jev"),
        ([{"repeat": "n_runs", "steps": [PARTS]}, JEV_CODER],
         r"segment\.parts.*before.*code\.jev"),
        ([PARTS, JEV_GLOBALS, JEV_CODER], r"code\.jev.*before.*jev\.rate_globals"),
        ([PARTS, {"parallel": [JEV_CODER, JEV_GLOBALS]}],
         r"code\.jev.*before.*jev\.rate_globals"),
        ([PARTS, {"repeat": "n_runs", "steps": [JEV_CODER]}, JEV_GLOBALS],
         r"code\.jev.*before.*jev\.rate_globals"),
        ([PARTS, JEV_CODER, {"repeat": "n_runs", "steps": [JEV_GLOBALS]}],
         r"code\.jev.*before.*jev\.rate_globals"),
    ],
)
def test_jev_requires_inputs_available_in_its_scope(tmp_path, tail, error):
    pipe, combos = make(
        tmp_path, [VOLLEYS, *tail], [row("parts", "code.jev", "none", "classifier")],
    )
    with pytest.raises(ConfigError, match=error):
        load_pipeline(pipe, combos)


def test_jev_consumes_outputs_of_completed_parallel_blocks_and_requires_all_runs(tmp_path):
    pipe, combos = make(
        tmp_path,
        [VOLLEYS, {"parallel": [PARTS]}, {
            "repeat": "n_runs", "steps": [{"parallel": [JEV_CODER]}, JEV_GLOBALS],
        }],
        [row("parts", "code.jev", "none", "classifier")],
    )
    for pipeline in (load_pipeline(pipe, combos), Engine.load("miti-jev").pipeline):
        (repeat,) = (entry for entry in pipeline.entries if isinstance(entry, Repeat))
        assert repeat.require_all_runs


def test_oneshot_split_loads_with_fail_without_retry():
    pipeline = load_pipeline(EVALUATIONS_DIR / "oneshot-split")
    (coding,) = [c for c in calls_of(pipeline.entries) if c.step.name == "llm.code_batches"]
    assert coding.with_["on_bad_output"] == "fail"


def _toy_steps(monkeypatch, **needs):
    for name, (writes, need) in needs.items():
        monkeypatch.setitem(
            STEPS, name, Step(name, lambda state: state, frozenset(), frozenset(writes),
                              needs=frozenset(need)),
        )


def test_a_step_needs_come_from_its_metadata(tmp_path, monkeypatch):
    _toy_steps(monkeypatch, **{"toy.make": ({"counts"}, set()), "toy.use": (set(), {"counts"})})
    pipe, combos = make(tmp_path, [step("toy.use")])
    with pytest.raises(ConfigError, match=r"toy\.make.* must run before toy\.use"):
        load_pipeline(pipe, combos)
    ok = tmp_path / "ok"
    ok.mkdir()
    pipe, combos = make(ok, [step("toy.make"), step("toy.use")])
    assert load_pipeline(pipe, combos).combo is None


def test_real_steps_declare_what_the_loader_checks():
    assert STEPS["segment.parts"].needs == {"volleys"} and STEPS["segment.parts"].segment == "parts"
    assert STEPS["segment.volleys"].segment == "volley"
    assert {n for n, s in STEPS.items() if s.coder} == {
        "llm.code_batches", "llm.oneshot", "code.jev",
    }
    assert STEPS["llm.code_batches"].check_with is not None
