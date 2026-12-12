"""Check the links between shipped YAML files and their Python loaders."""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ENGINE = "onolys_engine"
API = "onolys_api"
EVAL = "onolys_eval_backend"
PACKAGES = {
    ENGINE: ROOT / "onolys/engine/src",
    API: ROOT / "onolys/api/src",
    EVAL: ROOT / "eval/backend/src",
}
ENGINE_CONFIG = PACKAGES[ENGINE] / ENGINE / "config"
INFRA = ROOT / "onolys/infra"
EVAL_REPORTS = PACKAGES[EVAL] / EVAL / "reports"
IMPLEMENTATION = f"{ENGINE}.implementation"
ROUTE_FILES = ("routes-base.yaml", "prod/routes.yaml", "staging/routes.yaml")

# Each entry identifies the files, loader and receiving type. The engine scan below
# checks every shipped engine YAML. The infra and eval scopes are explicit.
LOADER_DOCS = (
    (
        ENGINE_CONFIG,
        "contracts/allowed_pipelines.yaml",
        f"{IMPLEMENTATION}.core.allowed_pipelines:load_allowed_pipelines",
        "AllowedPipeline",
    ),
    (
        ENGINE_CONFIG,
        "evaluations/*/pipeline.yaml",
        f"{IMPLEMENTATION}.core.loader:load_pipeline",
        "Pipeline",
    ),
    (
        ENGINE_CONFIG,
        "pipelines/*/pipeline.yaml",
        f"{IMPLEMENTATION}.core.loader:load_pipeline",
        "Pipeline",
    ),
    (
        ENGINE_CONFIG,
        "protocols/*/protocol.yaml",
        f"{IMPLEMENTATION}.core.protocol:load_protocol",
        "ProtocolInfo",
    ),
    (
        ENGINE_CONFIG,
        "shared/input_checks.yaml",
        f"{IMPLEMENTATION}.core.loader:_entries",
        "StepCall",
    ),
    (
        ENGINE_CONFIG,
        "shared/report.yaml",
        f"{IMPLEMENTATION}.report.config:load_report_config",
        "ReportConfig",
    ),
    (INFRA, "models.yaml", f"{IMPLEMENTATION}.llm.models:load_models", "Model"),
    (
        INFRA,
        "prices.yaml",
        f"{IMPLEMENTATION}.llm.prices:PriceBook.from_yaml",
        "PriceBook",
    ),
    *(
        (INFRA, name, f"{IMPLEMENTATION}.llm.routes:load_registry", "RouteRegistry")
        for name in ROUTE_FILES
    ),
    (
        INFRA,
        "stt_providers.yaml",
        f"{API}.external.stt.providers:load_stt_config",
        "dict",
    ),
    (INFRA, "voice_providers.yaml", f"{API}.external.voice.provider:load_voice_config", "dict"),
    (EVAL_REPORTS, "miti.yaml", f"{EVAL}.reports:load_reports", "ReportFile"),
)


class ConfigLoaderDocsTest(unittest.TestCase):
    def test_shipped_yaml_names_its_loader_and_receiving_type(self):
        covered = set()
        for directory, pattern, loader, receiving_type in LOADER_DOCS:
            paths = sorted(directory.glob(pattern))
            self.assertTrue(
                paths, f"{directory.relative_to(ROOT)}/{pattern} matched no files"
            )
            for path in paths:
                covered.add(path)
                with self.subTest(file=str(path.relative_to(ROOT))):
                    with path.open(encoding="utf-8") as source:
                        first_line = source.readline().rstrip("\n")
                    self.assertEqual(
                        first_line, f"# Loaded by {loader} -> {receiving_type}"
                    )
        self.assertEqual(
            {
                path
                for pattern in ("*.yaml", "*.yml")
                for path in ENGINE_CONFIG.rglob(pattern)
            },
            {path for path in covered if path.is_relative_to(ENGINE_CONFIG)},
        )

    def test_loader_docstring_names_its_shipped_yaml(self):
        for directory, pattern, loader, receiving_type in LOADER_DOCS:
            with self.subTest(loader=loader, file=pattern):
                module_name, _, qualname = loader.partition(":")
                parts = module_name.split(".")
                path = PACKAGES[parts[0]].joinpath(*parts).with_suffix(".py")
                module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

                names = {
                    node.name for node in module.body if isinstance(node, ast.ClassDef)
                }
                names.update(
                    alias.asname or alias.name
                    for node in module.body
                    if isinstance(node, ast.ImportFrom)
                    for alias in node.names
                )
                self.assertIn(receiving_type, names | {"dict"})

                node = module
                for part in qualname.split("."):
                    node = next(
                        (
                            child
                            for child in node.body
                            if isinstance(child, (ast.ClassDef, ast.FunctionDef))
                            and child.name == part
                        ),
                        None,
                    )
                    self.assertIsNotNone(node, f"{loader} does not exist")
                self.assertIsInstance(node, ast.FunctionDef)
                expected = pattern if directory == INFRA else Path(pattern).name
                self.assertIn(f"`{expected}`", ast.get_docstring(node) or "")
