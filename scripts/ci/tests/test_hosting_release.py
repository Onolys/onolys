import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from scripts.ci.hosting_release import (
    current_preview_pr,
    extract_dist,
    find_preview_artifact,
    prepare_hosting,
    require_protected_environment,
    validate_target,
    verify_artifact,
)


class EvalWorkflowTests(unittest.TestCase):
    def test_preview_artifact_uses_the_required_result_despite_skipped_optional_jobs(self):
        workflow = Path(__file__).resolve().parents[3] / ".github/workflows/eval-ci.yml"
        artifact = workflow.read_text().split("\n  eval-preview-artifact:\n", 1)[1]
        condition = artifact.split("    if: >-\n", 1)[1].split("\n    runs-on:", 1)[0]
        clauses = " ".join(condition.split()).split(" && ")

        self.assertCountEqual(clauses, [
            "!cancelled()",
            "needs.changes.result == 'success'",
            "needs.eval-required.result == 'success'",
            "github.event_name == 'pull_request'",
            "github.event.pull_request.base.ref == 'main'",
            "github.event.pull_request.head.repo.id == github.event.repository.id",
            "needs.changes.outputs.eval-preview == 'true'",
        ])

    def test_sparse_preflight_and_full_release_checkout_use_separate_paths(self):
        workflow = Path(__file__).resolve().parents[3] / ".github/workflows/eval-deploy.yml"
        build = workflow.read_text().split("\n  build:\n", 1)[1].split("\n  deploy-worker:\n", 1)[0]
        _, preflight, release = build.split("      - uses: actions/checkout@")

        self.assertIn("sparse-checkout: scripts/ci/hosting_release.py", preflight)
        self.assertIn("path: hosting-preflight", preflight)
        self.assertIn("python3 -I hosting-preflight/scripts/ci/hosting_release.py preflight", preflight)
        self.assertNotIn("path: hosting-preflight", release)
        self.assertNotIn("sparse-checkout:", release)

    def test_preview_publish_logs_only_a_bounded_error_when_firebase_fails(self):
        workflow = Path(__file__).resolve().parents[3] / ".github/workflows/_deploy-preview.yml"
        publish = workflow.read_text().split("      - id: deploy\n", 1)[1].split("      - name:", 1)[0]
        script = textwrap.dedent(publish.split("        run: |\n", 1)[1])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            hosting = root / "hosting"
            hosting.mkdir()
            cli = root / "firebase-cli/node_modules/.bin/firebase"
            cli.parent.mkdir(parents=True)
            cli.write_text('#!/bin/sh\nprintf "%s" "$FIREBASE_TEST_OUTPUT"\nexit 1\n')
            cli.chmod(0o700)
            error = "Permission denied\n::warning:: ##[warning] see https://example.test/?token=private " + "x" * 420
            for output, expected in (
                (json.dumps({"error": error, "debug": "raw debug output"}), "Permission denied ::warning:: # #[warning] see [URL] " + "x" * 420),
                ("invalid JSON", "Firebase CLI returned no error details"),
            ):
                with self.subTest(output=output[:30]):
                    result = subprocess.run(
                        ["bash", "-eo", "pipefail", "-c", script], cwd=hosting, capture_output=True, text=True,
                        env={**os.environ, "PREVIEW_PR": "235", "HOSTING_PROJECT": "onolys-eval",
                             "RUNNER_TEMP": directory, "FIREBASE_TEST_OUTPUT": output},
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, f"Firebase preview deployment failed: {expected[:400]}\n")


class HostingArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "artifact.zip"
        self.dist = self.root / "dist"

    def make_zip(self, extra=None):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr("index.html", "Test SPA")
            archive.writestr("assets/", "")
            archive.writestr("assets/app-ABC123.js", "Static JavaScript")
            if extra:
                archive.writestr(*extra)
        self.archive.write_bytes(buf.getvalue())
        return hashlib.sha256(buf.getvalue()).hexdigest()

    def test_extracts_verified_static_files(self):
        digest = self.make_zip(("theme-init.js", "Static JavaScript"))
        extract_dist(self.archive, digest, self.dist)
        self.assertEqual((self.dist / "index.html").read_text(), "Test SPA")
        self.assertTrue((self.dist / "assets/app-ABC123.js").is_file())
        self.assertTrue((self.dist / "theme-init.js").is_file())

    def test_rejects_digest_mismatch_before_creating_directory(self):
        self.make_zip()
        with self.assertRaisesRegex(ValueError, "digest"):
            extract_dist(self.archive, "0" * 64, self.dist)
        self.assertFalse(self.dist.exists())

    def test_rejects_files_outside_the_static_layout(self):
        for path in ("../index.html", "/index.html", "firebase.json",
                     "assets/.hidden.js", "assets/subdir/app.js", "assets/config.sh",
                     "assets\\app.js", ".firebaserc"):
            with self.subTest(path=path):
                digest = self.make_zip((path, "fixture"))
                with self.assertRaises(ValueError):
                    extract_dist(self.archive, digest, self.dist)
                self.assertFalse(self.dist.exists())

    def test_rejects_link_in_the_static_layout(self):
        entry = ZipInfo("assets/linked.js")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        digest = self.make_zip((entry, "app-ABC123.js"))
        with self.assertRaisesRegex(ValueError, "regular"):
            extract_dist(self.archive, digest, self.dist)
        self.assertFalse(self.dist.exists())

    def test_checks_github_metadata_against_the_producer_and_workflow_run(self):
        digest = self.make_zip()
        release_sha = "a" * 40
        workflow_sha = "b" * 40
        metadata = {
            "id": 123,
            "name": f"prod-hosting-{release_sha}-2",
            "size_in_bytes": self.archive.stat().st_size,
            "digest": f"sha256:{digest}",
            "expired": False,
            "workflow_run": {
                "id": 456, "repository_id": 789, "head_repository_id": 789, "head_sha": workflow_sha,
            },
        }
        args = ("123", digest, "prod", release_sha, "2", "456", "789", workflow_sha)
        verify_artifact(metadata, *args)
        for key, wrong in {
            "id": 124, "name": f"prod-hosting-{release_sha}-1", "digest": "sha256:" + "0" * 64,
            "expired": True, "size_in_bytes": 0, "workflow_run": {**metadata["workflow_run"], "id": 999},
        }.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_artifact({**metadata, key: wrong}, *args)


class EvalPreviewProducerTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.env = {
            "GITHUB_REPOSITORY": "org/repo",
            "GITHUB_REPOSITORY_ID": "789",
            "PRODUCER_RUN_ID": "456",
            "PRODUCER_ATTEMPT": "2",
            "RELEASE_SHA": self.sha,
        }
        self.run = {
            "id": 456, "event": "pull_request", "path": ".github/workflows/eval-ci.yml",
            "status": "completed", "conclusion": "success", "run_attempt": 2,
            "head_sha": self.sha, "head_branch": "feature",
            "repository": {"id": 789}, "head_repository": {"id": 789},
        }
        self.pr = {
            "number": 123, "state": "open", "head": {"ref": "feature", "sha": self.sha, "repo": {"id": 789}},
            "base": {"ref": "main", "repo": {"id": 789}},
        }

    @patch("scripts.ci.hosting_release.github_api")
    def test_resolves_an_open_same_repository_pr_with_the_current_head(self, gh):
        gh.side_effect = [self.run, [self.pr]]
        self.assertEqual(current_preview_pr(self.env, "eval-preview"), 123)
        gh.assert_called_with("repos/org/repo/pulls", "--method", "GET", "-f", "state=open",
                              "-f", "base=main", "-f", "head=org:feature")
        gh.side_effect = [self.run, self.pr]
        self.assertEqual(current_preview_pr(self.env, "eval-preview", "123"), 123)
        gh.assert_called_with("repos/org/repo/pulls/123")

    @patch("scripts.ci.hosting_release.github_api")
    def test_skips_outdated_failed_or_unrelated_ci_runs(self, gh):
        for change in (
            {"path": ".github/workflows/prod-ci.yml"}, {"run_attempt": 3},
            {"event": "push"}, {"conclusion": "failure"}, {"head_repository": {"id": 1}},
            {"head_sha": "b" * 40},
        ):
            with self.subTest(change=change):
                gh.side_effect = [{**self.run, **change}]
                self.assertIsNone(current_preview_pr(self.env, "eval-preview"))

    @patch("scripts.ci.hosting_release.github_api")
    def test_staging_selects_prod_ci_and_rejects_eval_ci(self, gh):
        gh.side_effect = [self.run]
        self.assertIsNone(current_preview_pr(self.env, role="staging-preview"))
        gh.side_effect = [{**self.run, "path": ".github/workflows/prod-ci.yml"}, [self.pr]]
        self.assertEqual(current_preview_pr(self.env, role="staging-preview"), 123)

    @patch("scripts.ci.hosting_release.github_api")
    def test_skips_closed_prs_or_prs_that_changed_base_or_head(self, gh):
        for change in (
            {"state": "closed"}, {"base": {"ref": "other", "repo": {"id": 789}}},
            {"head": {**self.pr["head"], "sha": "b" * 40}},
            {"head": {**self.pr["head"], "repo": {"id": 1}}},
        ):
            with self.subTest(change=change):
                gh.side_effect = [self.run, [{**self.pr, **change}]]
                self.assertIsNone(current_preview_pr(self.env, "eval-preview"))

    @patch("scripts.ci.hosting_release.github_api")
    def test_selects_only_the_triggering_run_and_attempt_artifact(self, gh):
        current = {
            "id": 4567, "name": f"eval-preview-hosting-{self.sha}-2", "digest": "sha256:" + "d" * 64,
            "size_in_bytes": 48, "expired": False,
            "workflow_run": {"id": 456, "repository_id": 789, "head_repository_id": 789, "head_sha": self.sha},
        }
        prior = {**current, "id": 1234, "name": f"eval-preview-hosting-{self.sha}-1"}
        gh.return_value = {"artifacts": [prior, current]}
        self.assertEqual(find_preview_artifact(self.env, "eval-preview"), (4567, "d" * 64))
        gh.assert_called_with("repos/org/repo/actions/runs/456/artifacts", "--method", "GET",
                              "-f", f"name=eval-preview-hosting-{self.sha}-2")

        self.assertIsNone(find_preview_artifact(self.env, "staging-preview"))
        gh.return_value = {"artifacts": [{**current, "name": f"staging-preview-hosting-{self.sha}-2"}]}
        self.assertEqual(find_preview_artifact(self.env, "staging-preview"), (4567, "d" * 64))
        self.assertIsNone(find_preview_artifact(self.env, "eval-preview"))
        with self.assertRaisesRegex(ValueError, "metadata"):
            verify_artifact(current, str(current["id"]), "d" * 64, "staging-preview", self.sha,
                            "2", "456", "789", self.sha)

        gh.return_value = {"artifacts": [prior, {**current, "expired": True}]}
        self.assertIsNone(find_preview_artifact(self.env, "eval-preview"))
        gh.return_value = {"artifacts": [{**current, "workflow_run": {**current["workflow_run"], "id": 416}}]}
        with self.assertRaisesRegex(ValueError, "metadata"):
            find_preview_artifact(self.env, "eval-preview")


