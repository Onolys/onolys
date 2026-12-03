"""The eval image must carry no product web or docs content."""
import importlib.util
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "check_image_scope.py"
_spec = importlib.util.spec_from_file_location("check_image_scope", SCRIPT)
scope = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scope)

CLEAN = [
    "/app/config/models.yaml",
    "/app/config/routes-base.yaml",
    "/app/config/staging/routes.yaml",
    "/app/config/prod/routes.yaml",
    "/app/config/stt_providers.yaml",
    "/opt/venv/lib/python3.12/site-packages/onolys_eval/__init__.py",
    "/opt/venv/lib/python3.12/site-packages/onolys_engine/config/evaluations/miti/pipeline.yaml",
    "/opt/venv/lib/python3.12/site-packages/onolys_engine/implementation/core/engine.py",
    # Third-party packages may ship their own docs/web folders; only our trees are checked.
    "/opt/venv/lib/python3.12/site-packages/numpy/doc/index.txt",
    "/opt/venv/lib/python3.12/site-packages/fastapi/docs/readme.md",
]


def test_clean_image_passes():
    assert scope.violations(CLEAN) == []


def test_product_web_is_rejected():
    assert scope.violations(CLEAN + ["/app/onolys/web/package.json"]) == ["/app/onolys/web/package.json"]


def test_eval_web_is_rejected():
    assert scope.violations(CLEAN + ["/src/eval/web/index.html"])


def test_repo_docs_are_rejected():
    bad = ["/docs/mission.md", "/app/docs/architecture.md", "/src/docs/rules/coding-rules.md"]
    assert scope.violations(CLEAN + bad) == bad


def test_docs_inside_our_packages_are_rejected():
    bad = "/opt/venv/lib/python3.12/site-packages/onolys_eval_backend/docs/notes.md"
    assert scope.violations(CLEAN + [bad]) == [bad]


def test_dataset_prep_tools_are_rejected():
    base = "/opt/venv/lib/python3.12/site-packages/onolys_eval/"
    bad = [base + name for name in ("convert/pdf.py", "fetch.py", "upload.py", "cli.py", "__main__.py")]
    assert scope.violations(CLEAN + bad) == bad


def test_cli_checks_a_path_listing_on_stdin():
    clean = subprocess.run([sys.executable, SCRIPT, "--paths", "-"], check=False, input="\n".join(CLEAN), text=True, capture_output=True)
    assert clean.returncode == 0, clean.stderr
    bad = subprocess.run([sys.executable, SCRIPT, "--paths", "-"], check=False, input="\n".join(CLEAN + ["/app/onolys/web/x"]), text=True, capture_output=True)
    assert bad.returncode == 1
    assert "/app/onolys/web/x" in bad.stderr
