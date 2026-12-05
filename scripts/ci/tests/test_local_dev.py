"""Test scripts/local-dev.sh (--check, --dry-run), docs/local-run.md and the local-dev skill.

Every external tool is a tiny stub script in a temp dir that is the whole PATH (plus symlinks to the few
system tools the launcher itself needs), so a tool is "missing" when its stub is absent. No network, no
real gcloud. Stub behavior is controlled by STUB_* environment variables.
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAUNCHER = ROOT / "scripts/local-dev.sh"
DOCS = ROOT / "docs/local-run.md"
SKILL = ROOT / ".claude/skills/local-dev/SKILL.md"

# Tools the launcher (and dev.sh) call through PATH; each gets a stub unless a test removes it.
STUBBED_TOOLS = ("uv", "node", "npm", "gcloud", "curl", "ss", "java", "firebase")
# System tools the scripts really need. Linked into the stub dir so PATH holds nothing else.
SYSTEM_TOOLS = ("bash", "env", "sed", "head", "dirname", "cat", "seq", "mktemp", "rm", "sleep", "tr", "basename", "uname")

LLM_KEYS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "TYPESAFE_API_KEY")
EVAL_KEYS = ("ALLOWED_EMAILS", "UID_HMAC_KEY")
SECRET_IDS = {
    "ANTHROPIC_API_KEY": "anthropic-api-key-eval",
    "GEMINI_API_KEY": "gemini-api-key-eval",
    "OPENAI_API_KEY": "openai-api-key-eval",
    "TYPESAFE_API_KEY": "typesafe-api-key-eval",
    "ALLOWED_EMAILS": "eval-allowed-emails-eval",
    "UID_HMAC_KEY": "uid-hmac-key-eval",
}
ADC_TOKEN_CANARY = "CANARY-ADC-TOKEN-0451"

GCLOUD_STUB = """#!/bin/bash
case "$*" in
  "auth application-default print-access-token")
    [ "${STUB_ADC:-ok}" = ok ] || exit 1
    echo "$STUB_ADC_TOKEN" ;;
  "secrets versions access latest --secret="*)
    id=""
    for a in "$@"; do case "$a" in --secret=*) id="${a#--secret=}" ;; esac; done
    case " ${STUB_SECRET_DENY:-} " in *" $id "*|*" all "*) exit 1 ;; esac
    case " ${STUB_SECRET_EMPTY:-} " in *" $id "*|*" all "*) exit 0 ;; esac
    echo "CANARY-SM-VALUE-$id" ;;
  *) echo "unexpected gcloud call: $*" >&2; exit 99 ;;
esac
"""

# curl gets the bearer token on stdin (-K -) and the URL as the last argument; answer the Cloud Storage
# testIamPermissions call as granted unless the bucket is listed in STUB_BUCKET_DENY, and the IAM
# testIamPermissions call on the signer service account as granted unless STUB_SIGN_DENY is set (IAM answers `{}`
# when nothing is granted).
CURL_STUB = """#!/bin/bash
cat >/dev/null
url="${@: -1}"
if [[ "$url" =~ /b/([^/]+)/iam/testPermissions\\?permissions=(.+)$ ]]; then
  case " ${STUB_BUCKET_DENY:-} " in *" ${BASH_REMATCH[1]} "*) exit 22 ;; esac
  echo "{\\"permissions\\": [\\"${BASH_REMATCH[2]}\\"]}"
  exit 0
fi
if [[ "$url" =~ /serviceAccounts/([^/:]+):testIamPermissions$ ]]; then
  [ -z "${STUB_SIGN_DENY:-}" ] || { echo "{}"; exit 0; }
  echo "{\\"permissions\\": [\\"iam.serviceAccounts.signBlob\\"]}"
  exit 0
