"""Limit defaults."""


import pytest
from helpers import session_requests
from helpers.session_requests import alice_headers

api = session_requests.api

repo = session_requests.repo


pytestmark = pytest.mark.unit


async def test_upload_limits_survives_a_bad_default_preset(api, monkeypatch):
    def boom(*a, **kw):
        raise ValueError("bad preset")

    monkeypatch.setattr(api.app.state.presets, "resolve", boom)  # type: ignore[attr-defined]
    r = await api.get("/v1/upload-limits", headers=alice_headers())
    assert r.status_code == 200 and r.json()["max_bytes"] > 0
