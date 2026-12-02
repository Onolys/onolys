import pytest

from onolys_engine.implementation.utils.errors import ConfigError, EngineError, InputError


def test_error_hierarchy():
    assert issubclass(InputError, EngineError) and issubclass(ConfigError, EngineError)
    with pytest.raises(EngineError):
        raise InputError("bad")