fi
echo "unexpected curl call: $url" >&2
exit 99
"""

# ss -ltnH "sport = :PORT": print one listener line when PORT is in STUB_BUSY_PORTS.
SS_STUB = """#!/bin/bash
port="${@: -1}"; port="${port##*:}"
case " ${STUB_BUSY_PORTS:-} " in *" $port "*) echo "LISTEN 0 128 127.0.0.1:$port 0.0.0.0:*" ;; esac
exit 0
"""

TRIVIAL_STUB = "#!/bin/bash\nexit 0\n"


def write_executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


class LauncherCase(unittest.TestCase):
    """Builds a healthy stub setup per test; tests then break one thing."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="local-dev-test."))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for tool in SYSTEM_TOOLS:
            found = shutil.which(tool)
            self.assertIsNotNone(found, f"system tool {tool} not found")
            (self.bin / tool).symlink_to(found)
        for tool in STUBBED_TOOLS:
            body = {"gcloud": GCLOUD_STUB, "curl": CURL_STUB, "ss": SS_STUB}.get(tool, TRIVIAL_STUB)
            write_executable(self.bin / tool, body)
        self.adc_file = self.tmp / "adc.json"
        self.set_quota_project("onolys-staging")
        self.env_file = self.tmp / "env.local"
        self.write_env_file({name: f"CANARY-ENV-VALUE-{name}" for name in LLM_KEYS})
        self.env = {
            "PATH": str(self.bin),
            "HOME": str(self.tmp / "home"),
            "ENV_LOCAL_FILE": str(self.env_file),
            "ADC_FILE": str(self.adc_file),
            "STUB_ADC_TOKEN": ADC_TOKEN_CANARY,
            # Hostile shell values the launcher must not leak into eval-backend's printed env.
            "FIRESTORE_EMULATOR_HOST": "canary-firestore-host:1",
            "FIREBASE_AUTH_EMULATOR_HOST": "canary-auth-host:2",
        }

    def set_quota_project(self, project):
        body = '{"type": "authorized_user"' + (f', "quota_project_id": "{project}"' if project else "") + "}\n"
        self.adc_file.write_text(body)

    def write_env_file(self, values):
        self.env_file.write_text("".join(f"{name}={value}\n" for name, value in values.items()))

    def run_launcher(self, *args, **env):
        merged = {**self.env, **{k: v for k, v in env.items() if v is not None}}
        return subprocess.run(
            [str(self.bin / "bash"), str(LAUNCHER), *args],
            env=merged, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        )

    def assert_check_fails(self, reason, *args, **env):
        result = self.run_launcher("--check", *args, **env)
        self.assertNotEqual(result.returncode, 0, f"expected failure\nstdout={result.stdout}\nstderr={result.stderr}")
        self.assertIn(reason, result.stderr)
        self.assert_no_canaries(result)
        return result

    def assert_no_canaries(self, result):
        for text in (result.stdout, result.stderr):
            self.assertNotIn("CANARY-ENV-VALUE", text)
            self.assertNotIn("CANARY-SM-VALUE", text)
            self.assertNotIn(ADC_TOKEN_CANARY, text)


