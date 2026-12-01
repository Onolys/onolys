"""Guard: Cloud Run services keep deploy-owned fields out of Terraform's reach (no network).

Deploy workflows own image, revision-level env and secret refs; Terraform owns the service shell, IAM and scaling.
Provider v6 models `env` as a set, so the whole block must be ignored. Run: python3 -m pytest onolys/infra/scripts -q
"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]
SERVICE_FILES = sorted(
    [*(ROOT / "onolys/infra/modules/environment").glob("*.tf"), *(ROOT / "eval/infra/modules/environment").glob("*.tf")]
)
OWNED_BY_DEPLOY = ("template[0].containers[0].image", "template[0].containers[0].env")


def services():
    for path in SERVICE_FILES:
        text = path.read_text()
        for m in re.finditer(r'^resource "google_cloud_run_v2_service" "(\w+)" \{\n(.*?)^\}\n', text, re.M | re.S):
            yield pytest.param(m.group(2), id=f"{path.parts[-5]}:{m.group(1)}")


def test_services_found():
    assert len(list(services())) == 5


@pytest.mark.parametrize("body", services())
def test_deploy_owned_fields_are_ignored(body):
    block = re.search(r"ignore_changes\s*=\s*\[(.*?)\n\s*\]", body, re.S)
    assert block, "service has no lifecycle ignore_changes"
    ignored = re.sub(r"#.*", "", block.group(1))
    for field in OWNED_BY_DEPLOY:
        assert field in ignored, f"{field} must be deploy-owned (ignore_changes)"
