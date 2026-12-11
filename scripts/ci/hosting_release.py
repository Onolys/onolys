"""Check a Hosting release artifact and prepare an isolated Firebase CLI directory."""
import argparse
from collections.abc import Mapping
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[2]
# Derive each Hosting policy from the canonical app entry in onolys/web/firebase.json.
TARGETS = {"prod": "onolys", "eval": "onolys-eval", "eval-preview": "onolys-eval", "staging-preview": "onolys-staging"}
PREVIEW_WORKFLOWS = {"eval-preview": "eval-ci.yml", "staging-preview": "prod-ci.yml"}
PROVIDER = r"projects/([0-9]+)/locations/global/workloadIdentityPools/github/providers/github"
EVAL_PREVIEW_SITE = "onolys-eval-app"
STAGING_SITE = "onolys-staging-app"
EVAL_PREVIEW_RUN = {"serviceId": "onolys-eval-backend-eval", "region": "us-central1"}
HOSTING_CONFIG = "onolys/web/firebase.json"
HOSTING_TARGET = "app"
MAX_ARCHIVE_SIZE = 100 * 1024 * 1024
MAX_FILES = 2000
ROOT_FILES = {"index.html", "theme-init.js", "boot-recovery.js"}
ASSET = re.compile(r"assets/[A-Za-z0-9_-][A-Za-z0-9._-]*\.(?:js|mjs|css|json|svg|png|jpe?g|webp|avif|ico|gif|woff2?|ttf|otf|mp3|ogg|wav|mp4|webm|wasm)")
ORIGIN = re.compile(r"https://[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.run\.app")
EVAL_ORIGIN = "__EVAL_BACKEND_ORIGIN__"
# Eval inputs to the shared Hosting policy: the browser may call its own backend, Firebase Auth and signed GCS
# uploads. It has no Firestore listener, voice relay or audio playback.
EVAL_CSP_DIRECTIVES = {
    "connect-src": ["'self'", EVAL_ORIGIN, "https://identitytoolkit.googleapis.com",
                    "https://securetoken.googleapis.com", "https://storage.googleapis.com"],
    "media-src": None,
}


def validate_target(role: str, project: str, provider: str, account: str) -> None:
    expected_project = TARGETS[role]
    if project != expected_project:
        raise ValueError(f"{role} Hosting requires project {expected_project}")
    expected_provider = PROVIDER + ("-preview" if role in PREVIEW_WORKFLOWS else "")
    if not re.fullmatch(expected_provider, provider):
        variable_role = role.removesuffix("-preview")
        raise ValueError(f"Set {variable_role.upper()}_WIF_PROVIDER from the deployer Terraform output")
    if account != f"deployer-{role}@{project}.iam.gserviceaccount.com":
        raise ValueError(f"Set {role.upper()}_DEPLOYER_SA from the deployer Terraform output")


def require_protected_environment(role: str, repo: str) -> None:
    environment = "production" if role == "prod" else "eval"
    endpoint = f"repos/{repo}/environments/{environment}"
    info = json.loads(subprocess.check_output(["gh", "api", endpoint]))
    branch_policy = info.get("deployment_branch_policy") or {}
    if not branch_policy.get("custom_branch_policies"):
        raise ValueError(f"Configure custom deployment refs for {environment}")
    if role == "prod":
        rules = info.get("protection_rules") or []
        if not any(rule.get("type") == "required_reviewers" and rule.get("reviewers") for rule in rules):
            raise ValueError(f"Configure required reviewers for {environment}")

    policies = json.loads(subprocess.check_output(["gh", "api", f"{endpoint}/deployment-branch-policies"]))
    allowed_refs = {(policy.get("type"), policy.get("name")) for policy in policies.get("branch_policies", [])}
    expected_refs = {("branch", "main")}
    if allowed_refs != expected_refs:
        raise ValueError(f"Incorrect deployment refs for {environment}; expected {sorted(expected_refs)}")


