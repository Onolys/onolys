"""The release preflight validates the exact set of deploy variables per role. Run:
python3 -m unittest scripts/ci/test_release_target.py
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("release_target.py")

COMMON = {
    "WIF_PROVIDER": "projects/123/locations/global/workloadIdentityPools/github/providers/github",
    "FIREBASE_API_KEY": "fake-public-api-key",
    "FIREBASE_APP_ID": "1:123:web:abc",
}


def env_for(role: str) -> dict[str, str]:
    p = role.upper()
    fb = "STAGING_ISOLATED_VITE_FIREBASE_" if role == "staging" else "EVAL_VITE_FIREBASE_"
    return {
        f"{p}_GCP_PROJECT": f"onolys-{role}",
        f"{p}_WIF_PROVIDER": COMMON["WIF_PROVIDER"],
        f"{p}_DEPLOYER_SA": f"deploy@onolys-{role}.iam.gserviceaccount.com",
        f"{p}_HOSTING_SITE": "onolys-staging-app" if role == "staging" else "onolys-eval-app",
        f"{fb}API_KEY": COMMON["FIREBASE_API_KEY"],
        f"{fb}AUTH_DOMAIN": f"onolys-{role}.firebaseapp.com",
        f"{fb}APP_ID": COMMON["FIREBASE_APP_ID"],
    }


def run(role: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    base = {"PATH": os.environ.get("PATH", "")}
    return subprocess.run([sys.executable, str(SCRIPT), role], check=False, env={**base, **env},
                          capture_output=True, text=True)


class ReleaseTarget(unittest.TestCase):
    def test_cli_accepts_deploy_variables(self):
        for role in ("staging", "eval"):
            with self.subTest(role=role):
                result = run(role, env_for(role))
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_cli_names_each_missing_deploy_variable(self):
        for role in ("staging", "eval"):
            for name in env_for(role):
                with self.subTest(role=role, name=name):
                    env = env_for(role)
                    del env[name]
                    result = run(role, env)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f" {name} ", f" {result.stderr.strip()} ".replace(",", " "))

    def test_eval_rejects_another_projects_identity(self):
        env = env_for("eval")
        env["EVAL_GCP_PROJECT"] = "onolys-staging"
        self.assertEqual(run("eval", env).returncode, 1)
        env = env_for("eval")
        env["EVAL_VITE_FIREBASE_AUTH_DOMAIN"] = "onolys-staging.firebaseapp.com"
        self.assertEqual(run("eval", env).returncode, 1)

    def test_staging_site_is_pinned_but_eval_site_is_not(self):
        env = env_for("staging")
        env["STAGING_HOSTING_SITE"] = "some-other-site"
        self.assertEqual(run("staging", env).returncode, 1)
        env = env_for("eval")
        env["EVAL_HOSTING_SITE"] = "another-eval-site"
        self.assertEqual(run("eval", env).returncode, 0)


if __name__ == "__main__":
    unittest.main()
