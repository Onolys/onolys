"""Loading a pipeline checks its segment and coder against the allowed pipelines table."""

import pytest
import yaml

from onolys_engine import Engine
from onolys_engine.implementation.core.allowed_pipelines import AllowedPipeline
from onolys_engine.implementation.core.loader import calls_of, load_pipeline
from onolys_engine.implementation.core.runner import STEPS, Repeat, Step
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR
from onolys_engine.implementation.utils.errors import ConfigError

pytestmark = pytest.mark.unit

BATCH = {"prompt": "p.md", "fewshot": "f", "batch": {"volleys": 5}, "max_drop_rate": 0.1, "context_turns": 2}


VOLLEYS = {"use": "segment.volleys", "with": {"min_other_words": 3, "min_other_chars": 6,
                                              "break_on": ["question"]}}


def step(name, **with_):
    return {"use": name, "with": with_} if with_ else {"use": name}


OMITTED = object()


def coder(*, batch=None, max_drop_rate=0.1):
    with_ = dict(BATCH)
    if batch is not None:
        with_["batch"] = batch
    if max_drop_rate is OMITTED:
        del with_["max_drop_rate"]
    else:
        with_["max_drop_rate"] = max_drop_rate
    return step("llm.code_batches", **with_)


def make(tmp_path, steps, rows=()):
    contracts_dir = tmp_path / "contracts"
    contracts_dir.mkdir()
    (contracts_dir / "allowed_pipelines.yaml").write_text(yaml.safe_dump(list(rows)))
    pipe = tmp_path / "pipe"
    pipe.mkdir()
    (pipe / "pipeline.yaml").write_text(yaml.safe_dump({"steps": steps}))
    return pipe, contracts_dir


def row(segment, coder_name, model_kind="chat"):
    return {"segment": segment, "coder": coder_name, "model_kind": model_kind}


def test_allowed_pair_loads_and_exposes_the_match(tmp_path):
    pipe, contracts_dir = make(
        tmp_path,
        [VOLLEYS, step("segment.parts"), coder(max_drop_rate=OMITTED)],
        [row("volley", "llm.code_batches"), row("parts", "llm.code_batches")],
    )
    resolved = load_pipeline(pipe, contracts_dir).allowed_pipeline
    assert resolved is not None
    assert resolved.match == AllowedPipeline("parts", "llm.code_batches", "chat")


def test_unlisted_pair(tmp_path):
    pipe, contracts_dir = make(
        tmp_path,
        [VOLLEYS, step("segment.parts"), coder(max_drop_rate=OMITTED)],
        [row("volley", "llm.code_batches"), row("parts", "code.jev", "classifier")],
    )
    with pytest.raises(ConfigError, match=r"parts.*llm\.code_batches"):
        load_pipeline(pipe, contracts_dir)


def test_coder_without_segment(tmp_path):
    pipe, contracts_dir = make(tmp_path, [coder()], [row("volley", "llm.code_batches")])
    with pytest.raises(ConfigError, match=r"llm\.code_batches.*segment"):
        load_pipeline(pipe, contracts_dir)


def test_parts_before_volleys(tmp_path):
    pipe, contracts_dir = make(
        tmp_path, [step("segment.parts"), VOLLEYS, coder()],
        [row("parts", "llm.code_batches")],
    )
    with pytest.raises(ConfigError, match=r"segment\.volleys.*before.*segment\.parts"):
        load_pipeline(pipe, contracts_dir)


def test_two_coders(tmp_path):
    pipe, contracts_dir = make(
        tmp_path, [VOLLEYS, coder(), coder()],
        [row("volley", "llm.code_batches")],
    )
    with pytest.raises(ConfigError, match=r"more than one coder.*llm\.code_batches"):
        load_pipeline(pipe, contracts_dir)


def test_no_coder_is_not_checked(tmp_path):
    pipe, contracts_dir = make(tmp_path, [VOLLEYS], [])
    assert load_pipeline(pipe, contracts_dir).allowed_pipeline is None
    assert Engine.load(pipe).allowed_pipeline is None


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
    pipe, contracts_dir = make(
        tmp_path,
        [VOLLEYS, coding, {"repeat": 1, "steps": [{"parallel": [step(globals_step)]}]}],
        [row("volley", coding_step, model_kind)],
    )
    with pytest.raises(ConfigError) as exc:
        load_pipeline(pipe, contracts_dir)
    assert model_kind in str(exc.value) and globals_step in str(exc.value)