def verify_artifact(metadata: dict, artifact_id: str, digest: str, role: str, release_sha: str,
                    attempt: str, run_id: str, repo_id: str, workflow_sha: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", release_sha) or not re.fullmatch(r"[1-9][0-9]*", attempt):
        raise ValueError("Invalid Hosting producer SHA or run attempt")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid Hosting producer digest")
    run = metadata.get("workflow_run") or {}
    if (metadata.get("id") != int(artifact_id)
        or metadata.get("name") != f"{role}-hosting-{release_sha}-{attempt}"
        or metadata.get("expired") is not False
        or not 0 < metadata.get("size_in_bytes", 0) <= MAX_ARCHIVE_SIZE
        or metadata.get("digest") != f"sha256:{digest}"
        or run.get("id") != int(run_id)
        or run.get("repository_id") != int(repo_id)
        or run.get("head_repository_id") != int(repo_id)
        or run.get("head_sha") != workflow_sha):
        raise ValueError("GitHub artifact metadata does not match the Hosting producer and release run")


def extract_dist(archive: Path, digest: str, dist: Path) -> None:
    if not 0 < archive.stat().st_size <= MAX_ARCHIVE_SIZE:
        raise ValueError("Hosting artifact archive exceeds size limit")
    with archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError("Hosting artifact digest does not match the producer")
    with ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) > MAX_FILES or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_SIZE:
            raise ValueError("Hosting artifact exceeds file count or content size limit")
        names = set()
        for entry in entries:
            name = entry.orig_filename
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if name in names:
                raise ValueError(f"Duplicate Hosting path {name!r}")
            names.add(name)
            if name == "assets/" and kind in (0, stat.S_IFDIR) and entry.file_size == 0:
                continue
            if name not in ROOT_FILES and not ASSET.fullmatch(name):
                raise ValueError(f"Unexpected Hosting path {name!r}")
            if kind not in (0, stat.S_IFREG) or entry.is_dir():
                raise ValueError(f"Hosting path must be a regular file: {name!r}")
        if "index.html" not in names or bundle.getinfo("index.html").file_size == 0:
            raise ValueError("Hosting artifact requires a nonempty index.html")

        # Write bytes to fresh paths without restoring archive modes or metadata.
        dist.mkdir()
        for entry in entries:
            if entry.is_dir():
                continue
            destination = dist / entry.filename
            destination.parent.mkdir(exist_ok=True)
            with bundle.open(entry) as source, destination.open("xb") as output:
                shutil.copyfileobj(source, output)


def eval_policy(policy: dict, preview: bool = False) -> dict:
    """Apply Eval's CSP and route preview API traffic to the existing Eval backend."""
    rewrites = [rule for rule in policy["rewrites"] if "run" not in rule]
    headers = deepcopy(policy["headers"])
    if preview:
        rewrites.insert(0, {"source": "/v1/**", "run": EVAL_PREVIEW_RUN})
    changed = 0
    for rule in headers:
        for header in rule["headers"]:
            if header["key"] != "Content-Security-Policy":
                continue
            directives = {}
            for part in header["value"].split("; "):
                name, _, sources = part.partition(" ")
                directives[name] = sources
            for name, sources in EVAL_CSP_DIRECTIVES.items():
                if sources is None:
                    directives.pop(name, None)
                else:
                    directives[name] = " ".join(source for source in sources if not preview or source != EVAL_ORIGIN)
            header["value"] = "; ".join(f"{name} {sources}" for name, sources in directives.items())
            changed += 1
    if changed != 1:
        raise ValueError("Expected exactly one Content-Security-Policy header in the product Hosting policy")
    return {**policy, "rewrites": rewrites, "headers": headers}


