import json
from pathlib import Path

import httpx
import pytest
from helpers.auth import auth_emulator  # noqa: F401
from helpers.firestore import db_factory, firestore_client, firestore_project  # noqa: F401, F811
from helpers.flags import seed_all_flags

from onolys_api.app import create_app
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils.config import Settings

STAGING_ROUTES = Path(__file__).resolve().parents[2] / "infra" / "staging" / "routes.yaml"
SCHEMA = (
    Path(__file__).resolve().parents[3]
    / "docs/contracts/public/errors/public-error-response.schema.json"
)


@pytest.fixture(autouse=True)
def auth_project(monkeypatch):
    monkeypatch.setenv("AUTH_PROJECT", "demo-onolys")


@pytest.fixture(autouse=True)
def routes_file(monkeypatch):
    """The engine needs a routes file; tests read the staging one, as the engine tests do."""
    monkeypatch.setenv("ROUTES_FILE", str(STAGING_ROUTES))


@pytest.fixture
def schema() -> dict:
    return json.loads(SCHEMA.read_text())


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        service_mode="combined",
        auth_project="demo-onolys",
        git_sha="abc123",
        cors_origins=("https://app.onolys.com",),
    )


@pytest.fixture
def blobs(tmp_path):
    return LocalBlobStore(tmp_path / "blobs")


@pytest.fixture
def app(settings, blobs, db_factory):  # noqa: F811
    """The app with every flag on; override one per test with `put_flag(..., reset_cache=True)`."""
    a = create_app(settings, db=db_factory(blobs), blobs=blobs)
    seed_all_flags(a)
    return a


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        yield c


def pytest_collection_modifyitems(items):
    """Keep the CI unit and emulator jobs disjoint through fixture dependencies."""
    for item in items:
        if {"firestore_project", "auth_emulator"}.intersection(item.fixturenames):
            item.add_marker(pytest.mark.firestore)