class CheckTests(LauncherCase):
    def test_healthy_setup_passes_in_every_mode(self):
        for mode in ("all", "app-only", "eval-only"):
            with self.subTest(mode=mode):
                result = self.run_launcher("--check", mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"preflight ok ({mode})", result.stdout)
                self.assert_no_canaries(result)

    def test_healthy_setup_with_everything_in_env_file_skips_secret_manager(self):
        self.write_env_file({name: f"CANARY-ENV-VALUE-{name}" for name in LLM_KEYS + EVAL_KEYS})
        # Secret Manager and the datasets bucket are unreachable, but never needed.
        result = self.run_launcher("--check", STUB_SECRET_DENY="all", STUB_BUCKET_DENY="onolys-eval-datasets")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_tool_is_named(self):
        for tool in ("uv", "node", "npm", "gcloud", "curl", "java", "firebase"):
            with self.subTest(tool=tool):
                (self.bin / tool).unlink()
                self.assert_check_fails(f"'{tool}' not found on PATH")
                write_executable(self.bin / tool, TRIVIAL_STUB)

    def test_java_and_firebase_are_not_needed_for_eval_only(self):
        (self.bin / "java").unlink()
        (self.bin / "firebase").unlink()
        self.assertEqual(self.run_launcher("--check", "eval-only").returncode, 0)

    def test_busy_port_names_the_override_variable(self):
        for var, mode in (("API_PORT", "all"), ("WEB_PORT", "all"), ("EVAL_PORT", "all"), ("EVAL_WEB_PORT", "all")):
            with self.subTest(var=var):
                self.assert_check_fails(
                    f"port 18123 is in use (set {var}=<free port>)", mode, STUB_BUSY_PORTS="18123", **{var: "18123"}
                )

    def test_busy_app_port_is_ignored_when_the_app_does_not_run(self):
        result = self.run_launcher("--check", "eval-only", STUB_BUSY_PORTS="8000 5173")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_busy_eval_port_is_ignored_when_eval_does_not_run(self):
        result = self.run_launcher("--check", "app-only", STUB_BUSY_PORTS="8001 5174")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_adc(self):
        self.assert_check_fails("no valid ADC", STUB_ADC="fail")

    def test_wrong_quota_project(self):
        self.set_quota_project("some-other-project")
        self.assert_check_fails("ADC quota project is 'some-other-project', need onolys-staging")

    def test_unset_quota_project(self):
        self.set_quota_project("")
        self.assert_check_fails("ADC quota project is 'unset'")

    def test_partial_env_file_is_not_merged_with_secret_manager(self):
        self.write_env_file({"ANTHROPIC_API_KEY": "CANARY-ENV-VALUE-ANTHROPIC_API_KEY"})
        self.assert_check_fails("no key source for GEMINI_API_KEY OPENAI_API_KEY TYPESAFE_API_KEY")

    def test_no_key_source_when_secret_is_empty(self):
        self.write_env_file({})
        self.assert_check_fails("no key source for ANTHROPIC_API_KEY", STUB_SECRET_EMPTY="anthropic-api-key-eval")

    def test_no_secret_access(self):
        self.write_env_file({})
        self.assert_check_fails(
            "no access to Secret Manager secret anthropic-api-key-eval in onolys-eval", STUB_SECRET_DENY="all"
        )

    def test_no_session_bucket_access(self):
        self.assert_check_fails(
            "no write access to session bucket gs://onolys-staging-sessions", "app-only",
            STUB_BUCKET_DENY="onolys-staging-sessions",
        )

    def test_session_bucket_override_is_checked(self):
        self.assert_check_fails(
            "no write access to session bucket gs://my-sessions", "app-only",
            STUB_BUCKET_DENY="my-sessions", SESSION_BUCKET="my-sessions",
        )

    def test_no_signblob_permission(self):
        result = self.assert_check_fails(
            "cannot sign as service account api-staging@onolys-staging.iam.gserviceaccount.com", "app-only",
            STUB_SIGN_DENY="1",
        )
        self.assertIn("roles/iam.serviceAccountTokenCreator", result.stderr)

    def test_signer_override_is_checked(self):
        self.assert_check_fails(
            "cannot sign as service account other@example.iam.gserviceaccount.com", "app-only",
            STUB_SIGN_DENY="1", BLOB_SIGNER_EMAIL="other@example.iam.gserviceaccount.com",
        )

    def test_signblob_is_not_needed_for_eval_only(self):
        result = self.run_launcher("--check", "eval-only", STUB_SIGN_DENY="1")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_datasets_bucket_access_when_secrets_come_from_secret_manager(self):
        self.assert_check_fails(
            "no read access to datasets bucket gs://onolys-eval-datasets", "eval-only",
            STUB_BUCKET_DENY="onolys-eval-datasets",
        )

    def test_missing_eval_values_are_named(self):
        for name in EVAL_KEYS:
            with self.subTest(name=name):
                self.assert_check_fails(f"no key source for {name}", "eval-only", STUB_SECRET_EMPTY=SECRET_IDS[name])

    def test_eval_values_are_not_needed_for_app_only(self):
        result = self.run_launcher("--check", "app-only", STUB_SECRET_EMPTY="eval-allowed-emails-eval uid-hmac-key-eval")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_failure_is_reported_in_one_run(self):
        result = self.run_launcher("--check", STUB_ADC="fail", STUB_BUSY_PORTS="8000 8001")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("port 8000 is in use", result.stderr)
        self.assertIn("port 8001 is in use", result.stderr)
        self.assertIn("no valid ADC", result.stderr)

    def test_unknown_argument_is_rejected(self):
        result = self.run_launcher("--bogus")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown argument", result.stderr)


