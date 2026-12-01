"""Shared native eval integration fixtures."""

import pytest
from helpers.native import compare_world, isolated_world, native_services  # noqa: F401
from helpers.paths import MODELS_YAML, PRICES_YAML, ROUTES_YAML

from onolys_eval_backend.config import EvalConfig

pytest_plugins = ["helpers.runs"]


@pytest.fixture(autouse=True)
def settings_come_from_arguments(monkeypatch):
    """Settings read the environment; tests pass them as arguments, never from the shell."""
    for field in EvalConfig.model_fields.values():
        monkeypatch.delenv(field.validation_alias, raising=False)
    # The engine reads ROUTES_FILE itself (it requires one); the deletion above must not remove it.
    monkeypatch.setenv("ROUTES_FILE", str(ROUTES_YAML))


@pytest.fixture(scope="session", autouse=True)
def routes_file_for_seeded_worlds():
    """The session-scoped compare world runs the engine before any per-test setup."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ROUTES_FILE", str(ROUTES_YAML))
        yield


@pytest.fixture(autouse=True)
def config_files_come_from_onolys_infra(monkeypatch):
    """Eval owns no config copies; code reads models and prices from the product files by env path."""
    monkeypatch.setenv("MODELS_FILE", str(MODELS_YAML))
    monkeypatch.setenv("PRICES_FILE", str(PRICES_YAML))


def pytest_collection_modifyitems(items):
    """Keep tests using native Firestore fixtures in the emulator CI job."""
    emulator_fixtures = {"native_services", "compare_world", "isolated_world"}
    for item in items:
        if emulator_fixtures & set(item.fixturenames):
            item.add_marker(pytest.mark.emulator)