def test_classifier_pipeline_allows_jev_steps(tmp_path, classifier_steps):
    pipe, contracts_dir = make(
        tmp_path,
        [VOLLEYS, step("code.test_classifier"), step("jev.test_globals")],
        [row("volley", "code.test_classifier", "classifier")],
    )
    resolved = load_pipeline(pipe, contracts_dir).allowed_pipeline
    assert resolved is not None and resolved.match.model_kind == "classifier"


def test_real_pipelines_still_load():
    expected_kinds = {
        "miti": "chat",
        "miti-jev": "classifier",
        "miti-parts": "chat",
        "oneshot-single": "chat",
        "oneshot-split": "chat",
    }
    assert Engine.evaluations() == sorted(expected_kinds)
    for name, expected_kind in expected_kinds.items():
        allowed_pipeline = Engine.load(name).allowed_pipeline
        assert allowed_pipeline is not None and allowed_pipeline.model_kind == expected_kind, name


def test_miti_parts_loads_with_its_own_prompt_and_shared_report():
    engine = Engine.load("miti-parts")
    assert "miti-parts" in Engine.evaluations()
    assert engine.allowed_pipeline == AllowedPipeline("parts", "llm.code_batches", "chat")
    prompt = (engine.folder / "prompts/code.md").read_text(encoding="utf-8")
    assert "supersede" not in prompt and "quote" not in prompt.lower()

    miti = Engine.load("miti")
    assert engine.output_schema() == miti.output_schema()
    for call in calls_of(engine.pipeline.entries):
        for key in ("prompt", "report", "layout"):
            if key in call.with_:
                assert (engine.folder / call.with_[key]).is_file()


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
def test_batch_config_is_checked_against_the_allowed_pipeline(
    tmp_path, segment, batch, drop_rate, error,
):
    steps = [VOLLEYS]
    if segment == "parts":
        steps.append(step("segment.parts"))
    steps.append(coder(batch=batch, max_drop_rate=drop_rate))
    pipe, contracts_dir = make(tmp_path, steps, [row(segment, "llm.code_batches")])
    if error:
        with pytest.raises(ConfigError, match=error):
            load_pipeline(pipe, contracts_dir)
    else:
        resolved = load_pipeline(pipe, contracts_dir).allowed_pipeline
        assert resolved is not None and resolved.match.segment == segment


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
    pipe, contracts_dir = make(
        tmp_path, [VOLLEYS, *tail], [row("parts", "llm.code_batches")],
    )
    with pytest.raises(ConfigError, match=r"segment\.parts.*before.*llm\.code_batches"):
        load_pipeline(pipe, contracts_dir)


def test_part_mode_rejects_fail_without_retry_at_load(tmp_path):
    coding = coder(max_drop_rate=OMITTED)
    coding["with"]["on_bad_output"] = "fail"
    pipe, contracts_dir = make(
        tmp_path, [VOLLEYS, step("segment.parts"), coding],
        [row("parts", "llm.code_batches")],
    )
    with pytest.raises(ConfigError, match=r"on_bad_output.*halve.*part mode"):
        load_pipeline(pipe, contracts_dir)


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
    pipe, contracts_dir = make(
        tmp_path, [VOLLEYS, *tail], [row("parts", "code.jev", "classifier")],
    )
    with pytest.raises(ConfigError, match=error):
        load_pipeline(pipe, contracts_dir)


def test_jev_consumes_outputs_of_completed_parallel_blocks_and_requires_all_runs(tmp_path):
    pipe, contracts_dir = make(
        tmp_path,
        [VOLLEYS, {"parallel": [PARTS]}, {
            "repeat": "n_runs", "steps": [{"parallel": [JEV_CODER]}, JEV_GLOBALS],
        }],
        [row("parts", "code.jev", "classifier")],
    )
    for pipeline in (load_pipeline(pipe, contracts_dir), Engine.load("miti-jev").pipeline):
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
    pipe, contracts_dir = make(tmp_path, [step("toy.use")])
    with pytest.raises(ConfigError, match=r"toy\.make.* must run before toy\.use"):
        load_pipeline(pipe, contracts_dir)
    ok = tmp_path / "ok"
    ok.mkdir()
    pipe, contracts_dir = make(ok, [step("toy.make"), step("toy.use")])
    assert load_pipeline(pipe, contracts_dir).allowed_pipeline is None


def test_real_steps_declare_what_the_loader_checks():
    assert STEPS["segment.parts"].needs == {"volleys"} and STEPS["segment.parts"].segment == "parts"
    assert STEPS["segment.volleys"].segment == "volley"
    assert {n for n, s in STEPS.items() if s.coder} == {
        "llm.code_batches", "llm.oneshot", "code.jev",
    }
    assert STEPS["llm.code_batches"].check_with is not None
