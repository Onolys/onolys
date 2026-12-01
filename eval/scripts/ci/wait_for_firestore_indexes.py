"""Wait for the deployed eval composite indexes to serve queries."""

import argparse
import json
import subprocess
from pathlib import Path
from time import monotonic, sleep

WAIT_SECONDS = 300
POLL_INTERVAL_SECONDS = 15
POLL_REQUEST_SECONDS = 30


def load_config(firebase_config: Path) -> tuple[str, list[dict]]:
    firestore = json.loads(firebase_config.read_text())["firestore"]
    indexes_file = firebase_config.parent / firestore["indexes"]
    return firestore.get("database", "(default)"), json.loads(indexes_file.read_text())["indexes"]


def pending_indexes(project: str, database: str, expected: list[dict], actual: list[dict]) -> list[str]:
    pending = []
    for index in expected:
        collection = index["collectionGroup"]
        scope = index["queryScope"]
        api_scope = index.get("apiScope", "ANY_API")
        fields = index["fields"]
        # Firestore appends the document name using the last field's direction, or ASCENDING for non-directional fields.
        if fields[-1]["fieldPath"] != "__name__":
            fields = [*fields, {"fieldPath": "__name__", "order": fields[-1].get("order", "ASCENDING")}]
        prefix = f"projects/{project}/databases/{database}/collectionGroups/{collection}/indexes/"
        states = {
            deployed.get("state", "UNKNOWN")
            for deployed in actual
            if deployed["name"].startswith(prefix)
            and deployed["queryScope"] == scope
            and deployed.get("apiScope", "ANY_API") == api_scope
            and deployed["fields"] == fields
        }
        if "READY" not in states:
            status = ", ".join(sorted(states)) if states else "missing"
            pending.append(f"{collection} ({scope}) {json.dumps(index['fields'])}: {status}")
    return pending


def wait_for_indexes(project: str, database: str, expected: list[dict]) -> None:
    command = [
        "gcloud", "firestore", "indexes", "composite", "list",
        "--project", project, "--database", database, "--format=json", "--quiet",
    ]
    pending = pending_indexes(project, database, expected, [])
    deadline = monotonic() + WAIT_SECONDS
    while pending and (remaining := deadline - monotonic()) > 0:
        result = subprocess.run(
            command,
            check=True,
            stdout=subprocess.PIPE,
            text=True,
            timeout=min(POLL_REQUEST_SECONDS, remaining),
        )
        pending = pending_indexes(project, database, expected, json.loads(result.stdout))
        if pending:
            print("Waiting for Firestore composite indexes:\n" + "\n".join(pending), flush=True)
            sleep(max(0, min(POLL_INTERVAL_SECONDS, deadline - monotonic())))
    if pending:
        raise TimeoutError(f"Firestore indexes did not become READY in {project}/{database}:\n" + "\n".join(pending))
    print(f"All {len(expected)} Firestore composite indexes are READY in {project}/{database}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    database, indexes = load_config(args.config)
    wait_for_indexes(args.project, database, indexes)


if __name__ == "__main__":
    main()
