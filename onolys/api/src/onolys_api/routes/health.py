"""Unauthenticated service liveness."""

from fastapi import APIRouter
from pydantic import BaseModel

from onolys_api.utils.config import Settings
from onolys_api.utils.errors import ERROR_RESPONSES


class Healthz(BaseModel):
    """A liveness response that identifies the running build and service mode."""
    status: str = "ok"
    service_mode: str
    code_version: str


def make_health_router(settings: Settings) -> APIRouter:
    """Expose an unauthenticated liveness probe with the current deployment details."""
    router = APIRouter()

    @router.get(
        "/healthz",
        operation_id="getHealthz",
        response_model=Healthz,
        responses=ERROR_RESPONSES,
        tags=["system"],
        summary="Liveness (no auth)",
    )
    async def healthz() -> Healthz:
        return Healthz(service_mode=settings.service_mode, code_version=settings.git_sha)

    return router
