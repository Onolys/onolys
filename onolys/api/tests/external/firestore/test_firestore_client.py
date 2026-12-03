from onolys_api.external.firestore.store import make_firestore_client
from onolys_api.utils.config import Settings


def test_emulator_host_needs_no_project_or_credentials(monkeypatch):
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "127.0.0.1:8080")
    client = make_firestore_client(Settings(env="test", gcp_project=""))
    assert client.project
