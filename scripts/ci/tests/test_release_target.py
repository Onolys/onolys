"""The release preflight validates the exact set of deploy variables per role. Run:
python3 -m unittest scripts/ci/tests/test_release_target.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "release_target.py"
WEB_CONFIG = Path(__file__).resolve().parents[3] / "onolys" / "web" / "firebase.json"
VOICE = "https://onolys-voice-staging-123.us-central1.run.app"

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



class ProductVoiceRelease(unittest.TestCase):
    def test_voice_deploys_set_the_shared_provider_config_path(self):
        workflows = Path(__file__).resolve().parents[3] / ".github" / "workflows"
        for environment in ("staging", "prod"):
            with self.subTest(environment=environment):
                text = (workflows / f"prod-deploy-{environment}.yml").read_text()
                voice = re.search(r"(?m)^  deploy-voice:\n((?:^    [^\n]*\n)+)", text)
                self.assertIsNotNone(voice)
                self.assertRegex(
                    voice.group(1),
                    r"(?m)^      env_vars: \|-\n(?:^        [^\n]*\n)*"
                    r"^        VOICE_PROVIDERS_FILE=config/voice_providers\.yaml$",
                )


def derive(origin: str = VOICE, site: str = "onolys-staging-app") -> tuple[subprocess.CompletedProcess, Path]:
    directory = Path(tempfile.mkdtemp())
    config = directory / "firebase.json"
    config.write_text(WEB_CONFIG.read_text())
    result = subprocess.run([sys.executable, str(SCRIPT), "staging-hosting", str(config), "onolys-staging", site, origin],
                            check=False, env={"PATH": os.environ.get("PATH", "")}, capture_output=True, text=True)
    return result, config


class StagingHosting(unittest.TestCase):
    def test_staging_target_is_derived_from_the_prod_entry(self):
        result, config = derive()
        self.assertEqual(result.returncode, 0, result.stderr)
        prod, staging = json.loads(config.read_text())["hosting"]
        self.assertEqual((prod["target"], staging["target"]), ("app", "app-staging"))
        self.assertEqual({k: v for k, v in staging.items() if k not in ("target", "rewrites", "headers")},
                         {k: v for k, v in prod.items() if k not in ("target", "rewrites", "headers")})
        self.assertEqual(prod["rewrites"], json.loads(WEB_CONFIG.read_text())["hosting"][0]["rewrites"])
        self.assertEqual(staging["rewrites"][0]["run"]["serviceId"], "onolys-api-staging")
        self.assertEqual(staging["rewrites"][1:], prod["rewrites"][1:])
        csp = lambda entry: entry["headers"][0]["headers"][0]["value"]  # noqa: E731
        self.assertIn(VOICE.replace("https://", "wss://"), csp(staging))
        self.assertNotIn("onolys-voice-prod", csp(staging))
        self.assertEqual(csp(staging).replace(VOICE.replace("https://", "wss://"), "X"),
                         re.sub(r"wss://onolys-voice-prod-[a-z0-9.-]+\.run\.app", "X", csp(prod)))
        self.assertEqual(staging["headers"][1:], prod["headers"][1:])
        mapping = json.loads((config.parent / ".firebaserc").read_text())
        self.assertEqual(mapping["targets"]["onolys-staging"]["hosting"], {"app-staging": ["onolys-staging-app"]})

    def test_checked_in_config_has_only_the_prod_target(self):
        self.assertEqual([entry["target"] for entry in json.loads(WEB_CONFIG.read_text())["hosting"]], ["app"])

    def test_voice_origin_must_be_an_exact_cloud_run_origin(self):
        for origin in ("https://evil.example.com", "https://x.run.app.evil.com", "http://x.run.app"):
            with self.subTest(origin=origin):
                self.assertEqual(derive(origin)[0].returncode, 1)

    def test_wss_origin_is_accepted(self):
        self.assertEqual(derive(VOICE.replace("https://", "wss://"))[0].returncode, 0)


if __name__ == "__main__":
    unittest.main()
