"""Serve signed URLs for a local-folder blob store."""

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.utils.constants import LOCAL_BLOB_ROUTE
from onolys_api.utils.request_body import BodyTooLarge, read_bounded_body


def make_local_blob_router(store: LocalBlobStore) -> APIRouter:
    """Serve signed reads and writes against the local file store outside the public API."""
    router = APIRouter(prefix=LOCAL_BLOB_ROUTE, include_in_schema=False)

    def _check(method: str, key: str, m: str, exp: int, ct: str, max_: int, sig: str,
               min_: int = 0, create_only: bool = False) -> None:
        if m != method or not store.verify(method, key, exp, ct, max_, sig, min_, create_only):
            raise HTTPException(403)

    @router.put("/{key:path}")
    async def put_blob(
        key: str,
        request: Request,
        m: str,
        exp: int,
        sig: str,
        ct: str = "",
        max: int = 0,  # noqa: A002
        min: int = 0,  # noqa: A002
        create_only: bool = False,
    ) -> Response:
        _check("PUT", key, m, exp, ct, max, sig, min, create_only)
        if request.headers.get("content-type", "") != ct:
            raise HTTPException(403)
        if min or create_only:
            if request.headers.get("x-goog-content-length-range") != f"{min},{max}":
                raise HTTPException(403)
        if create_only and request.headers.get("x-goog-if-generation-match") != "0":
            raise HTTPException(403)
        try:
            body = await read_bounded_body(request, max)
        except BodyTooLarge:
            raise HTTPException(403) from None
        if len(body) < min:
            raise HTTPException(403)
        try:
            await run_in_threadpool(store.put_bytes, key, body, ct, create_only=create_only)
        except FileExistsError:
            raise HTTPException(412) from None
        return Response(status_code=200)

    @router.get("/{key:path}")
    async def get_blob(key: str, m: str, exp: int, sig: str) -> Response:
        _check("GET", key, m, exp, "", 0, sig)
        try:
            data = await run_in_threadpool(store.get_bytes, key)
        except (BlobNotFoundError, FileNotFoundError):
            raise HTTPException(404) from None
        return Response(content=data, media_type="application/octet-stream")

    return router
