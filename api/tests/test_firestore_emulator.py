"""Integration smoke: Firestore read/write against the local emulator.

Runs in CI under `firebase emulators:exec`; requires the local emulator.
"""

import uuid

import pytest

pytestmark = pytest.mark.integration


def test_firestore_roundtrip(firestore_client):
    client = firestore_client
    ref = client.collection("ci_smoke").document(uuid.uuid4().hex)
    ref.set({"hello": "world", "n": 1})
    snap = ref.get()
    assert snap.exists
    assert snap.to_dict() == {"hello": "world", "n": 1}
    ref.delete()
    assert not ref.get().exists
