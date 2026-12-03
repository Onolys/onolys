"""Session replay ignores changes in client metadata."""

import pytest
from helpers import session_requests
from helpers.session_requests import alice_headers

api = session_requests.api
repo = session_requests.repo

pytestmark = pytest.mark.unit


async def test_idempotent_replay_ignores_volatile_client_info(api, repo):
    h = {**alice_headers(), "Idempotency-Key": "k1"}
    a = await api.post("/v1/sessions", headers=h, json={"client": {"web_version": "1.0"}})
    b = await api.post("/v1/sessions", headers=h, json={"client": {"web_version": "2.0"}})
    assert b.status_code == 202, b.text
    assert b.headers["Idempotent-Replayed"] == "true" and a.json() == b.json()
    c = await api.post("/v1/sessions", headers=h, json={"title": "other"})
    assert c.status_code == 409  # a real body change still conflicts
