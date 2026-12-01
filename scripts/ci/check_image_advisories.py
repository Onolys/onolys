"""Check OSV's final-image report for high-severity advisories with a fix."""

import csv
import json
import subprocess
import sys
from pathlib import Path


def fixed_versions(vulnerability, package):
    versions = {
        event["fixed"]
        for affected in vulnerability.get("affected", [])
        if affected["package"]["ecosystem"] == package["ecosystem"]
        and affected["package"]["name"] == package["name"]
        for version_range in affected.get("ranges", [])
        if version_range["type"] == "ECOSYSTEM"
        for event in version_range["events"]
        if "fixed" in event
    }
    if package["ecosystem"] == "Debian:12":
        versions = {
            version
            for version in versions
            if debian_upgrade(package["version"], version)
        }
    return ", ".join(sorted(versions))


def debian_upgrade(installed, fixed):
    status = subprocess.run(
        ["dpkg", "--compare-versions", installed, "lt", fixed], check=False
    ).returncode
    if status not in (0, 1):
        raise ValueError(f"dpkg could not compare {installed!r} with {fixed!r}")
    return status == 0


def findings(sources):
    for source in sources:
        for result in source["packages"]:
            package = result["package"]
            advisories = {entry["id"]: entry for entry in result.get("vulnerabilities", [])}
            for group in result.get("groups", []):
                severity = group.get("max_severity") or "0"
                if float(severity) < 7:
                    continue
                analysis = group.get("experimental_analysis", {})
                for advisory in group["ids"]:
                    if analysis.get(advisory, {}).get("unimportant"):
                        continue
                    fixed = fixed_versions(advisories[advisory], package)
                    yield (
                        package["ecosystem"], package["name"], package["version"],
                        advisory, severity, fixed,
                    )


def main(report_dir):
    scan = json.loads((report_dir / "osv.json").read_text())
    sources = scan["results"]
    has_ffmpeg = any(
        item["package"].get("os_package_name") == "ffmpeg"
        and item["package"]["ecosystem"] == "Debian:12"
        for source in sources
        if source["source"]["path"] == "/var/lib/dpkg/status"
        for item in source["packages"]
    )
    has_workspace = any(
        item["package"]["ecosystem"] == "PyPI"
        for source in sources
        if source["source"]["path"].startswith("/opt/venv/")
        for item in source["packages"]
    )
    if not has_ffmpeg or not has_workspace:
        raise ValueError("Expected a Debian ffmpeg package and Python packages under /opt/venv.")

    rows = sorted(set(findings(sources)))
    with (report_dir / "high-advisories.tsv").open("w", newline="") as output:
        writer = csv.writer(output, delimiter="\t")
        writer.writerow(["ecosystem", "package", "installed", "advisory", "CVSS", "fixed"])
        writer.writerows(rows)

    blocking = [row for row in rows if row[-1]]
    for ecosystem, name, installed, advisory, score, fixed in blocking:
        print(f"{advisory}: {ecosystem} {name} {installed}, CVSS {score}, fixed in {fixed}")
    print(f"{len(rows)} high or critical advisory records. {len(blocking)} have a documented fix.")
    if blocking:
        print("::error title=Image vulnerability policy::Update the affected packages listed above.")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(Path(sys.argv[1])))
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"::error title=Image scanner failure::Unusable OSV image report: {error}", file=sys.stderr)
        sys.exit(2)
