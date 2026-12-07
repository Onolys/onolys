"""`coding_miti` gates creating and running upload sessions; everything else stays open."""

import json

import pytest
from helpers.auth import email_for
from helpers.flags import put_flag
from helpers.transcript_upload import Queue, auth_headers, create, document, upload

pytestmark = pytest.mark.unit
UPLOAD_USER = "upload-user"


def off(app):
    put_flag(app, {"enabled": False}, "coding_miti", reset_cache=True)


async def test_flag_off_blocks_create_and_run_only(client, app):
    app.state.queue = Queue()
    sid = await create(client)  # flag on (fixture seeds it): the session exists
    off(app)
    for path in ("/v1/sessions", f"/v1/sessions/{sid}/runs"):
        r = await client.post(path, headers=auth_headers(), json={})
        assert r.status_code == 403, r.text
        assert r.json()["details"][0]["code"] == "feature_disabled"
    assert (await client.get(f"/v1/sessions/{sid}", headers=auth_headers())).status_code == 200
    assert (await upload(client, sid, json.dumps(document()))).status_code == 202


async def test_flag_off_retry_still_works(client, app):
    sid = await create(client)
    assert (await upload(client, sid, json.dumps(document()))).status_code == 202
    app.state.queue = None  # dispatch failure leaves a failed run
    failed = await client.post(f"/v1/sessions/{sid}/runs", headers=auth_headers(), json={})
    assert failed.status_code == 503, failed.text
    app.state.queue = Queue()
    off(app)
    retry = await client.post(f"/v1/sessions/{sid}/retry", headers=auth_headers())
    assert retry.status_code == 202, retry.text


async def test_member_of_passes_and_others_do_not(client, app):
    put_flag(app, {"enabled": True, "memberOf": [email_for(UPLOAD_USER).upper()]}, "coding_miti", reset_cache=True)
    r = await client.post("/v1/sessions", headers=auth_headers(), json={})
    assert r.status_code == 202, r.text
    put_flag(app, {"enabled": True, "memberOf": ["someone-else@example.com"]}, "coding_miti", reset_cache=True)
    r = await client.post("/v1/sessions", headers=auth_headers(), json={})
    assert r.status_code == 403 and r.json()["details"][0]["code"] == "feature_disabled"


async def test_flag_on_passes(client, app):
    app.state.queue = Queue()
    sid = await create(client)
    r = await client.post(f"/v1/sessions/{sid}/runs", headers=auth_headers(), json={})
    assert r.status_code != 403, r.text
