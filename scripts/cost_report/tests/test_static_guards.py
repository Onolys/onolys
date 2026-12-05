"""Static guards: the script stays read-only and its config stays honest (PRD Read-only, Config drift)."""

import _paths  # noqa: F401

import ast
import re
import tomllib
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent  # scripts/cost_report
REPO = PKG.parent.parent

# Method names that are writes whatever the receiver is (no read-only meaning).
WRITE_METHODS = {
    "delete", "batch", "transaction", "run_transaction", "bulk_writer", "commit",
    "add_secret_version", "create_secret", "delete_secret", "destroy_secret_version",
    "insert_rows", "insert_rows_json", "load_table_from_file", "load_table_from_uri",
    "load_table_from_dataframe", "load_table_from_json", "create_table", "delete_table",
    "create_dataset", "delete_dataset", "update_table", "update_dataset", "copy_table",
    "post", "put", "patch", "write_text", "write_bytes", "unlink", "rmdir", "rmtree",
    "touch", "mkdir", "rename", "truncate",
}
# Ambiguous with dict/set methods: a write only on a Firestore-looking receiver.
AMBIGUOUS_METHODS = {"set", "update", "add", "create"}
FIRESTORE_RECEIVER = re.compile(r"(^|\.)(db|firestore\w*|doc\w*|ref|collection\w*|col|batch|txn|transaction)\b|\.document\(|\.collection\(", re.I)
# Uppercase DML verb opening a statement, or a lowercase/mixed DML phrase anywhere.
DML_SQL = re.compile(
    r"(?:^|;)\s*(INSERT|UPDATE|DELETE|MERGE|CREATE|DROP|ALTER|TRUNCATE)\s+\S"
    r"|\b(insert\s+into|delete\s+from|merge\s+into|drop\s+(?:table|schema|dataset)|create\s+(?:or\s+replace\s+)?(?:table|view|schema)"
    r"|alter\s+table|truncate\s+table|update\s+\S+\s+set)\b",
    re.I | re.M,
)
HTTP_WRITE_VERBS = {"POST", "PUT", "PATCH", "DELETE"}

# (file name, rule) pairs that are allowed. Keep minimal.
ALLOWLIST = {
    # render.write_csv: the only file write, to the user-chosen --csv path.
    ("render.py", "file-write"),
    # test_categories: writes a throwaway rules TOML inside tempfile.TemporaryDirectory.
    ("test_categories.py", "file-write"),
}


def _receiver(node: ast.expr) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover
        return ""


def scan_source(src: str, filename: str = "<src>") -> list[tuple[str, int, str]]:
    """Return [(rule, lineno, detail)] for write calls / DML SQL / HTTP write verbs in `src`."""
    base = Path(filename).name
    found: list[tuple[str, int, str]] = []
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute):
                name = fn.attr
                if name in WRITE_METHODS:
                    rule = "file-write" if name in {"write_text", "write_bytes"} else "write-call"
                    found.append((rule, node.lineno, name))
                elif name in AMBIGUOUS_METHODS and FIRESTORE_RECEIVER.search(_receiver(fn.value)):
                    found.append(("write-call", node.lineno, name))
                elif name == "open":  # Path.open(mode)
                    mode = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "mode"), None)
                    if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+"):
                        found.append(("file-write", node.lineno, "open"))
            elif isinstance(fn, ast.Name) and fn.id == "open":
                mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+"):
                    found.append(("file-write", node.lineno, "open"))
            for kw in node.keywords:
                if kw.arg == "method" and isinstance(kw.value, ast.Constant) and str(kw.value.value).upper() in HTTP_WRITE_VERBS:
                    found.append(("http-write", node.lineno, str(kw.value.value)))
                if kw.arg == "data" and _receiver(fn).endswith(("urlopen", "Request")):
                    found.append(("http-write", node.lineno, "data="))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
            m = DML_SQL.search(text)
            if m and (m.group(1) is None or m.group(1).isupper()):
                found.append(("dml-sql", node.lineno, m.group(0).strip()))
    return [f for f in found if (base, f[0]) not in ALLOWLIST]


def _source_files() -> list[Path]:
    files = [p for p in PKG.rglob("*.py") if "__pycache__" not in p.parts]
    return sorted(p for p in files if p.name != "test_static_guards.py")


