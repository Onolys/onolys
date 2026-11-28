"""Public request bodies reject unknown fields; eval fields are unreachable."""

import json

import pytest
from helpers.transcript_upload import Queue, auth_headers, create, document, upload

from onolys_api import openapi

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("extra", [{"engine": "miti"}, {"route_override": {"x": 1}}, {"eval": {}}])
async def test_post_runs_rejects_eval_fields(client, app, extra):
    app.state.queue = Queue()
    sid = await create(client)
    await upload(client, sid, json.dumps(document()))
    r = await client.post(f"/v1/sessions/{sid}/runs", headers=auth_headers(), json=extra)
    assert r.status_code == 422, r.text


async def test_create_session_rejects_unknown_field(client):
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"eval": {}})
    assert r.status_code == 422, r.text


def test_all_request_bodies_forbid_extras(firestore_client):
    doc = json.loads(openapi.render())
    for name, schema in doc["components"]["schemas"].items():
        if name.endswith("Request") and "properties" in schema:
            assert schema.get("additionalProperties") is False, name
