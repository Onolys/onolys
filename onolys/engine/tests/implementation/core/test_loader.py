"""Load-time checks: unknown step and bad `with` keys, nothing else."""

import pytest

from onolys_engine.implementation.core.loader import _entries, load_pipeline
from onolys_engine.implementation.core.runner import Parallel, Repeat, StepCall, step
from onolys_engine.implementation.utils.errors import ConfigError


@step("toy.takes_n")
def takes_n(state, n, label="x"):
    return state


def write_pipeline(tmp_path, text):
    (tmp_path / "pipeline.yaml").write_text(text, encoding="utf-8")
    return tmp_path


def test_unknown_step_fails_at_load(tmp_path):
    folder = write_pipeline(tmp_path, "steps:\n  - use: nope.missing\n")
    with pytest.raises(ConfigError, match="unknown step 'nope.missing'"):
        load_pipeline(folder)


def test_unknown_with_key_fails_at_load():
    with pytest.raises(ConfigError, match="toy.takes_n.*unexpected keyword.*'bogus'"):
        _entries([{"use": "toy.takes_n", "with": {"n": 1, "bogus": 2}}])


def test_missing_with_key_fails_at_load():
    with pytest.raises(ConfigError, match="toy.takes_n.*missing.*'n'"):
        _entries([{"use": "toy.takes_n"}])


def test_valid_pipeline_parses_all_entry_forms(tmp_path):
    folder = write_pipeline(tmp_path, """
protocol: p-1
output_retry: 1
steps:
  - {use: toy.takes_n, with: {n: 1}, stage: code}
  - parallel:
      - {use: toy.takes_n, with: {n: 2}}
      - {use: toy.takes_n, with: {n: 3, label: y}}
  - repeat: n_runs
    steps:
      - {use: toy.takes_n, with: {n: 4}}
""")
    pipeline = load_pipeline(folder)
    first, par, rep = pipeline.entries
    assert isinstance(first, StepCall) and first.stage == "code"
    assert isinstance(par, Parallel) and len(par.branches) == 2
    assert isinstance(rep, Repeat) and rep.count == "n_runs" and len(rep.body) == 1
    assert (pipeline.protocol, pipeline.output_retry) == ("p-1", 1)