class HostingConfigTests(unittest.TestCase):
    def test_preserves_the_reviewed_rewrite_headers_and_eval_origin(self):
        root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            prepare_hosting(root, "prod", "onolys-app", "", path)
            prod = json.loads((path / "firebase.json").read_text())
            self.assertEqual(set(prod), {"hosting"})
            self.assertEqual(prod["hosting"]["site"], "onolys-app")
            self.assertEqual(prod["hosting"]["public"], "dist")
            self.assertEqual(prod["hosting"]["rewrites"][0]["run"]["serviceId"], "onolys-api-prod")

            origin = "https://eval-abcd.us-central1.run.app"
            prepare_hosting(root, "eval", "onolys-eval-app", origin + "/", path)
            raw = (path / "firebase.json").read_text()
            self.assertNotIn("__EVAL_BACKEND_ORIGIN__", raw)
            self.assertIn(origin, raw)
            self.assertNotIn("firestore", json.loads(raw))
            with self.assertRaises(ValueError):
                prepare_hosting(root, "eval", "onolys-eval-app", origin + "/other", path)


    def test_eval_policy_is_the_product_policy_with_only_eval_csp_origins(self):
        root = Path(__file__).resolve().parents[3]
        origin = "https://eval-abcd.us-central1.run.app"
        product = json.loads((root / "onolys/web/firebase.json").read_text())["hosting"][0]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            prepare_hosting(root, "eval", "onolys-eval-app", origin, path)
            policy = json.loads((path / "firebase.json").read_text())["hosting"]
        self.assertEqual(policy["ignore"], product["ignore"])
        self.assertEqual(policy["rewrites"], [{"source": "**", "destination": "/index.html"}])
        by_source = {rule["source"]: rule["headers"] for rule in policy["headers"]}
        shared = {rule["source"]: rule["headers"] for rule in product["headers"]}
        self.assertEqual(by_source["/assets/**"], shared["/assets/**"])
        csp = {header["key"]: header["value"] for header in by_source["**"]}
        product_csp = {header["key"]: header["value"] for header in shared["**"]}
        self.assertEqual({k: v for k, v in csp.items() if k != "Content-Security-Policy"},
                         {k: v for k, v in product_csp.items() if k != "Content-Security-Policy"})
        eval_csp = csp["Content-Security-Policy"]
        self.assertEqual(
            eval_csp,
            "default-src 'self'; script-src 'self' https://apis.google.com https://www.googletagmanager.com;"
            f" connect-src 'self' {origin}"
            " https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://storage.googleapis.com;"
            " frame-src 'self' https://accounts.google.com https://*.firebaseapp.com;"
            " img-src 'self' data: https://www.googletagmanager.com https://*.google-analytics.com"
            " https://*.analytics.google.com https://stats.g.doubleclick.net;"
            " media-src https://storage.googleapis.com; style-src 'self'; frame-ancestors 'none'",
        )
        directives = dict(directive.split(" ", 1) for directive in eval_csp.split("; "))
        self.assertFalse({
            "https://www.googletagmanager.com",
            "https://*.google-analytics.com",
            "https://*.analytics.google.com",
            "https://*.google.com",
            "https://stats.g.doubleclick.net",
        }.intersection(directives["connect-src"].split()))

    def test_preview_uses_only_the_existing_eval_backend_and_same_origin(self):
        root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as temp:
            publish = Path(temp)
            prepare_hosting(root, "eval-preview", "onolys-eval-app", "", publish)
            config = json.loads((publish / "firebase.json").read_text())
            self.assertEqual(list(config), ["hosting"])
            hosting = config["hosting"]
            self.assertEqual(hosting["rewrites"], [
                {"source": "/v1/**", "run": {"serviceId": "onolys-eval-backend-eval", "region": "us-central1"}},
                {"source": "**", "destination": "/index.html"},
            ])
            self.assertEqual(hosting["headers"][-1], {
                "source": "/v1/**", "headers": [{"key": "Cache-Control", "value": "private, no-store"}],
            })
            csp = hosting["headers"][0]["headers"][0]["value"]
            self.assertIn("connect-src 'self' https://identitytoolkit.googleapis.com", csp)
            self.assertNotIn(".run.app", csp)
            self.assertIn("media-src https://storage.googleapis.com", csp)
            with self.assertRaisesRegex(ValueError, "Unexpected Hosting site"):
                prepare_hosting(root, "eval-preview", "other-site", "", publish)

    def test_eval_firebase_config_has_no_hosting_and_the_product_emulators(self):
        root = Path(__file__).resolve().parents[3]
        eval_config = json.loads((root / "eval/firebase/firebase.json").read_text())
        product = json.loads((root / "onolys/firebase/firebase.json").read_text())
        self.assertNotIn("hosting", eval_config)
        self.assertEqual(eval_config["emulators"], product["emulators"])
        self.assertEqual(eval_config["firestore"], product["firestore"])
        rules = (root / "eval/firebase/firestore.rules").read_text()
        self.assertEqual(rules.count("allow "), 1)
        self.assertIn("allow read, write: if false;", rules)

    def test_staging_preview_uses_the_isolated_api_and_product_csp(self):
        root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            provider = "projects/123/locations/global/workloadIdentityPools/github/providers/github-preview"
            prepare_hosting(root, "staging-preview", "onolys-staging-app", "", path, provider=provider)
            config = json.loads((path / "firebase.json").read_text())
            self.assertEqual(list(config), ["hosting"])
            policy = config["hosting"]
            self.assertEqual(policy["site"], "onolys-staging-app")
            self.assertEqual(policy["rewrites"], [
                {"source": "/v1/**", "run": {"serviceId": "onolys-api-staging", "region": "us-central1"}},
                {"source": "**", "destination": "/index.html"},
            ])
            csp = policy["headers"][0]["headers"][0]["value"]
            self.assertIn("wss://onolys-voice-staging-123.us-central1.run.app", csp)
            self.assertIn("https://firestore.googleapis.com", csp)
            self.assertNotIn("onolys-voice-prod", csp)
            with self.assertRaisesRegex(ValueError, "Unexpected Hosting site"):
                prepare_hosting(root, "staging-preview", "onolys-app", "", path, provider=provider)
            with self.assertRaisesRegex(ValueError, "Invalid staging preview provider"):
                prepare_hosting(root, "staging-preview", "onolys-staging-app", "", path)


