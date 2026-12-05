"""Public request bodies reject unknown fields; eval fields are unreachable."""

import json

import gen_contracts
import pytest
from helpers.transcript_upload import auth_headers

pytestmark = pytest.mark.unit


async def test_create_session_rejects_unknown_field(client):
    r = await client.post("/v1/sessions", headers=auth_headers(), json={"eval": {}})
    assert r.status_code == 422, r.text


def test_all_request_bodies_forbid_extras(firestore_client):
    doc = json.loads(gen_contracts.render())
    for name, schema in doc["components"]["schemas"].items():
        if name.endswith("Request") and "properties" in schema:
            assert schema.get("additionalProperties") is False, name
