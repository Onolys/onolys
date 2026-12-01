"""Paths to the repository runtime configuration shared by package tests."""

from pathlib import Path

CONFIG_ROOT = Path(__file__).resolve().parents[3] / "infra"
ROUTES_FILE = CONFIG_ROOT / "staging" / "routes.yaml"  # the one routes source engine tests read