class HostingSetupTests(unittest.TestCase):
    def test_accepts_only_the_shared_provider_and_target_deployer(self):
        provider = "projects/123/locations/global/workloadIdentityPools/github/providers/github"
        for role, project in (("prod", "onolys"), ("eval", "onolys-eval")):
            with self.subTest(role=role):
                account = f"deployer-{role}@{project}.iam.gserviceaccount.com"
                validate_target(role, project, provider, account)
                with self.assertRaisesRegex(ValueError, "requires project"):
                    validate_target(role, "onolys-staging", provider, account)
                with self.assertRaisesRegex(ValueError, f"{role.upper()}_WIF_PROVIDER"):
                    validate_target(role, project, provider.replace("github", "github-hosting"), account)
                with self.assertRaisesRegex(ValueError, f"{role.upper()}_DEPLOYER_SA"):
                    validate_target(role, project, provider, account.replace(f"deployer-{role}", "hosting-publisher"))

    def test_preview_uses_a_separate_provider_and_service_account(self):
        provider = "projects/123/locations/global/workloadIdentityPools/github/providers/github-preview"
        for environment in ("eval", "staging"):
            role, project = f"{environment}-preview", f"onolys-{environment}"
            account = f"deployer-{role}@{project}.iam.gserviceaccount.com"
            with self.subTest(role=role):
                validate_target(role, project, provider, account)
                with self.assertRaises(ValueError):
                    validate_target(role, project, provider.removesuffix("-preview"), account)
                with self.assertRaises(ValueError):
                    validate_target(role, project, provider, account.replace("-preview", ""))

    @patch("scripts.ci.hosting_release.subprocess.check_output")
    def test_production_requires_reviewers_and_only_main(self, gh):
        environment = {
            "deployment_branch_policy": {"custom_branch_policies": True},
            "protection_rules": [{"type": "required_reviewers", "reviewers": [{"type": "User"}]}],
        }
        main = {"name": "main", "type": "branch"}
        release_tags = {"name": "v*", "type": "tag"}
        gh.side_effect = [json.dumps(environment), json.dumps({"branch_policies": [main]})]
        require_protected_environment("prod", "actor/repo")
        gh.assert_any_call(["gh", "api", "repos/actor/repo/environments/production"])
        gh.side_effect = [json.dumps(environment), json.dumps({"branch_policies": [main, release_tags]})]
        with self.assertRaisesRegex(ValueError, "Incorrect deployment refs"):
            require_protected_environment("prod", "actor/repo")

        gh.side_effect = [json.dumps({**environment, "protection_rules": []})]
        with self.assertRaisesRegex(ValueError, "required reviewers"):
            require_protected_environment("prod", "actor/repo")

    @patch("scripts.ci.hosting_release.subprocess.check_output")
    def test_eval_accepts_only_main_with_no_required_reviewers(self, gh):
        environment = {
            "deployment_branch_policy": {"custom_branch_policies": True},
            "protection_rules": [],
        }
        main = {"name": "main", "type": "branch"}
        gh.side_effect = [json.dumps(environment), json.dumps({"branch_policies": [main]})]
        require_protected_environment("eval", "actor/repo")
        gh.assert_any_call(["gh", "api", "repos/actor/repo/environments/eval"])
        gh.side_effect = [
            json.dumps(environment),
            json.dumps({"branch_policies": [main, {"name": "v*", "type": "tag"}]}),
        ]
        with self.assertRaisesRegex(ValueError, "Incorrect deployment refs"):
            require_protected_environment("eval", "actor/repo")
        gh.side_effect = [json.dumps({**environment, "deployment_branch_policy": None})]
        with self.assertRaisesRegex(ValueError, "custom deployment refs"):
            require_protected_environment("eval", "actor/repo")
