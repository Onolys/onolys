# Container images

**Audience:** maintainers and coding agents.

The [product Dockerfile](../../../onolys/api/Dockerfile) and [eval backend Dockerfile](../../../eval/backend/Dockerfile) build from the same pinned Python Bookworm image index. Both builds use the frozen Python workspace lockfile. The product image installs a pinned Debian ffmpeg package through APT. Both runtime images run as UID 10001, omit pip, and record Debian package names and versions in `/usr/local/share/debian-packages.tsv`.

## Where images live and what is inside

Artifact Registry is Google's private store for container images. Each project has a repository named `onolys` in `us-central1` ([`onolys/infra/main.tf`](../../../onolys/infra/main.tf)). An image path looks like this:

```text
us-central1-docker.pkg.dev/onolys-staging/onolys/api:<commit sha>
```

Eval pushes `eval-backend` to its own project the same way. Staging builds each image once and tags it with the commit. Production does not build: it pulls the exact digest (the image's content fingerprint) that ran in the staging registry ([release flow](release-flow.md#production)). [Staging build step](../../../.github/workflows/prod-deploy-staging.yml)

The product image is Python 3.12 slim with ffmpeg, the API and engine packages, and the runtime config copied to `/app/config`: `models.yaml`, `routes-base.yaml`, `prod/routes.yaml`, `staging/routes.yaml`, `stt_providers.yaml` and `voice_providers.yaml`. The same image runs the api, worker and voice services; `SERVICE_MODE` picks the role ([Cloud Run services](../reference/infra.md#cloud-run-services)). [Dockerfile](../../../onolys/api/Dockerfile)

## Candidate checks

Product CI builds one Linux amd64 candidate, then its smoke and advisory jobs verify and inspect the exported archive. Eval CI scans its own candidate image. The release workflows build or promote images through their release path. [Product image jobs](../../../.github/workflows/prod-ci.yml) · [Eval image job](../../../.github/workflows/eval-ci.yml)

Read the full advisory report and the high and critical findings summary together. The gate uses the installed package inventory and requires a known fix for findings that meet its severity cutoff. Follow the scanner output for advisory feed freshness and package-level evidence. [Scanner](../../../scripts/ci/scan_container.sh) · [Advisory gate](../../../scripts/ci/check_image_advisories.py)

## Update pins

Review the image index and the affected platforms when changing either Dockerfile. When updating the product ffmpeg pin, check that the selected signed Debian package index contains the requested build.
