import pytest

from onolys_engine.errors import ConfigError, EngineError, InputError


def test_error_hierarchy():
    assert issubclass(InputError, EngineError) and issubclass(ConfigError, EngineError)
    with pytest.raises(EngineError):
        raise InputError("bad")


def test_run_context_defaults():
    from onolys_engine.context import RunContext

    ctx = RunContext(llm=object(), metrics=object(), request_id="r1")
    assert ctx.deadline is None and ctx.request_id == "r1"
