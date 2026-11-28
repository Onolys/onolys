from importlib import resources

import pytest

from onolys_engine.config import locate_config_file

pytestmark = pytest.mark.unit


def test_config_next_to_routes_file_wins_over_the_packaged_default(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "routes.yaml"))
    sibling = tmp_path / "providers.yaml"
    sibling.write_text("providers: {}")
    assert locate_config_file("providers.yaml", "constants.py", "onolys_engine") == sibling
    sibling.unlink()
    assert locate_config_file(
        "providers.yaml", "constants.py", "onolys_engine"
    ).read_text() == resources.files("onolys_engine").joinpath("constants.py").read_text()


def test_packaged_default_is_used_without_routes_file(monkeypatch):
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    assert locate_config_file("providers.yaml", "constants.py", "onolys_engine").name == "constants.py"
