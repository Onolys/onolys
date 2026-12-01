"""Check that Terraform leaves deployed Cloud Run images, env and secret refs alone."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICES = {
    "onolys": ["api", "voice", "worker"],
    "eval": ["eval_backend", "worker"],
}
CLOUD_RUN_SERVICE = re.compile(
    r'^resource "google_cloud_run_v2_service" "(\w+)" \{\n(.*?)^\}\n', re.M | re.S
)
OWNED_BY_DEPLOY = ("template[0].containers[0].image", "template[0].containers[0].env")


class CloudRunOwnership(unittest.TestCase):
    def test_each_service_ignores_deploy_owned_fields(self):
        for area, expected_names in SERVICES.items():
            with self.subTest(area=area):
                module = ROOT / area / "infra/modules/environment"
                services = [
                    match.groups()
                    for path in sorted(module.glob("*.tf"))
                    for match in CLOUD_RUN_SERVICE.finditer(path.read_text())
                ]
                self.assertCountEqual([name for name, _ in services], expected_names)
                for name, body in services:
                    with self.subTest(service=name):
                        block = re.search(r"ignore_changes\s*=\s*\[(.*?)\n\s*\]", body, re.S)
                        self.assertIsNotNone(block, "service has no lifecycle ignore_changes")
                        ignored = re.sub(r"#.*", "", block.group(1))
                        fields = {field.strip().removesuffix(",") for field in ignored.splitlines()}
                        for field in OWNED_BY_DEPLOY:
                            self.assertIn(field, fields, f"{field} must be deploy-owned (ignore_changes)")