def staging_policy(policy: dict, voice_origin: str) -> dict:
    """Keep the product policy and point its API and voice traffic to staging."""
    scheme, _, host = voice_origin.partition("://")
    if scheme not in ("https", "wss") or not ORIGIN.fullmatch(f"https://{host}"):
        raise ValueError("Voice URL must be an exact HTTPS Cloud Run origin")
    staging = deepcopy(policy)
    rewrites = [rule for rule in staging["rewrites"] if "run" in rule]
    if (len(rewrites) != 1 or rewrites[0]["source"] != "/v1/**"
        or rewrites[0]["run"] != {"serviceId": "onolys-api-prod", "region": "us-central1"}):
        raise ValueError("Expected exactly one onolys-api-prod /v1/** Cloud Run rewrite in us-central1")
    rewrites[0]["run"]["serviceId"] = "onolys-api-staging"
    changed = 0
    for rule in staging["headers"]:
        for header in rule["headers"]:
            if header["key"] == "Content-Security-Policy":
                header["value"], count = re.subn(r"wss://onolys-voice-prod-[a-z0-9.-]+\.run\.app",
                                                f"wss://{host}", header["value"])
                changed += count
    if changed != 1:
        raise ValueError("Expected exactly one prod voice CSP origin")
    return staging


def prepare_hosting(root: Path, role: str, site: str, backend_url: str, publish_dir: Path, provider: str = "") -> None:
    fixed_site = {"prod": "onolys-app", "eval-preview": EVAL_PREVIEW_SITE, "staging-preview": STAGING_SITE}.get(role)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,28}[a-z0-9]", site) or (fixed_site and site != fixed_site):
        raise ValueError(f"Unexpected Hosting site for {role}")
    config = json.loads((root / HOSTING_CONFIG).read_text())
    entry, = (entry for entry in config["hosting"] if entry.get("target") == HOSTING_TARGET)
    # Keep this a static CLI deploy, even if the trusted config later gains other targets or hooks.
    policy = {key: entry[key] for key in ("ignore", "rewrites", "headers")}
    if role in ("eval", "eval-preview"):
        policy = eval_policy(policy, preview=role == "eval-preview")
    elif role == "staging-preview":
        if not (match := re.fullmatch(PROVIDER + "-preview", provider)):
            raise ValueError("Invalid staging preview provider")
        voice_origin = f"wss://onolys-voice-staging-{match[1]}.us-central1.run.app"
        policy = staging_policy(policy, voice_origin)
    if role in PREVIEW_WORKFLOWS:
        policy["headers"].append({
            "source": "/v1/**", "headers": [{"key": "Cache-Control", "value": "private, no-store"}],
        })
    config_text = json.dumps({"hosting": {"site": site, "public": "dist", **policy}}, indent=2)
    if role == "eval":
        origin = backend_url.removesuffix("/")
        if not ORIGIN.fullmatch(origin) or config_text.count(EVAL_ORIGIN) != 1:
            raise ValueError("Eval Hosting requires one exact HTTPS Cloud Run origin in the CSP")
        config_text = config_text.replace(EVAL_ORIGIN, origin)
    (publish_dir / "firebase.json").write_text(config_text + "\n")


def github_api(endpoint: str, *args: str):
    return json.loads(subprocess.check_output(["gh", "api", endpoint, *args]))


def current_preview_pr(env: Mapping[str, str], role: str, expected_pr: str = "") -> int | None:
    """Match the triggering CI attempt to a current, same-repository PR to main."""
    repo, repo_id = env["GITHUB_REPOSITORY"], int(env["GITHUB_REPOSITORY_ID"])
    run_id, attempt, sha = (env[key] for key in ("PRODUCER_RUN_ID", "PRODUCER_ATTEMPT", "RELEASE_SHA"))
    if not all(re.fullmatch(r"[1-9][0-9]*", value) for value in (run_id, attempt)):
        raise ValueError("Invalid preview run or attempt")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid preview commit")
    endpoint = f"repos/{repo}"
    run = github_api(f"{endpoint}/actions/runs/{run_id}")
    if (run.get("id") != int(run_id) or run.get("event") != "pull_request"
        or run.get("path", "").split("@", 1)[0] != f".github/workflows/{PREVIEW_WORKFLOWS[role]}"
        or run.get("status") != "completed" or run.get("conclusion") != "success"
        or run.get("run_attempt") != int(attempt) or run.get("head_sha") != sha
        or (run.get("repository") or {}).get("id") != repo_id
        or (run.get("head_repository") or {}).get("id") != repo_id):
        return None

    head = run["head_branch"]
    if expected_pr:
        if not re.fullmatch(r"[1-9][0-9]*", expected_pr):
            raise ValueError("Invalid preview PR number")
        pulls = [github_api(f"{endpoint}/pulls/{expected_pr}")]
    else:
        pulls = github_api(f"{endpoint}/pulls", "--method", "GET", "-f", "state=open",
                           "-f", "base=main", "-f", f"head={repo.split('/')[0]}:{head}")
    current = [pr["number"] for pr in pulls
               if pr["state"] == "open" and pr["base"]["ref"] == "main" and pr["head"]["ref"] == head
               and pr["head"]["sha"] == sha and (pr["head"].get("repo") or {}).get("id") == repo_id
               and (pr["base"].get("repo") or {}).get("id") == repo_id]
    return current[0] if len(current) == 1 else None


