"""`ResourceId`: only `uuid4().hex` ids reach a handler; anything else is a 422."""

import httpx
import pytest
from fastapi import FastAPI

from onolys_api.utils.ids import ResourceId

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("rid", "status"),
    [("a" * 32, 200), ("0123456789abcdef" * 2, 200), ("A" * 32, 422), ("a" * 31, 422),
     ("a" * 33, 422), ("g" * 32, 422)],
)
async def test_only_lowercase_hex32_ids_are_accepted(rid, status):
    app = FastAPI()

    @app.get("/x/{rid}")
    def get(rid: ResourceId) -> dict:
        return {"id": rid}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get(f"/x/{rid}")).status_code == status
