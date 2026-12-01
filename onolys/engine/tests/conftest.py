import pytest
from helpers.config import ROUTES_FILE


@pytest.fixture(autouse=True)
def routes_file(monkeypatch):
    """Engine tests read the staging routes file, the one maintained routes source."""
    monkeypatch.setenv("ROUTES_FILE", str(ROUTES_FILE))
