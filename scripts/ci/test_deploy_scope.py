"""Tests for deploy_scope.resolve_base. Run:
python3 -m unittest discover -s scripts/ci -p 'test_deploy_scope.py'
"""
from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("deploy_scope", Path(__file__).with_name("deploy_scope.py"))
scope = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scope)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


class ResolveBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.c = []
        for i in range(3):
            (self.repo / f"f{i}").write_text(str(i))
            git(self.repo, "add", ".")
            git(self.repo, "commit", "-q", "-m", f"c{i}")
            self.c.append(git(self.repo, "rev-parse", "HEAD"))
        # side branch commit that is NOT an ancestor of main's head
        git(self.repo, "checkout", "-q", "-b", "side", self.c[0])
        (self.repo / "side").write_text("x")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "side")
        self.side = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")

    def tearDown(self):
        self._tmp.cleanup()

    def resolve(self, candidates, override=""):
        return scope.resolve_base(str(self.repo), self.c[2], candidates, override, fetch=False)

    def test_single_ancestor_is_base(self):
        base, reason = self.resolve([self.c[0]])
        self.assertEqual(base, self.c[0])
        self.assertTrue(reason)

    def test_oldest_of_several_is_base(self):
        base, _ = self.resolve([self.c[1], self.c[0], self.c[1]])
        self.assertEqual(base, self.c[0])

    def test_override_wins_over_candidates(self):
        base, _ = self.resolve([self.c[0]], override=self.c[1])
        self.assertEqual(base, self.c[1])

    def test_no_candidates_fails_open(self):
        base, reason = self.resolve([])
        self.assertEqual(base, "")
        self.assertIn("deploy", reason)

    def test_malformed_sha_fails_open(self):
        base, reason = self.resolve(["not-a-sha"])
        self.assertEqual(base, "")
        self.assertIn("not a full commit sha", reason)

    def test_unknown_commit_fails_open(self):
        base, reason = self.resolve(["a" * 40])
        self.assertEqual(base, "")
        self.assertIn("not readable", reason)

    def test_non_ancestor_fails_open(self):
        base, reason = self.resolve([self.side])
        self.assertEqual(base, "")
        self.assertIn("not an ancestor", reason)

    def test_base_equal_head_redeploys(self):
        base, reason = self.resolve([self.c[2]])
        self.assertEqual(base, "")
        self.assertIn("equals head", reason)


if __name__ == "__main__":
    unittest.main()
