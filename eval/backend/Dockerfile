# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Build from repo root with docker build -f eval/backend/Dockerfile .
# Docker Official Image multi-platform index. See docs/onolys/implementation/container-images.md.
FROM docker.io/library/python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS base

FROM base AS build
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
# The service never uses the dataset-prep tools of the core package; keep them out of the image.
RUN cd /opt/venv/lib/python3.12/site-packages/onolys_eval \
    && rm -rf convert fetch.py upload.py cli.py __main__.py \
       __pycache__/fetch.* __pycache__/upload.* __pycache__/cli.* __pycache__/__main__.* \
    && rm -f /opt/venv/bin/onolys-eval

FROM base
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --only-upgrade libpam-modules libpam-modules-bin libpam-runtime libpam0g zlib1g libc6 libc-bin util-linux util-linux-extra libblkid1 libmount1 libsmartcols1 libuuid1 mount bsdutils \
    && dpkg-query -W -f='${binary:Package}\t${Version}\n' > /usr/local/share/debian-packages.tsv \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home onolys \
    && /usr/local/bin/python -m pip uninstall --yes pip \
    && rm -r /usr/local/lib/python3.12/ensurepip
COPY --from=build /opt/venv /opt/venv
COPY onolys/infra/models.yaml /app/config/models.yaml
COPY onolys/infra/prices.yaml /app/config/prices.yaml
COPY onolys/infra/routes-base.yaml /app/config/routes-base.yaml
COPY onolys/infra/staging/routes.yaml /app/config/staging/routes.yaml
COPY onolys/infra/prod/routes.yaml /app/config/prod/routes.yaml
COPY onolys/infra/stt_providers.yaml /app/config/stt_providers.yaml
ARG GIT_SHA=dev
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8080 ENV=staging \
    PRICES_FILE=/app/config/prices.yaml \
    GIT_SHA=${GIT_SHA} \
    LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /app
USER onolys
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn --factory onolys_eval_backend.app:create_app --host 0.0.0.0 --port ${PORT} --no-access-log"]
