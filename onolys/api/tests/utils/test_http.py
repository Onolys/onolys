"""Shared HTTP stack: request id propagation, body limit and the not-found envelope."""

import pytest

from onolys_api.utils.constants import MAX_JSON_BODY_BYTES

pytestmark = pytest.mark.unit


async def test_a_sane_request_id_is_echoed(client):
    r = await client.get("/v1/healthz", headers={"X-Request-ID": "req-123"})
    assert r.headers["x-request-id"] == "req-123"


async def test_an_unsafe_request_id_is_replaced_by_a_generated_one(client):
    r = await client.get("/v1/healthz", headers={"X-Request-ID": "bad id\twith space"})
    rid = r.headers["x-request-id"]
    assert rid != "bad id\twith space" and len(rid) == 32


async def test_a_json_body_over_the_limit_is_rejected_with_the_error_envelope(client):
    r = await client.post("/v1/sessions", content=b"x" * (MAX_JSON_BODY_BYTES + 1),
                          headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert r.json()["status"] == 413
