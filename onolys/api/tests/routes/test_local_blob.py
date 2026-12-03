"""Optional upload preconditions are authenticated and enforced by the local store route."""

from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import httpx
from fastapi import FastAPI

from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.routes.local_blob import make_local_blob_router


async def test_local_create_only_upload_rejects_empty_and_duplicate_writes(tmp_path):
    store = LocalBlobStore(tmp_path, base_url="http://local")
    app = FastAPI()
    app.include_router(make_local_blob_router(store))
    signed = store.signed_upload("input.wav", "audio/wav", 50, min_bytes=1, create_only=True)
    assert signed.headers == {
        "Content-Type": "audio/wav", "x-goog-content-length-range": "1,50",
        "x-goog-if-generation-match": "0",
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        assert (await client.put(signed.url, content=b"", headers=signed.headers)).status_code == 403
        assert (await client.put(signed.url, content=b"first", headers=signed.headers)).status_code == 200
        assert (await client.put(signed.url, content=b"second", headers=signed.headers)).status_code == 412
    assert store.get_bytes("input.wav") == b"first"


async def test_local_upload_constraints_cannot_be_removed_from_signed_url(tmp_path):
    store = LocalBlobStore(tmp_path, base_url="http://local")
    app = FastAPI()
    app.include_router(make_local_blob_router(store))
    signed = store.signed_upload("input.wav", "audio/wav", 50, min_bytes=1, create_only=True)
    parts = urlsplit(signed.url)
    query = parse_qs(parts.query)
    query["min"] = ["0"]
    query["create_only"] = ["false"]
    tampered = urlunsplit((*parts[:3], urlencode(query, doseq=True), parts.fragment))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        assert (await client.put(tampered, content=b"first", headers=signed.headers)).status_code == 403
        missing = {"Content-Type": "audio/wav", "x-goog-content-length-range": "1,50"}
        assert (await client.put(signed.url, content=b"first", headers=missing)).status_code == 403
    assert not store.exists("input.wav")


async def test_default_local_upload_keeps_replace_and_empty_body_behavior(tmp_path):
    store = LocalBlobStore(tmp_path, base_url="http://local")
    app = FastAPI()
    app.include_router(make_local_blob_router(store))
    signed = store.signed_upload("input.wav", "audio/wav", 50)
    assert signed.headers == {"Content-Type": "audio/wav", "x-goog-content-length-range": "0,50"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        assert (await client.put(signed.url, content=b"first", headers=signed.headers)).status_code == 200
        assert (await client.put(signed.url, content=b"", headers=signed.headers)).status_code == 200
    assert store.get_bytes("input.wav") == b""


async def test_signed_upload_stops_reading_at_limit_without_publishing(tmp_path):
    store = LocalBlobStore(tmp_path, base_url="http://local")
    app = FastAPI()
    app.include_router(make_local_blob_router(store))
    signed = store.signed_upload("input.wav", "audio/wav", 4)
    consumed = []

    async def chunks():
        for chunk in (b"123", b"45", b"6"):
            consumed.append(chunk)
            yield chunk

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
        response = await client.put(signed.url, content=chunks(), headers=signed.headers)
    assert response.status_code == 403
    assert consumed == [b"123", b"45"]
    assert not store.exists("input.wav")
