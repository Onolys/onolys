"""Real database fixtures restricted to a local Firestore emulator."""

import os
import socket
import uuid

import pytest
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

from onolys_api.external.firestore.store import Db
from onolys_api.utils.constants import FEATURE_FLAGS_COLLECTION, FLAG_NAMES


@pytest.fixture
def firestore_project():
    host = os.environ.get("FIRESTORE_EMULATOR_HOST", "")
    if host not in {"127.0.0.1:8080", "localhost:8080"}:
        pytest.fail(
            "Needs emulator: set FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 "
            "and start the local Firestore emulator"
        )
    try:
        with socket.create_connection((host.split(":")[0], 8080), timeout=2):
            pass
    except OSError:
        pytest.fail("Needs emulator: start the local Firestore emulator on 127.0.0.1:8080")
    return f"demo-api-{uuid.uuid4().hex[:20]}"


@pytest.fixture
def firestore_client(firestore_project, monkeypatch):
    client = firestore.Client(project=firestore_project, credentials=AnonymousCredentials())
    for name in FLAG_NAMES:  # every flag on for everyone; tests override or delete one as needed
        client.collection(FEATURE_FLAGS_COLLECTION).document(name).set({"enabled": True})
    # App factories share the same isolated client.
    monkeypatch.setattr("onolys_api.external.firestore.store.make_firestore_client", lambda settings: client)
    yield client
    client.close()


@pytest.fixture
def db_factory(firestore_client, firestore_project):
    clients = []

    def make(blobs, *, separate_client=False):
        client = firestore_client
        if separate_client:
            client = firestore.Client(project=firestore_project, credentials=AnonymousCredentials())
            clients.append(client)
        return Db(client, blobs)

    yield make
    for client in clients:
        client.close()


def session_paths(repo, sid):
    """Enumerate persisted session documents, including nested collections."""
    paths = []
    ref = repo.client.document(f"sessions/{sid}")
    if ref.get().exists:
        paths.append(ref.path)

    def walk(parent):
        for collection in parent.collections():
            for child in collection.list_documents():
                if child.get().exists:
                    paths.append(child.path)
                walk(child)

    walk(ref)
    status = repo.client.document(f"session_status/{sid}")
    if status.get().exists:
        paths.append(status.path)
    return paths
