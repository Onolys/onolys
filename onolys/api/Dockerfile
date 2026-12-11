# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# One image for api, worker, combined and voice mode. Build from the REPO ROOT:
#   docker build -f onolys/api/Dockerfile --build-arg GIT_SHA=$(git rev-parse HEAD) -t onolys-api .
#   docker run --rm -p 8080:8080 -e ENV=local -e SERVICE_MODE=combined \
#     -e ROUTES_FILE=/app/config/staging/routes.yaml onolys-api
# Cloud Run (onolys/infra/modules/environment/services.tf) sets PORT, SERVICE_MODE and the rest of the env.

# Docker Official Image multi-platform index. See docs/onolys/implementation/container-images.md.
FROM docker.io/library/python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS base

FROM base AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=hardlink UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir uv==0.13.4
WORKDIR /src
# Dependency layer: manifests only (every workspace member's pyproject must exist for uv).
COPY pyproject.toml uv.lock ./
COPY onolys/engine/pyproject.toml onolys/engine/pyproject.toml
COPY onolys/api/pyproject.toml onolys/api/pyproject.toml
COPY eval/core/pyproject.toml eval/core/pyproject.toml
COPY eval/backend/pyproject.toml eval/backend/pyproject.toml
RUN uv sync --frozen --no-dev --package onolys-api --no-install-workspace
# Source: engine (protocol, evaluations, schemas and fixtures in its wheel), and api (its wheel omits the dev-only docs).
COPY onolys/engine onolys/engine
COPY onolys/api/src onolys/api/src
RUN uv sync --frozen --no-dev --no-editable --package onolys-api

FROM base
# An interrupted BuildKit layer is discarded, so skip APT/dpkg disk syncs while installing.
# Remove the helper in the same layer so it stays out of the runtime image.
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get install -y --no-install-recommends eatmydata \
    && eatmydata apt-get install -y --no-install-recommends ffmpeg=7:5.1.9-0+deb12u1 \
    && eatmydata apt-get install -y --only-upgrade libpam-modules libpam-modules-bin libpam-runtime libpam0g zlib1g libc6 libc-bin util-linux util-linux-extra libblkid1 libmount1 libsmartcols1 libuuid1 mount bsdutils \
    && apt-get purge -y eatmydata libeatmydata1 \
    && dpkg-query -W -f='${binary:Package}\t${Version}\n' > /usr/local/share/debian-packages.tsv \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home onolys \
    && /usr/local/bin/python -m pip uninstall --yes pip \
    && rm -r /usr/local/lib/python3.12/ensurepip
COPY --from=build /opt/venv /opt/venv
COPY onolys/infra/models.yaml /app/config/models.yaml
COPY onolys/infra/routes-base.yaml /app/config/routes-base.yaml
COPY onolys/infra/clinician_detection.yaml /app/config/clinician_detection.yaml
COPY onolys/infra/prod/routes.yaml /app/config/prod/routes.yaml
COPY onolys/infra/staging/routes.yaml /app/config/staging/routes.yaml
COPY onolys/infra/stt_providers.yaml /app/config/stt_providers.yaml
COPY onolys/infra/voice_providers.yaml /app/config/voice_providers.yaml
COPY onolys/api/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
ARG GIT_SHA=dev
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8080 GIT_SHA=${GIT_SHA} \
    LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /app
USER onolys
EXPOSE 8080
ENTRYPOINT ["docker-entrypoint.sh"]
