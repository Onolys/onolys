"""Create and inspect synthetic eval records through the Firestore emulator."""

from datetime import UTC, datetime, timedelta


def list_runs(repository, limit=100):
    """Read the stored runs without user access filtering for fixture assertions."""
    snapshots = repository.runs.order_by("created_at", direction="DESCENDING").limit(limit)
    return {snapshot.id: snapshot.to_dict() for snapshot in snapshots.stream()}


def admit_test_cell(repository, cell):
    """Give the test tick a lease so it can use the production cell admission path."""
    owner = "test-tick"
    expires = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    repository.update_run(cell.eval_run_id, {"tick_owner": owner, "tick_lease_until": expires})
    try:
        return repository.admit_cell(cell.eval_run_id, owner, cell)
    finally:
        repository.release_tick(cell.eval_run_id, owner)
