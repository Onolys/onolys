# Container images

**Audience:** maintainers and coding agents.

The [product Dockerfile](../../../onolys/api/Dockerfile) and [eval backend Dockerfile](../../../eval/backend/Dockerfile) build from the same pinned Python Bookworm image index. Each uses the frozen Python workspace lockfile and installs a pinned Debian ffmpeg package through APT. The runtime runs as UID 10001, omits pip, and records Debian package names and versions in `/usr/local/share/debian-packages.tsv`.

## Candidate checks

Product CI builds one Linux amd64 candidate, then its smoke and advisory jobs verify and inspect the exported archive. Eval CI scans its own candidate image. The release workflows build or promote images through their release path. [Product image jobs](../../../.github/workflows/prod-ci.yml) · [Eval image job](../../../.github/workflows/eval-ci.yml)

Read the full advisory report and the high and critical findings summary together. The gate uses the installed package inventory and requires a known fix for findings that meet its severity cutoff. Follow the scanner output for advisory feed freshness and package-level evidence. [Scanner](../../../scripts/ci/scan_container.sh) · [Advisory gate](../../../scripts/ci/check_image_advisories.py)

## Update pins

Review the image index and the affected platforms when changing either Dockerfile. Keep the image and ffmpeg pins aligned across the two services. Check that the selected signed Debian package index contains the requested ffmpeg build. The candidate smoke and advisory jobs verify the rebuilt images in CI.
