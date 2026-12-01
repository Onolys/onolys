# Container images

**Audience:** maintainers and coding agents.

The [product](../../onolys/api/Dockerfile) and [eval backend](../../eval/backend/Dockerfile) Dockerfiles use the same Docker Official Image index for the build and runtime stages. The index preserves platform selection for local builds, including Linux amd64 and arm64. Both runtime images install an exact Debian Bookworm ffmpeg package version with APT signature verification and record installed package names and versions in `/usr/local/share/debian-packages.tsv`. Debian still selects compatible dependencies and the PAM and zlib security updates from the signed Bookworm indexes. The build stages install the Python workspace with the frozen lockfile. The runtime images run as UID 10001 and omit pip.

## Refresh the pins

Review both Dockerfiles weekly and when Docker or Debian publishes a relevant security update. Review the official image index and supported architectures, then update both Dockerfiles in one PR.

```sh
docker buildx imagetools inspect docker.io/library/python:3.12-slim-bookworm
docker buildx imagetools inspect docker.io/docker/dockerfile:1
```

Use the reported index digest with the concrete Python version tag from the index annotations. Check the [upstream Python image source](https://github.com/docker-library/python) and the [Debian ffmpeg security tracker](https://security-tracker.debian.org/tracker/source-package/ffmpeg) when reviewing changes. Compare `apt-cache policy ffmpeg` after `apt-get update` in the pinned base on each intended architecture. Update the package pin when Debian replaces it in the index. A missing package pin causes the build to fail.

## Read the candidate image checks

The [product image build](../../.github/workflows/prod-ci.yml) exports one Linux amd64 candidate and uploads its compressed image archive to the same CI run. Smoke and advisory jobs verify the archive checksum and use that candidate in parallel. The smoke job also checks that Docker loaded the recorded SHA-256 image ID. The [eval image job](../../.github/workflows/eval-ci.yml) scans an archive of its local candidate by image ID. The upload includes the image ID, OSV feed timestamps and checksums, the complete OSV package and advisory report, and a tab-separated report of high or critical findings. The release workflows build separately. Use the candidate report to review changes before merging.

The check fails for a CVSS score of 7.0 or greater when OSV lists a fix for the installed package in the same ecosystem. Debian fixes must be newer than the installed version. Records OSV labels unimportant, findings without a tracked fix, and findings below the cutoff remain in the complete report. Review high or critical findings without a fix during the weekly pin review and update the images when fixes ship. The scanner rejects missing or stale Debian and PyPI advisory snapshots, scan errors, and reports that lack the expected system and Python package inventory. Package inventory and advisory matching run offline after the public feeds download.
