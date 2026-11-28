"""`/v1/api-key`: one active key per user. Token auth only; the secret is shown once."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from onolys_api.auth.deps import (
    ApiKeyCreated,
    ApiKeyInfo,
    AuthUser,
    api_key_info,
    current_user_token_only,
    issue_api_key,
    revoke_current_api_key,
)
from onolys_api.errors import ErrorResponse

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/api-key", tags=["api-key"], responses=ERRORS)

TokenUser = Annotated[AuthUser, Depends(current_user_token_only)]


@router.get("", operation_id="getApiKey", response_model=ApiKeyInfo, summary="Active key metadata")
def get_api_key(request: Request, user: TokenUser) -> ApiKeyInfo:
    return api_key_info(request.app.state.repo, user.uid)


@router.post(
    "",
    operation_id="createApiKey",
    status_code=201,
    response_model=ApiKeyCreated,
    summary="Create a key (revokes the current one); the secret is shown once",
)
def create_api_key(request: Request, user: TokenUser) -> ApiKeyCreated:
    return issue_api_key(request.app.state.repo, user.uid)


@router.delete(
    "", operation_id="deleteApiKey", status_code=204, summary="Revoke the active key (idempotent)"
)
def delete_api_key(request: Request, user: TokenUser) -> Response:
    revoke_current_api_key(request.app.state.repo, user.uid)
    return Response(status_code=204)
