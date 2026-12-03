import pytest

pytestmark = pytest.mark.unit


async def test_healthz(client):
    r = await client.get("/v1/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service_mode": "combined", "code_version": "abc123"}
    assert r.headers["x-request-id"]
