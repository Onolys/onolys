# syntax=docker/dockerfile:1
# Build from repo root with docker build -f eval/backend/Dockerfile .
FROM python:3.12-slim-bookworm AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir uv==0.13.4
WORKDIR /src
# Dependency layer: manifests only (every workspace member's pyproject must exist for uv).
COPY pyproject.toml uv.lock ./
COPY onolys/engine/pyproject.toml onolys/engine/pyproject.toml
COPY onolys/api/pyproject.toml onolys/api/pyproject.toml
COPY eval/core/pyproject.toml eval/core/pyproject.toml
COPY eval/backend/pyproject.toml eval/backend/pyproject.toml
RUN uv sync --frozen --no-dev --package onolys-eval-backend --no-install-workspace
COPY onolys/engine onolys/engine
COPY onolys/api/src onolys/api/src
COPY eval/core/src eval/core/src
COPY eval/backend/src eval/backend/src
RUN uv sync --frozen --no-dev --no-editable --package onolys-eval-backend

FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home onolys
COPY --from=build /opt/venv /opt/venv
COPY onolys/infra/models.yaml /app/config/models.yaml
COPY onolys/infra/prices.yaml /app/config/prices.yaml
COPY onolys/infra/staging/routes.yaml /app/config/staging/routes.yaml
COPY onolys/infra/staging/stt_providers.yaml /app/config/staging/stt_providers.yaml
ARG GIT_SHA=dev
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8080 ENV=staging \
    PRICES_FILE=/app/config/prices.yaml \
    GIT_SHA=${GIT_SHA} \
    LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /app
USER onolys
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn --factory onolys_eval_backend.app:create_app --host 0.0.0.0 --port ${PORT} --no-access-log"]
