"""Typed settings for the env-var interface (see ../.env.example)."""

import os
from typing import Annotated
from urllib.parse import urlsplit

from onolys_engine import ConfigError
from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from onolys_api.constants import (
    ADAPTER_KINDS,
    APP_HOSTS,
    AUTH_MODES,
    ENVS,
    LOCAL_ENVS,
    SERVICE_MODES,
)


def _validate_app_base_url(value: str, env: str) -> None:
    try:
        parts = urlsplit(value)
        port = parts.port  # malformed or out-of-range ports raise ValueError
        origin_only = (
            bool(value)
            and not any(c.isspace() or ord(c) < 32 or c == "\\" for c in value)
            and parts.username is None
            and parts.password is None
            and not parts.path
            and "?" not in value
            and "#" not in value
        )
        allowed = (
            parts.scheme == "https" and parts.hostname in APP_HOSTS and port in (None, 443)
        ) or (env in LOCAL_ENVS and parts.scheme == "http" and parts.hostname == "localhost")
        if origin_only and allowed:
            return
    except ValueError:
        pass
    raise ConfigError(
        "APP_BASE_URL must be an HTTPS origin on a known app host "
        "(http://localhost:<port> is allowed for local or test)"
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True, alias_generator=str.upper, populate_by_name=True,
    )

    env: str = "test"
    service_mode: str = "combined"
    pr_preview: bool = False  # staging-only combined mode with stub providers
    auth_mode: str = "fake"
    adapters: str = "stub"
    gcp_project: str = ""
    region: str = ""
    auth_project: str = ""
    audio_bucket: str = ""
    cors_origins: Annotated[tuple[str, ...], NoDecode] = ()
    eval_cap_day: int = 10
    ai_cap_day: int = 5
    max_active_runs: int = 1
    tasks_queue: str = ""
    tasks_sa: str = ""
    worker_url: str = ""
    routes_file: str = ""
    default_preset: str = ""
    prod_engine: str = "miti"
    # Presets beyond the default that users may pick: empty in prod unless the owner opts in
    extra_presets: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(), validation_alias="ENABLED_EXTRA_PRESETS"
    )
    git_sha: str = "dev"
    revision: str = Field(default="", validation_alias="K_REVISION")  # Cloud Run `K_REVISION`
    stt_cap_factor: float = 3.0  # STT poll cap = factor x audio duration ...
    stt_cap_min_s: float = 300.0  # ... but never under this
    stt_time_limit_s: float = 1200.0  # ... and never over this (the old flat limit)
    voice_url: str = "ws://localhost:8081"  # voice relay base (no path); `wss://` outside local
    ai_max_seconds: int = 600  # hard cap on one interview
    ai_warn_seconds: int = 480  # client warns the user at this elapsed time
    ai_min_seconds: int = 300  # shortest recording worth sending to the audit
    ai_tolerance_seconds: int = 30  # only the interview ceiling: AI_MAX_SECONDS + this
    # relay/upload mismatch: tolerated up to max(this, pct of relay)
    ai_mismatch_min_seconds: int = 60
    ai_mismatch_pct: int = 15
    ai_abandon_count_seconds: int = 30  # ended/abandoned under this: the usage unit is refunded
    ai_refunds_per_day: int = 3  # at most this many such refunds per user per UTC day
    ai_reconnect_seconds: int = 60  # relay waits this long for a dropped client
    ai_mic_gate: bool = False
    # relay abuse caps: one client audio frame, bytes per second of audio (PCM16 16 kHz is
    # 32000 B/s, so the default tolerates 4x real time for buffered bursts), and how many times
    # one interview may (re)connect before it is ended.
    ai_max_frame_bytes: int = 65536
    ai_max_audio_bytes_per_s: int = 128000
    ai_max_connects: int = 30
    # Explicit construction supports local tests; from_env leaves it empty when unset (emails 503).
    app_base_url: str = "http://localhost:5173"
    email_from: str = "Onolys <no-reply@onolys.com>"
    resend_api_key: str = ""
    client_ip_trusted_hops: int = 1  # X-Forwarded-For hops to skip from the right (infra.md)
    uid_hmac_key: str = ""  # keys the `uid_hash` log field (Secret Manager `uid-hmac-key-{env}`)

    @field_validator("cors_origins", "extra_presets", mode="before")
    @classmethod
    def comma_separated(cls, value):
        if isinstance(value, str):
            return tuple(item.strip() for item in value.split(",") if item.strip())
        return value

    @field_validator("pr_preview", "ai_mic_gate", mode="before")
    @classmethod
    def normalize_flag(cls, value):
        if isinstance(value, str):
            return value.strip() or False
        return value

    @classmethod
    def from_env(cls) -> "Settings":
        """Load deployment settings, then enforce the runtime environment guards.

        Explicit construction supports partial settings in tests and injected clients.
        """
        env = os.environ.get("ENV")
        if not env:
            raise ConfigError(f"ENV is required ({'|'.join(ENVS)})")
        local = env in LOCAL_ENVS
        if local and os.environ.get("K_SERVICE"):
            raise ConfigError("ENV=local|test is not allowed on Cloud Run (K_SERVICE is set)")
        defaults = {
            "service_mode": "combined" if local else "api",
            "auth_mode": "fake" if local else "idp",
            "adapters": "stub" if local else "real",
            "voice_url": "ws://localhost:8081" if local else "",
            "app_base_url": "",
        }
        try:
            settings = cls(**{k: v for k, v in defaults.items() if k.upper() not in os.environ})
        except ValidationError as exc:
            raise ConfigError(str(exc)) from exc
        settings.validate()
        return settings

    def validate(self) -> None:
        for name, value, allowed in (
            ("ENV", self.env, ENVS),
            ("SERVICE_MODE", self.service_mode, SERVICE_MODES),
            ("ADAPTERS", self.adapters, ADAPTER_KINDS),
            ("AUTH_MODE", self.auth_mode, AUTH_MODES),
        ):
            if value not in allowed:
                raise ConfigError(f"{name} must be one of {', '.join(allowed)}")
        if self.pr_preview and not (
            self.env == "staging"
            and self.service_mode == "combined"
            and self.adapters == "stub"
        ):
            raise ConfigError(
                "PR_PREVIEW requires ENV=staging, SERVICE_MODE=combined, "
                "ADAPTERS=stub"
            )
        if self.auth_mode == "fake" and self.env not in LOCAL_ENVS:
            raise ConfigError("AUTH_MODE=fake is only allowed when ENV is local or test")
        if self.env not in LOCAL_ENVS and not self.uid_hmac_key:
            raise ConfigError("UID_HMAC_KEY is required when ENV is staging or prod")
        if self.client_ip_trusted_hops < 0:
            raise ConfigError("CLIENT_IP_TRUSTED_HOPS must be >= 0")
        if self.app_base_url:  # unset is allowed: auth-email endpoints then answer 503
            _validate_app_base_url(self.app_base_url, self.env)
        for kind, day in (("EVAL", self.eval_cap_day), ("AI", self.ai_cap_day)):
            if day < 0:
                raise ConfigError(f"{kind}_CAP_DAY must be >= 0")
        if self.max_active_runs < 0:
            raise ConfigError("MAX_ACTIVE_RUNS must be >= 0")
        if self.stt_cap_factor <= 0 or self.stt_cap_min_s <= 0:
            raise ConfigError("STT_CAP_FACTOR and STT_CAP_MIN_S must be > 0")
        if self.stt_time_limit_s < self.stt_cap_min_s:
            raise ConfigError("STT_TIME_LIMIT_S must be >= STT_CAP_MIN_S")
        for name, v in (
            ("AI_MAX_SECONDS", self.ai_max_seconds),
            ("AI_WARN_SECONDS", self.ai_warn_seconds),
            ("AI_MIN_SECONDS", self.ai_min_seconds),
            ("AI_TOLERANCE_SECONDS", self.ai_tolerance_seconds),
            ("AI_MISMATCH_MIN_SECONDS", self.ai_mismatch_min_seconds),
            ("AI_MISMATCH_PCT", self.ai_mismatch_pct),
            ("AI_ABANDON_COUNT_SECONDS", self.ai_abandon_count_seconds),
            ("AI_REFUNDS_PER_DAY", self.ai_refunds_per_day),
            ("AI_RECONNECT_SECONDS", self.ai_reconnect_seconds),
        ):
            if v < 0:
                raise ConfigError(f"{name} must be >= 0")
        for name, v in (
            ("AI_MAX_FRAME_BYTES", self.ai_max_frame_bytes),
            ("AI_MAX_AUDIO_BYTES_PER_S", self.ai_max_audio_bytes_per_s),
            ("AI_MAX_CONNECTS", self.ai_max_connects),
        ):
            if v <= 0:
                raise ConfigError(f"{name} must be > 0")
        if self.ai_max_seconds <= 0 or self.ai_warn_seconds >= self.ai_max_seconds:
            raise ConfigError("AI_WARN_SECONDS must be < AI_MAX_SECONDS (> 0)")
        if self.voice_url:
            scheme = ("ws://", "wss://") if self.env in LOCAL_ENVS else ("wss://",)
            if not self.voice_url.startswith(scheme) or self.voice_url.endswith("/"):
                raise ConfigError("VOICE_URL must be a wss:// base URL without a trailing slash")

        if self.env not in LOCAL_ENVS:
            if self.service_mode == "combined" and not self.pr_preview:
                raise ConfigError(
                    "SERVICE_MODE=combined requires local/test or an explicit staging PR_PREVIEW"
                )
            if self.adapters == "real" or self.pr_preview:
                required = ["GCP_PROJECT", "REGION", "AUTH_PROJECT"]
                if self.service_mode in ("api", "worker"):
                    required += ["AUDIO_BUCKET", "TASKS_QUEUE", "TASKS_SA", "WORKER_URL"]
                if self.service_mode == "api" or self.pr_preview:
                    required += ["VOICE_URL"]
                if self.pr_preview:
                    required += ["AUDIO_BUCKET"]
                for name in required:
                    if not getattr(self, name.lower()).strip():
                        raise ConfigError(f"{name} is required for deployed {self.service_mode}")