def dry_run_pieces(stdout):
    """Map piece label -> list of its indented lines."""
    pieces, current = {}, None
    for line in stdout.splitlines():
        match = re.fullmatch(r"\[([a-z-]+)\]", line)
        if match:
            current = pieces.setdefault(match.group(1), [])
        elif current is not None and line.startswith("  "):
            current.append(line.strip())
        else:
            current = None
    return pieces


class DryRunTests(LauncherCase):
    def dry_run(self, *args):
        result = self.run_launcher("--dry-run", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_no_canaries(result)
        return result

    def test_all_mode_shows_the_four_pieces(self):
        pieces = dry_run_pieces(self.dry_run().stdout)
        self.assertEqual(list(pieces), ["app-api", "app-web", "eval-backend", "eval-web"])
        for label, lines in pieces.items():
            with self.subTest(piece=label):
                self.assertTrue(any(line.startswith("dir: ") for line in lines))
                self.assertTrue(any(line.startswith("cmd: ") for line in lines))

    def test_modes_show_their_pieces(self):
        self.assertEqual(list(dry_run_pieces(self.dry_run("app-only").stdout)), ["app-api", "app-web"])
        self.assertEqual(list(dry_run_pieces(self.dry_run("eval-only").stdout)), ["eval-backend", "eval-web"])

    def test_app_api_runs_real_adapters(self):
        lines = dry_run_pieces(self.dry_run().stdout)["app-api"]
        self.assertIn("set: ADAPTERS=real", lines)
        self.assertIn("set: BLOB_SIGNER_EMAIL=api-staging@onolys-staging.iam.gserviceaccount.com", lines)
        self.assertIn("unset: ALLOWED_EMAILS UID_HMAC_KEY", lines)

    def test_eval_backend_runs_local_without_emulators(self):
        lines = dry_run_pieces(self.dry_run().stdout)["eval-backend"]
        self.assertIn("set: ENV=local", lines)
        for var in ("FIRESTORE_EMULATOR_HOST", "FIREBASE_AUTH_EMULATOR_HOST"):
            with self.subTest(var=var):
                unset_line = next(line for line in lines if line.startswith("unset: "))
                self.assertIn(var, unset_line.split()[1:])
                others = [line for line in lines if not line.startswith("unset: ")]
                self.assertFalse([line for line in others if var in line], others)
        self.assertNotIn("canary-", "\n".join(lines))

    def test_keys_print_redacted_with_their_source(self):
        stdout = self.dry_run().stdout
        self.assertIn("ANTHROPIC_API_KEY=<redacted> (.env.local)", stdout)
        self.assertIn("ALLOWED_EMAILS=<redacted> (secret-manager)", stdout)

    def test_dry_run_still_runs_the_preflight(self):
        result = self.run_launcher("--dry-run", STUB_ADC="fail")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


class EnsureWebDepsTests(LauncherCase):
    def test_npm_ci_runs_without_any_secret(self):
        env_dump = self.tmp / "npm-env.txt"
        write_executable(self.bin / "npm", f'#!/bin/bash\n[ "$1" = ci ] || exit 1\nenv > "{env_dump}"\n')
        web = self.tmp / "web"
        web.mkdir()
        secrets = {name: f"CANARY-ENV-VALUE-{name}" for name in LLM_KEYS + EVAL_KEYS}
        result = subprocess.run(
            [str(self.bin / "bash"), "-c", 'source "$1"; ensure_web_deps "$2"', "_", str(LAUNCHER), str(web)],
            env={**self.env, **secrets, "KEEP_ME": "1"}, capture_output=True, text=True, timeout=60,
            stdin=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = env_dump.read_text()
        self.assertIn("KEEP_ME=1", recorded)
        for name in secrets:
            self.assertNotIn(f"{name}=", recorded)


# Names in docs/local-run.md: UPPER_SNAKE tokens inside code (inline spans and fenced blocks). Prose like
# "ADC" or "API" is outside code and ignored. Still in code but not launcher env: NAME (placeholder in
# `NAME=value`), PWD (the shell's own variable in the by-hand commands), SKILL (the file name SKILL.md).
DOC_NON_ENV = {"NAME", "PWD", "SKILL"}
# Launcher-only overrides: documented nowhere on purpose and never printed by --dry-run, so absent from both sides.
UNDOCUMENTED_OVERRIDES = {"ENV_LOCAL_FILE", "ADC_FILE"}
UPPER_NAME = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*\b")


def doc_env_names(text):
    code = re.findall(r"```.*?```|`[^`\n]+`", text, flags=re.DOTALL)
    return {name for chunk in code for name in UPPER_NAME.findall(chunk)} - DOC_NON_ENV


def dry_run_env_names(stdout):
    """Every env name printed as a ports:, set:, unset:, inherit: entry or key line."""
    names = set()
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("ports: "):
            names.update(entry.split("=")[0] for entry in stripped[len("ports: "):].split())
        elif stripped.startswith("unset: "):
            names.update(stripped.split()[1:])
        elif stripped.startswith(("set: ", "inherit: ")):
            names.add(stripped.split(": ", 1)[1].split("=")[0])
        elif re.match(r"^[A-Z][A-Z0-9_]*=<(redacted|unset)> ", stripped):
            names.add(stripped.split("=")[0])
    return names


class DocsConsistencyTests(LauncherCase):
    def test_docs_and_dry_run_name_the_same_env_vars(self):
        result = self.run_launcher("--dry-run", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        launcher_names = dry_run_env_names(result.stdout)
        docs_names = doc_env_names(DOCS.read_text())
        self.assertEqual(
            docs_names - launcher_names, set(), "in docs/local-run.md but not printed by --dry-run"
        )
        self.assertEqual(
            launcher_names - docs_names, set(), "printed by --dry-run but not in docs/local-run.md"
        )
        self.assertTrue(launcher_names & set(LLM_KEYS), "dry-run parse found no key names")

    def test_launcher_only_overrides_are_in_the_launcher_header(self):
        header = "\n".join(LAUNCHER.read_text().splitlines()[:13])
        for name in UNDOCUMENTED_OVERRIDES:
            self.assertIn(name, header)


class SkillTests(unittest.TestCase):
    def test_skill_has_frontmatter_and_key_phrases(self):
        text = SKILL.read_text()
        match = re.match(r"---\n(.*?)\n---\n", text, flags=re.DOTALL)
        self.assertIsNotNone(match, "SKILL.md needs YAML frontmatter")
        frontmatter = match.group(1)
        self.assertRegex(frontmatter, r"(?m)^name: \S+")
        self.assertRegex(frontmatter, r"(?m)^description: \S+")
        for phrase in (".env.local", "Secret Manager", "run with local key", "scripts/local-dev.sh"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
