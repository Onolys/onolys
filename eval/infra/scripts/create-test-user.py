#!/usr/bin/env python3
"""Create (or update) a pre-verified eval user. Entry point of onolys/infra/scripts/create-test-user.py restricted to onolys-eval.

Usage (same options as the shared CLI): python3 eval/infra/scripts/create-test-user.py --email a@b.co
Any project other than onolys-eval exits 2.
"""
import importlib.util
import pathlib
import sys

EVAL_PROJECTS = {"onolys-eval"}
SHARED = pathlib.Path(__file__).resolve().parents[3] / "onolys" / "infra" / "scripts" / "create-test-user.py"


def load_shared():
    spec = importlib.util.spec_from_file_location("create_test_user", SHARED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None, **kwargs):
    return load_shared().main(argv, allowed_projects=EVAL_PROJECTS, **kwargs)


if __name__ == "__main__":
    sys.exit(main())
