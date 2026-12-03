"""Tests for last_green.resolve_base (the GitHub API call is mocked). Run:
python3 -m unittest discover -s scripts/ci/tests -p 'test_last_green.py'
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location("last_green", Path(__file__).parent.parent / "last_green.py")
lg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lg)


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

    def resolve(self, green="", override="", head=None, api=None):
        fake = api or mock.Mock(return_value=green)
        out = lg.resolve_base(str(self.repo), head or self.c[2], "prod-ci.yml", override=override,
                              event="push", fetch=False, api=fake)
        return out, fake

    def test_last_green_ancestor_is_base(self):
        (base, reason), api = self.resolve(green=self.c[0])
        self.assertEqual(base, self.c[0])
        self.assertIn(self.c[0][:7], reason)
        api.assert_called_once_with("prod-ci.yml", "push")

    def test_override_wins_and_skips_api(self):
        (base, _), api = self.resolve(green=self.c[0], override=self.c[1])
        self.assertEqual(base, self.c[1])
        api.assert_not_called()

    def test_short_override_expands_to_full_sha(self):
        (base, _), _ = self.resolve(override=self.c[1][:8])
        self.assertEqual(base, self.c[1])

    def test_no_green_run_fails_open(self):
        (base, reason), _ = self.resolve(green="")
        self.assertEqual(base, "")
        self.assertIn("no green run", reason)

    def test_api_error_fails_open(self):
        (base, reason), _ = self.resolve(api=mock.Mock(side_effect=RuntimeError("boom")))
        self.assertEqual(base, "")
        self.assertIn("could not read", reason)

    def test_malformed_api_sha_fails_open(self):
        (base, _), _ = self.resolve(green="not-a-sha")
        self.assertEqual(base, "")

    def test_hostile_override_fails_open_and_is_not_echoed(self):
        evil = "abc1234\nmalicious=1"
        (base, reason), _ = self.resolve(override=evil)
        self.assertEqual(base, "")
        self.assertNotIn("malicious", reason)
        self.assertNotIn("\n", reason)

    def test_unknown_commit_fails_open(self):
        (base, reason), _ = self.resolve(green="a" * 40)
        self.assertEqual(base, "")
        self.assertIn("not readable", reason)

    def test_non_ancestor_fails_open(self):
        (base, reason), _ = self.resolve(green=self.side)
        self.assertEqual(base, "")
        self.assertIn("not an ancestor", reason)

    def test_base_equal_head_fails_open(self):
        (base, reason), _ = self.resolve(green=self.c[2])
        self.assertEqual(base, "")
        self.assertIn("equals head", reason)

    def test_bad_head_fails_open(self):
        (base, _), _ = self.resolve(green=self.c[0], head="zz")
        self.assertEqual(base, "")

    def test_shallow_clone_fails_open(self):
        # Why CI checks out with fetch-depth 0 on push: in a depth-1 clone the last green commit is missing, so the
        # ancestor check cannot run and every push degrades to "all jobs on".
        shallow = Path(self._tmp.name) / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{self.repo}", str(shallow)], check=True,
                       capture_output=True)
        out = lg.resolve_base(str(shallow), self.c[2], "prod-ci.yml", event="push", fetch=False,
                              api=mock.Mock(return_value=self.c[0]))
        self.assertEqual(out[0], "")
        self.assertIn("not readable", out[1])

    def test_bad_workflow_name_rejected(self):
        with self.assertRaises(ValueError):
            lg.gh_last_green("../x", "", repo="o/r")


class GhLastGreen(unittest.TestCase):
    def run_with(self, payload, event=""):
        proc = subprocess.CompletedProcess([], 0, stdout=json.dumps(payload), stderr="")
        with mock.patch.object(lg.subprocess, "run", return_value=proc) as run:
            sha = lg.gh_last_green("eval-ci.yml", event, repo="o/r")
        return sha, run.call_args.args[0]

    def test_returns_newest_successful_head_sha(self):
        sha, cmd = self.run_with({"workflow_runs": [{"head_sha": "b" * 40}]}, event="push")
        self.assertEqual(sha, "b" * 40)
        self.assertEqual(cmd[:2], ["gh", "api"])
        self.assertIn("repos/o/r/actions/workflows/eval-ci.yml/runs?", cmd[2])
        for part in ("branch=main", "status=success", "per_page=1", "event=push"):
            self.assertIn(part, cmd[2])

    def test_no_runs_is_empty(self):
        sha, _ = self.run_with({"workflow_runs": []})
        self.assertEqual(sha, "")


if __name__ == "__main__":
    unittest.main()
