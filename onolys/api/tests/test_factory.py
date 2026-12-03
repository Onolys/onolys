"""Storage seam factory: which Db/BlobStore a Settings + env combination builds."""

from unittest.mock import MagicMock

import pytest

from onolys_api import factory
from onolys_api.external.gcs.blobs import GcsBlobStore
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in (
        "FAKE_BLOB_DIR",
        "FAKE_BLOB_BASE_URL",
        "BLOB_SIGNER_EMAIL",
        "FIRESTORE_EMULATOR_HOST",
    ):
        monkeypatch.delenv(k, raising=False)


@pytest.mark.parametrize("adapters", ["stub", "real"])
def test_local_blobs_use_local_folder_with_defaults(adapters):
    b = factory.blobs_from_settings(Settings(env="test", adapters=adapters))
    assert isinstance(b, LocalBlobStore)
    assert b.signed_read_url("k").startswith("http://localhost:8000")


def test_local_blobs_honor_dir_and_base_url_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_BLOB_DIR", str(tmp_path / "blobs"))
    monkeypatch.setenv("FAKE_BLOB_BASE_URL", "http://fake.test:9/")
    b = factory.blobs_from_settings(Settings(env="local"))
    b.put_bytes("k", b"abc")
    assert (tmp_path / "blobs").exists()
    assert b.signed_read_url("k").startswith("http://fake.test:9/")


@pytest.mark.parametrize("adapters", ["stub", "real"])
def test_cloud_blobs_are_gcs_with_signer_from_env(monkeypatch, adapters):
    from google.cloud import storage

    client_cls = MagicMock()
    monkeypatch.setattr(storage, "Client", client_cls)
    monkeypatch.setenv("BLOB_SIGNER_EMAIL", "sig@p.iam.gserviceaccount.com")
    b = factory.blobs_from_settings(Settings(env="staging", gcp_project="proj", session_bucket="bkt", adapters=adapters))
    assert isinstance(b, GcsBlobStore) and b.bucket == "bkt"
    client_cls.assert_called_once_with(project="proj")
    assert b._signer_email == "sig@p.iam.gserviceaccount.com"


def test_local_env_with_bucket_configured_uses_gcs_without_signer(monkeypatch):
    from google.cloud import storage

    client_cls = MagicMock()
    monkeypatch.setattr(storage, "Client", client_cls)
    b = factory.blobs_from_settings(Settings(env="local", session_bucket="bkt"))
    assert isinstance(b, GcsBlobStore)
    client_cls.assert_called_once_with(project=None)  # empty project -> ADC default
    assert b._signer_email is None


@pytest.mark.parametrize(
    ("env", "emulator"),
    [("test", None), ("local", None), ("test", "127.0.0.1:1"),
     ("staging", None), ("prod", "127.0.0.1:1")],
)
def test_repo_is_firestore_with_emulator_or_cloud_env(monkeypatch, env, emulator):
    import onolys_api.external.firestore.store as fs

    if emulator:
        monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", emulator)
    client = object()
    seen = {}

    def fake_make(settings):
        seen["settings"] = settings
        return client

    monkeypatch.setattr(fs, "make_firestore_client", fake_make)
    blobs = LocalBlobStore()
    settings = Settings(env=env, gcp_project="p")
    repo = factory.build_db(settings, blobs)
    assert isinstance(repo, fs.Db)
    assert repo.client is client and repo.blobs is blobs
    assert seen["settings"] is settings
