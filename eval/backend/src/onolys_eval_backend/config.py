"""Validated eval settings, read from the service environment."""

from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class EvalConfig(BaseSettings):
    """Read from the service environment; keyword arguments (tests) win over it.

    Empty environment variables count as unset.
    """

    model_config = SettingsConfigDict(
        frozen=True, populate_by_name=True, extra="ignore", str_strip_whitespace=True,
        hide_input_in_errors=True, env_ignore_empty=True,
    )

    auth_project: str = Field(min_length=1, validation_alias="AUTH_PROJECT")
    allowed_emails: Annotated[frozenset[str], NoDecode] = Field(
        min_length=1, validation_alias="ALLOWED_EMAILS"
    )
    cors_origins: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(), validation_alias="CORS_ORIGINS"
    )
    environment: str = Field(min_length=1, validation_alias="ENV")
    project: str = Field(min_length=1, validation_alias="GCP_PROJECT")
    region: str = Field(min_length=1, validation_alias="REGION")
    datasets_bucket: str = Field(min_length=1, validation_alias="DATASETS_BUCKET")
    session_bucket: str = Field(default="", validation_alias="SESSION_BUCKET")
    uid_hmac_key: SecretStr = Field(min_length=1, validation_alias="UID_HMAC_KEY")
    tasks_queue: str = Field(min_length=1, validation_alias="TASKS_QUEUE")
    tasks_sa: str = Field(min_length=1, validation_alias="TASKS_SA")
    worker_url: str = Field(min_length=1, validation_alias="WORKER_URL")
    task_audience: str = Field(min_length=1, validation_alias="TASKS_OIDC_AUDIENCE")
    default_preset: str = Field(min_length=1, validation_alias="DEFAULT_PRESET")
    routes_file: str = Field(min_length=1, validation_alias="ROUTES_FILE")
    # The prod routes file (`onolys/infra/prod/routes.yaml`, shipped in the image). It only names
    # the "(prod)" default combo; runs execute on `routes_file`.
    prod_routes_file: str = Field(
        default="/app/config/prod/routes.yaml", min_length=1, validation_alias="PROD_ROUTES_FILE"
    )
    git_sha: str | None = Field(default=None, validation_alias="GIT_SHA")
    max_per_provider: int = Field(ge=1, validation_alias="MAX_PER_PROVIDER")
    fake_blob_dir: str = Field(default="", validation_alias="FAKE_BLOB_DIR")
    fake_blob_base_url: str = Field(default="", validation_alias="FAKE_BLOB_BASE_URL")
    blob_signer_email: str = Field(default="", validation_alias="BLOB_SIGNER_EMAIL")

    @model_validator(mode="after")
    def cloud_requires_session_bucket(self):
        """Require a storage bucket when running outside local development or tests."""
        if not self.is_local and not self.session_bucket:
            raise ValueError("SESSION_BUCKET is required")
        return self

    @property
    def is_local(self) -> bool:
        """Local dev and tests use in-process queues and a local blob folder."""
        return self.environment in {"local", "test"}

    @field_validator("allowed_emails", mode="before")
    @classmethod
    def parse_allowlist(cls, value):
        """Split comma-separated email settings and normalize them for matching."""
        if isinstance(value, str):
            return frozenset(e.strip().lower() for e in value.split(",") if e.strip())
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        """Accept a list of exact browser origins and reject wildcard and null origins."""
        if isinstance(value, str):
            value = tuple(origin.strip() for origin in value.split(",") if origin.strip())
        if any("*" in origin or origin == "null" for origin in value):
            raise ValueError("CORS_ORIGINS must list exact origins (no wildcards)")
        return value

    @field_validator("worker_url", "task_audience")
    @classmethod
    def normalize_url(cls, value):
        """Trim trailing slashes from the task endpoint and expected OIDC audience."""
        return value.rstrip("/")
