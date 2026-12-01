#!/usr/bin/env python3
"""Fail if anything under onolys/ imports, copies or depends on eval/ (product never references eval).

Eval may use onolys (engine, api leaves, web, infra config); the reverse is forbidden. Checks:
- Python (ast): `import` / `from` of an eval package (names read from eval/*/pyproject.toml and eval/*/src/*).
- TS/JS under onolys/web: import/export-from/import()/require() specifiers into eval/ or `@eval`, and
  tsconfig*/vite.config* string literals (aliases) resolving into eval/.
- String literals (Python via ast, TS/JS) that are a path into the eval tree: starting with `eval/<name>`
  after optional `./` or `../` segments (e.g. REPO / "eval/backend/Dockerfile"). Prose mentioning eval is fine.
- Dockerfiles: COPY/ADD of eval/ paths. Only `eval/<member>/pyproject.toml` is allowed: uv needs every
  workspace member's manifest to resolve the lock, and no eval code is copied.
- pyproject.toml: dependencies, optional deps, dependency groups, uv sources naming an eval package.

Usage: check_import_direction.py [ROOT]   (default: repo root). Stdlib only.
"""
from __future__ import annotations

import ast
import fnmatch
import os
import posixpath
import re
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {"node_modules", "dist", ".venv", "__pycache__", ".git"}
TS_SUFFIXES = {".ts", ".tsx", ".js", ".mjs", ".cjs"}
SPECIFIER = re.compile(
    r"""\bfrom\s*['"]([^'"\n]+)['"]|\bimport\s*\(?\s*['"]([^'"\n]+)['"]|\brequire\(\s*['"]([^'"\n]+)['"]""")
STRING_LITERAL = re.compile(r""""([^"\n]*)"|'([^'\n]*)'""")
TS_STRING_LITERAL = re.compile(r""""([^"\n]*)"|'([^'\n]*)'|`([^`\n]*)`""")
EVAL_PATH_LITERAL = re.compile(r"(?:\.{1,2}/)*eval/[\w.@-]+")
ALLOWED_DOCKER_COPY = "eval/*/pyproject.toml"


def _norm_dist(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def eval_packages(root: Path) -> tuple[set[str], set[str]]:
    """(distribution names, importable top-level module names) of every eval member."""
    dists: set[str] = set()
    modules: set[str] = set()
    for manifest in sorted((root / "eval").glob("*/pyproject.toml")):
        name = tomllib.loads(manifest.read_text()).get("project", {}).get("name")
        if name:
            dists.add(_norm_dist(name))
            modules.add(_norm_dist(name).replace("-", "_"))
        modules.update(p.name for p in (manifest.parent / "src").glob("*") if p.is_dir())
    return dists, modules


def walk(base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def into_eval(specifier: str, file: Path, root: Path) -> bool:
    if specifier == "@eval" or specifier.startswith("@eval/"):
        return True
    if not specifier.startswith("."):
        return False
    rel = posixpath.normpath(posixpath.join(file.parent.relative_to(root).as_posix(), specifier))
    return rel == "eval" or rel.startswith("eval/")


def check_python(file: Path, root: Path, modules: set[str]) -> list[str]:
    rel = file.relative_to(root)
    try:
        tree = ast.parse(file.read_text(), filename=str(file))
    except SyntaxError as e:
        return [f"{rel}: cannot parse ({e.msg}); guard fails closed"]
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and EVAL_PATH_LITERAL.match(node.value):
            out.append(f"{rel}:{node.lineno}: string path '{node.value}' points into eval/")
            continue
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        out += [f"{rel}:{node.lineno}: imports eval package '{n.split('.')[0]}'"
                for n in names if n.split(".")[0] in modules]
    return out


def check_ts(file: Path, root: Path) -> list[str]:
    rel = file.relative_to(root)
    out = []
    for lineno, line in enumerate(file.read_text().splitlines(), 1):
        for m in SPECIFIER.finditer(line):
            spec = next(g for g in m.groups() if g)
            if into_eval(spec, file, root):
                out.append(f"{rel}:{lineno}: import of '{spec}' reaches into eval/")
        for m in TS_STRING_LITERAL.finditer(line):
            lit = next((g for g in m.groups() if g), "")
            if EVAL_PATH_LITERAL.match(lit) and not into_eval(lit, file, root):
                out.append(f"{rel}:{lineno}: string path '{lit}' points into eval/")
    return out


def check_alias_config(file: Path, root: Path) -> list[str]:
    rel = file.relative_to(root)
    out = []
    for lineno, line in enumerate(file.read_text().splitlines(), 1):
        for m in STRING_LITERAL.finditer(line):
            lit = m.group(1) or m.group(2) or ""
            if "eval" not in lit:
                continue
            if into_eval(lit, file, root) or into_eval("./" + lit, file, root) \
                    or posixpath.normpath(lit).split("/")[0] == "eval":
                out.append(f"{rel}:{lineno}: alias/path '{lit}' points into eval/")
    return out


def check_dockerfile(file: Path, root: Path) -> list[str]:
    rel = file.relative_to(root)
    text = re.sub(r"\\\s*\n", " ", file.read_text())
    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        tokens = line.split()
        if len(tokens) < 3 or tokens[0].upper() not in ("COPY", "ADD"):
            continue
        flags = [t for t in tokens[1:] if t.startswith("--")]
        if any(f.startswith("--from=") for f in flags):
            continue
        for src in [t for t in tokens[1:-1] if not t.startswith("--")]:
            src = posixpath.normpath(src)
            if (src == "eval" or src.startswith("eval/")) and not fnmatch.fnmatchcase(src, ALLOWED_DOCKER_COPY):
                out.append(f"{rel}:{lineno}: {tokens[0]} of '{src}' copies eval/ into a product image")
    return out


def check_pyproject(file: Path, root: Path, dists: set[str]) -> list[str]:
    rel = file.relative_to(root)
    data = tomllib.loads(file.read_text())
    requirements = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("project", {}).get("optional-dependencies", {}).values():
        requirements += group
    for group in data.get("dependency-groups", {}).values():
        requirements += [r for r in group if isinstance(r, str)]
    names = [m.group(1) for r in requirements if (m := re.match(r"\s*([A-Za-z0-9._-]+)", r))]
    names += list(data.get("tool", {}).get("uv", {}).get("sources", {}))
    return [f"{rel}: dependency on eval package '{n}'" for n in names if _norm_dist(n) in dists]


def check(root: Path) -> list[str]:
    root = root.resolve()
    dists, modules = eval_packages(root)
    out: list[str] = []
    product = root / "onolys"
    if not product.is_dir():
        return out
    for file in walk(product):
        name = file.name
        rel = file.relative_to(product).parts
        if file.suffix == ".py":
            out += check_python(file, root, modules)
        elif file.suffix in TS_SUFFIXES and rel[0] == "web":
            out += check_ts(file, root)
            if re.match(r"vite\.config\.", name):
                out += check_alias_config(file, root)
        elif re.match(r"tsconfig.*\.json$", name) and rel[0] == "web":
            out += check_alias_config(file, root)
        elif name.startswith("Dockerfile") and not name.endswith(".dockerignore"):
            out += check_dockerfile(file, root)
        elif name == "pyproject.toml":
            out += check_pyproject(file, root, dists)
    return out


def main(argv: list[str]) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parents[2]
    violations = check(root)
    for v in violations:
        print(f"::error::{v}")
    if violations:
        print(f"{len(violations)} product -> eval reference(s): onolys/ must never import, copy or depend on eval/.")
    else:
        print("ok: onolys/ does not reference eval/")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
