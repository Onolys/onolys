#!/usr/bin/env python3
"""Fail when the eval image carries product web or docs content, or dataset-prep tools.

  check_image_scope.py --image <ref>   # lists the image filesystem with `find` and checks every path
  check_image_scope.py --paths -       # checks a path listing from stdin (tests)

The build context is a whitelist (eval/backend/Dockerfile.dockerignore); this guards against it
being widened by accident.
"""
import argparse
import re
import subprocess
import sys

# A path is out of scope when it is under a product or eval web tree, or under a docs folder of the
# repo tree (/docs, /app, /src) or of one of our own installed packages. Third-party docs are fine.
FORBIDDEN = re.compile(
    r"(^|/)(onolys|eval)/web(/|$)"
    r"|^/(docs|app/docs|src/docs)(/|$)"
    r"|/site-packages/(onolys|onolys_[a-z_]+)/(.*/)?(docs|web)(/|$)"
    # Dataset-prep tools of the core package stay out of the service image.
    r"|/site-packages/onolys_eval/(convert(/|$)|(fetch|upload|cli|__main__)\.py$)"
)


def violations(paths):
    return [path for path in paths if FORBIDDEN.search(path)]


def image_paths(image):
    # Run as root so every directory is readable; skip pseudo filesystems.
    result = subprocess.run(
        ["docker", "run", "--rm", "--user", "root", "--entrypoint", "find", image, "/", "-xdev",
         "-not", "-path", "/proc/*", "-not", "-path", "/sys/*"],
        check=False, capture_output=True, text=True,
    )
    if result.returncode != 0 or not result.stdout:
        sys.exit(f"cannot list image {image}: {result.stderr.strip()}")
    return result.stdout.splitlines()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image")
    source.add_argument("--paths", help="'-' reads one path per line from stdin")
    args = parser.parse_args()
    paths = image_paths(args.image) if args.image else sys.stdin.read().splitlines()
    bad = violations(paths)
    for path in bad:
        print(f"out of scope in eval image: {path}", file=sys.stderr)
    if not bad:
        print(f"image scope: ok ({len(paths)} paths, no onolys/web or docs content)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
