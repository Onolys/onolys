from unittest.mock import patch

from onolys_api.config import Settings
from onolys_api.repo.firestore import make_firestore_client


def test_client_uses_project_and_sdk_default_database():
    with patch("onolys_api.repo.firestore.firestore.Client") as C:
        make_firestore_client(
            Settings(
                env="staging", auth_mode="idp", gcp_project="onolys"
            )
        )
    kw = C.call_args.kwargs
    assert kw["project"] == "onolys"
    assert "database" not in kw


def test_client_default_database(monkeypatch):
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    with patch("onolys_api.repo.firestore.firestore.Client") as C:
        make_firestore_client(Settings(env="local", gcp_project="p"))
    assert "database" not in C.call_args.kwargs


def test_client_uses_anonymous_credentials_with_emulator(monkeypatch):
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "127.0.0.1:8080")
    with patch("onolys_api.repo.firestore.firestore.Client") as C:
        make_firestore_client(Settings(env="test", gcp_project=""))
    kw = C.call_args.kwargs
    assert kw["project"] == "demo-onolys"
    assert type(kw["credentials"]).__name__ == "AnonymousCredentials"
