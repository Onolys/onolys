"""Tests for check_import_direction (product must never reference eval). Run:
python3 -m unittest discover -s scripts/ci/tests -p 'test_check_import_direction.py'
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "check_import_direction", Path(__file__).parent.parent / "check_import_direction.py")
guard = importlib.util.module_from_spec(_spec)
sys.modules["check_import_direction"] = guard
_spec.loader.exec_module(guard)

REPO_ROOT = Path(__file__).resolve().parents[3]


def make_tree(files: dict[str, str]) -> Path:
    """A minimal repo: eval packages named like the real ones plus the given files."""
    tmp = Path(tempfile.mkdtemp())
    base = {
        "eval/core/pyproject.toml": '[project]\nname = "onolys-eval"\n',
        "eval/core/src/onolys_eval/__init__.py": "",
        "eval/backend/pyproject.toml": '[project]\nname = "onolys-eval-backend"\n',
        "eval/backend/src/onolys_eval_backend/__init__.py": "",
    }
    for rel, text in {**base, **files}.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp


class Violating(unittest.TestCase):
    def assertViolation(self, files: dict[str, str], needle: str) -> None:
        found = guard.check(make_tree(files))
        self.assertTrue(any(needle in v for v in found), found)

    def test_api_imports_eval_package(self):
        self.assertViolation({"onolys/api/src/onolys_api/a.py": "import onolys_eval\n"}, "a.py")

    def test_api_from_import_of_eval_submodule(self):
        self.assertViolation({"onolys/api/src/onolys_api/a.py": "from onolys_eval.cli import main\n"}, "onolys_eval")

    def test_api_test_importing_eval_backend(self):
        self.assertViolation({"onolys/api/tests/test_a.py": "import onolys_eval_backend.app as app\n"}, "test_a.py")

    def test_relative_ts_import_into_eval(self):
        self.assertViolation(
            {"onolys/web/src/a.ts": 'import { x } from "../../../eval/web/src/x";\n'}, "a.ts")

    def test_ts_dynamic_import_and_require_and_export_from(self):
        for line in ('const m = await import("../../../eval/web/m");\n',
                     'const m = require("../../../eval/web/m");\n',
                     'export * from "../../../eval/web/m";\n'):
            with self.subTest(line=line):
                self.assertViolation({"onolys/web/src/a.tsx": line}, "a.tsx")

    def test_ts_eval_scope_specifier(self):
        self.assertViolation({"onolys/web/src/a.ts": "import x from '@eval/web';\n"}, "@eval")

    def test_vite_alias_into_eval(self):
        self.assertViolation(
            {"onolys/web/vite.config.ts": 'export default { resolve: { alias: { "@e": path.resolve(__dirname, "../../eval/web/src") } } };\n'},
            "vite.config.ts")

    def test_tsconfig_paths_into_eval(self):
        self.assertViolation(
            {"onolys/web/tsconfig.json": '{ // c\n "compilerOptions": { "paths": { "@e/*": ["../../eval/web/src/*"] } } }\n'},
            "tsconfig.json")

    def test_dockerfile_copy_eval_source(self):
        self.assertViolation({"onolys/api/Dockerfile": "FROM x\nCOPY eval eval\n"}, "Dockerfile")

    def test_dockerfile_copy_eval_subdir_with_flags(self):
        self.assertViolation({"onolys/api/Dockerfile": "COPY --chown=1:1 eval/core/src /app/src\n"}, "Dockerfile")

    def test_dockerfile_copy_from_prefix_variants(self):
        self.assertViolation({"onolys/api/Dockerfile": "ADD ./eval/backend /app\n"}, "Dockerfile")

    def test_python_string_path_into_eval(self):
        for lit in ('REPO / "eval/backend/Dockerfile"', "open('eval/core/src/x.py')", '"../../eval/web"'):
            with self.subTest(lit=lit):
                self.assertViolation({"onolys/api/tests/test_a.py": f"X = {lit}\n"}, "test_a.py")

    def test_ts_string_path_into_eval(self):
        self.assertViolation({"onolys/web/src/a.test.ts": 'const p = "eval/web/src/x";\n'}, "a.test.ts")

    def test_pyproject_depends_on_eval_member(self):
        self.assertViolation(
            {"onolys/api/pyproject.toml": '[project]\nname = "onolys-api"\ndependencies = ["onolys-eval>=0.1", "x"]\n'},
            "onolys-eval")

    def test_pyproject_workspace_source_on_eval_member(self):
        self.assertViolation(
            {"onolys/api/pyproject.toml":
             '[project]\nname = "onolys-api"\n[tool.uv.sources]\nonolys-eval-backend = { workspace = true }\n'},
            "onolys-eval-backend")

    def test_pyproject_dependency_group_on_eval_member(self):
        self.assertViolation(
            {"onolys/api/pyproject.toml":
             '[project]\nname = "onolys-api"\n[dependency-groups]\ndev = ["Onolys_Eval[convert]"]\n'},
            "dependency")


class Clean(unittest.TestCase):
    def assertClean(self, files: dict[str, str]) -> None:
        self.assertEqual(guard.check(make_tree(files)), [])

    def test_no_onolys_files(self):
        self.assertClean({})

    def test_python_that_only_looks_similar(self):
        self.assertClean({"onolys/api/src/onolys_api/a.py": "import onolys_engine\nfrom onolys_api import evaluation\nimport evaluate\n"})

    def test_ts_relative_inside_web_and_evaluation_names(self):
        self.assertClean({
            "onolys/web/src/a.ts": 'import { x } from "./evaluation/x";\nimport y from "../eval-utils";\nimport z from "@evaluation/z";\n',
            "onolys/web/src/b.ts": 'const o = { eval: { day: 1 } };\nconst s = "../../eval";\n',
        })

    def test_string_literals_that_only_mention_eval(self):
        self.assertClean({
            "onolys/api/src/onolys_api/a.py": 'A = "retrieval/x"\nB = "evaluation/y"\nC = "eval"\nD = "the eval/ tree"\nE = "x/eval/y"\n',
            "onolys/web/src/a.ts": 'const p = "model/eval-utils/x";\n',
        })

    def test_vite_config_without_eval(self):
        self.assertClean({"onolys/web/vite.config.ts": 'export default { resolve: { alias: { "@": "/src" } } };\n'})

    def test_dockerfile_workspace_manifests_only(self):
        self.assertClean({"onolys/api/Dockerfile":
                          "COPY eval/core/pyproject.toml eval/core/pyproject.toml\n"
                          "COPY eval/backend/pyproject.toml eval/backend/pyproject.toml\n"
                          "COPY onolys/engine onolys/engine\nCOPY --from=build /opt/venv /opt/venv\n"})

    def test_pyproject_unrelated_dependency(self):
        self.assertClean({"onolys/api/pyproject.toml":
                          '[project]\nname = "onolys-api"\ndependencies = ["onolys-engine", "onolys-evaluation-x"]\n'})

    def test_eval_may_use_onolys_and_is_not_scanned(self):
        self.assertClean({
            "eval/backend/src/onolys_eval_backend/a.py": "import onolys_api\nimport onolys_engine\n",
            "eval/web/src/a.ts": 'import x from "../../../onolys/web/src/x";\n',
            "eval/backend/Dockerfile": "COPY onolys/api onolys/api\nCOPY eval eval\n",
        })

    def test_node_modules_and_dist_skipped(self):
        self.assertClean({
            "onolys/web/node_modules/p/i.js": 'require("../../../../../eval/x");\n',
            "onolys/web/dist/a.js": 'import "../../../eval/x";\n',
        })


class CommandLine(unittest.TestCase):
    def test_main_exit_codes(self):
        bad = make_tree({"onolys/api/src/a.py": "import onolys_eval\n"})
        self.assertEqual(guard.main([str(bad)]), 1)
        self.assertEqual(guard.main([str(make_tree({}))]), 0)


class RealTree(unittest.TestCase):
    def test_repo_tree_has_no_product_to_eval_references(self):
        self.assertEqual(guard.check(REPO_ROOT), [])


if __name__ == "__main__":
    unittest.main()
