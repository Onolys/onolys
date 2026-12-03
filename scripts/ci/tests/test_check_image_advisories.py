import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.ci.check_image_advisories import main


class ImageAdvisoryTests(unittest.TestCase):
    def test_accepts_debian_and_venv_packages_without_ffmpeg(self):
        report = {
            "results": [
                {
                    "source": {"path": "/var/lib/dpkg/status"},
                    "packages": [
                        {"package": {"ecosystem": "Debian:12", "name": "bash", "version": "5.2.15"}}
                    ],
                },
                {
                    "source": {"path": "/opt/venv/lib/python3.12/site-packages/fastapi-0.115.0.dist-info/METADATA"},
                    "packages": [
                        {"package": {"ecosystem": "PyPI", "name": "fastapi", "version": "0.115.0"}}
                    ],
                },
            ]
        }

        with TemporaryDirectory() as directory:
            report_dir = Path(directory)
            (report_dir / "osv.json").write_text(json.dumps(report))
            self.assertEqual(main(report_dir), 0)