def find_preview_artifact(env: Mapping[str, str], role: str) -> tuple[int, str] | None:
    run_id, attempt, sha = (env[key] for key in ("PRODUCER_RUN_ID", "PRODUCER_ATTEMPT", "RELEASE_SHA"))
    endpoint = f"repos/{env['GITHUB_REPOSITORY']}/actions/runs/{run_id}/artifacts"
    artifact_name = f"{role}-hosting-{sha}-{attempt}"
    # Select the exact attempt's artifact; there are other artifacts on the run, including prior attempts.
    artifacts = github_api(endpoint, "--method", "GET", "-f", f"name={artifact_name}")["artifacts"]
    candidates = [item for item in artifacts if item["name"] == artifact_name and item["expired"] is False]
    if not candidates:
        return None
    artifact, = candidates
    artifact_id = artifact["id"]
    digest = artifact["digest"].removeprefix("sha256:")
    verify_artifact(artifact, str(artifact_id), digest, role, sha, attempt, run_id, env["GITHUB_REPOSITORY_ID"], sha)
    return artifact_id, digest


def write_outputs(**outputs) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as target:
        for key, value in outputs.items():
            print(f"{key}={value}", file=target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "validate-target", "verify-artifact", "prepare",
                 "find-preview", "check-preview-current"):
        commands.add_parser(name)
    args = parser.parse_args()
    env = os.environ
    try:
        role = env["HOSTING_ROLE"]
        if args.command in ("preflight", "validate-target"):
            validate_target(role, env["HOSTING_PROJECT"], env["HOSTING_PROVIDER"], env["HOSTING_SA"])
            if args.command == "preflight":
                require_protected_environment(role, env["GITHUB_REPOSITORY"])
        elif args.command in ("find-preview", "check-preview-current"):
            pr = current_preview_pr(env, role, env.get("PREVIEW_PR", ""))
            if not pr:
                print("No current open preview PR for this CI attempt")
            elif args.command == "check-preview-current":
                write_outputs(current="true")
            elif artifact := find_preview_artifact(env, role):
                write_outputs(pr=pr, artifact_id=artifact[0], artifact_digest=artifact[1])
            else:
                print("No preview artifact for this CI attempt")
        elif args.command == "verify-artifact":
            preview = role in PREVIEW_WORKFLOWS
            verify_artifact(json.load(sys.stdin), env["ARTIFACT_ID"], env["ARTIFACT_DIGEST"], role,
                            env["RELEASE_SHA"], env["PRODUCER_ATTEMPT"],
                            env["PRODUCER_RUN_ID"] if preview else env["GITHUB_RUN_ID"],
                            env["GITHUB_REPOSITORY_ID"], env["RELEASE_SHA"] if preview else env["GITHUB_SHA"])
        else:
            publish_dir = Path(env["RUNNER_TEMP"]) / "hosting"
            publish_dir.mkdir()
            archive = Path(env["RUNNER_TEMP"]) / "hosting.zip"
            extract_dist(archive, env["ARTIFACT_DIGEST"], publish_dir / "dist")
            prepare_hosting(ROOT, role, env["HOSTING_SITE"], env.get("BACKEND_URL", ""), publish_dir,
                            provider=env.get("HOSTING_PROVIDER", ""))
    except (ValueError, OSError, KeyError, BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"Hosting release rejected: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