class ReadOnlyGuard(unittest.TestCase):
    def test_no_write_calls_or_dml_in_scripts_or_tests(self):
        files = _source_files()
        self.assertGreater(len(files), 10)  # the scan really sees the package
        bad = []
        for p in files:
            for rule, line, detail in scan_source(p.read_text(encoding="utf-8"), p.name):
                bad.append(f"{p.relative_to(REPO)}:{line} {rule} {detail}")
        self.assertEqual(bad, [], "read-only violations:\n" + "\n".join(bad))

    def test_scanner_flags_injected_writes(self):
        cases = {
            "firestore set": "db.collection('x').document('y').set({'a': 1})",
            "firestore update": "doc_ref.update({'a': 1})",
            "firestore delete": "ref.delete()",
            "firestore batch": "batch = db.batch()",
            "transaction": "t = client.transaction()",
            "bq insert": "client.insert_rows_json(t, rows)",
            "bq load": "client.load_table_from_uri(u, t)",
            "secret add": "sm.add_secret_version(parent=p, payload=x)",
            "http post": "requests.post(url, json={})",
            "http put": "session.put(url)",
            "urllib method": "urllib.request.Request(u, method='POST')",
            "urllib data": "urllib.request.urlopen(u, data=b'x')",
            "file open w": "open('out.txt', 'w')",
            "file open a mode kw": "open('out.txt', mode='a')",
            "write_text": "Path('x').write_text('y')",
            "dml insert": "Q = 'INSERT INTO t (a) VALUES (1)'",
            "dml delete": "Q = 'DELETE FROM t WHERE a = 1'",
            "dml merge": "Q = 'MERGE t USING s ON x'",
            "dml create": "Q = 'CREATE TABLE t AS SELECT 1'",
            "dml drop": "Q = 'DROP TABLE t'",
        }
        for label, src in cases.items():
            with self.subTest(label):
                self.assertTrue(scan_source(src, "injected.py"), f"not flagged: {src}")

    def test_scanner_allows_reads_and_plain_python(self):
        ok = (
            "d = {}\nd.update({'a': 1})\ns = set()\ns.add(1)\n"
            "rows = client.query('SELECT a FROM t WHERE b = 1').result()\n"
            "f = open('in.toml', 'rb')\nrequests.get(u)\n"
            "msg = 'update the report and delete nothing'\nm2 = 'Update soon'\n"
        )
        self.assertEqual(scan_source(ok, "ok.py"), [])

    def test_allowlist_is_only_render_csv(self):
        self.assertEqual(ALLOWLIST, {("render.py", "file-write"), ("test_categories.py", "file-write")})
        # allowlisted only in render.py: the same write elsewhere still fails
        self.assertTrue(scan_source("open(p, 'w')", "other.py"))
        self.assertEqual(scan_source("open(p, 'w')", "render.py"), [])


def _defaults_from_api_config() -> dict[str, int]:
    path = REPO / "onolys/api/src/onolys_api/utils/config.py"
    return defaults_from_source(path.read_text(encoding="utf-8"))


def defaults_from_source(src: str) -> dict[str, int]:
    """Map field name -> int default for `name: int = Field(<default>, ...)` / `= <default>`."""
    out: dict[str, int] = {}
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            v = node.value
            if isinstance(v, ast.Call) and v.args:
                v = v.args[0]
            if isinstance(v, ast.Constant) and isinstance(v.value, int):
                out[node.target.id] = v.value
    return out


def cap_drift(design: dict, defaults: dict[str, int]) -> list[str]:
    errs = []
    for key in ("session_cap_month", "ai_cap_month"):
        want = defaults.get(key)
        got = design["caps"][key]["value"]
        if want is None:
            errs.append(f"{key}: not found in api config")
        elif got != want:
            errs.append(f"{key}: design.toml={got} api default={want}")
    return errs


def _tfvars_project(path: Path) -> str:
    m = re.search(r'^project\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8"), re.M)
    assert m, f"no project in {path}"
    return m.group(1)


def project_drift(cfg: dict, tfvars: dict[str, str]) -> list[str]:
    return [f"{env}: config.toml={cfg[env]['gcp_project']} tfvars={proj}"
            for env, proj in tfvars.items() if cfg[env]["gcp_project"] != proj]


class ConfigDrift(unittest.TestCase):
    def test_caps_match_api_defaults(self):
        design = tomllib.loads((PKG / "design.toml").read_text(encoding="utf-8"))
        self.assertEqual(cap_drift(design, _defaults_from_api_config()), [])

    def test_cap_drift_detected(self):
        design = tomllib.loads((PKG / "design.toml").read_text(encoding="utf-8"))
        real = _defaults_from_api_config()
        self.assertEqual(real["session_cap_month"], 10)
        self.assertEqual(real["ai_cap_month"], 5)
        design["caps"]["session_cap_month"]["value"] = 11
        self.assertEqual(len(cap_drift(design, real)), 1)
        fake_src = "class S:\n    session_cap_month: int = Field(99, ge=0)\n    ai_cap_month: int = Field(5, ge=0)\n"
        design2 = tomllib.loads((PKG / "design.toml").read_text(encoding="utf-8"))
        self.assertEqual(len(cap_drift(design2, defaults_from_source(fake_src))), 1)

    def _tfvars(self) -> dict[str, str]:
        return {
            "prod": _tfvars_project(REPO / "onolys/infra/prod/terraform.tfvars"),
            "staging": _tfvars_project(REPO / "onolys/infra/staging/terraform.tfvars"),
            "eval": _tfvars_project(REPO / "eval/infra/eval/terraform.tfvars"),
        }

    def test_env_projects_match_tfvars(self):
        cfg = tomllib.loads((PKG / "config.toml").read_text(encoding="utf-8"))["envs"]
        self.assertEqual(project_drift(cfg, self._tfvars()), [])

    def test_project_drift_detected(self):
        cfg = tomllib.loads((PKG / "config.toml").read_text(encoding="utf-8"))["envs"]
        cfg["staging"]["gcp_project"] = "onolys-stagin"
        self.assertEqual(len(project_drift(cfg, self._tfvars())), 1)


if __name__ == "__main__":
    unittest.main()
