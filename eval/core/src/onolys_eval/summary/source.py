"""Read-side interface the compare calculations depend on.

The protocol lives in core because the pure summary code is typed against it and must be
testable with no cloud: the backend implements it over the eval-run `eval_view`/Firestore/GCS, tests
run the same implementation over stores seeded from synthetic fixtures
(`backend/tests/helpers/compare_seed.py`). Methods return the plain eval-owned documents (dicts), never storage pointers. An unknown id raises
`SourceNotFound`.
"""
from typing import Any, Protocol, runtime_checkable


class SourceNotFound(LookupError):
    """The eval run, session, run, report, transcript or gold document does not exist."""


@runtime_checkable
class EvalRunSource(Protocol):
    """Read-side contract for fetching resolved eval documents used in comparisons."""
    def eval_run(self, eval_run_id: str) -> dict[str, Any]:
        """One eval run: {name, dataset_id, status, cancelled_at, session_set_hash, session_count,
        sessions[{session_id, dataset_session_id, gold_sha256, transcript_sha256}],
        combo{combo_key, engine, provider, litellm_id, effort}, repeats, progress}."""

    def cells(self, eval_run_id: str) -> list[dict[str, Any]]:
        """`eval_view.list_cells` shape, all attempts, ordered session -> plan -> attempt:
        {sid, dataset_session_id, engine, combo_key, repeat, attempt, run_id, status, started,
        ended, error, run_info{usage, cost_usd_est}, gold_ref}."""

    def run_doc(self, sid: str, run_id: str) -> dict[str, Any]:
        """Eval cell with pinned route, transcript hash and span metadata."""

    def report(self, sid: str, run_id: str) -> dict[str, Any]:
        """Report envelope with the pointer resolved (`report` always inline)."""

    def transcript(self, sid: str) -> dict[str, Any]:
        """Pinned transcript with its canonical hash and content."""

    def gold(self, sha256: str) -> dict[str, Any]:
        """Gold JSON stored at eval bucket `gold/<sha256>`."""

    def dataset_info(self, dataset_id: str | None) -> dict[str, Any]:
        """{label_coverage: {counts, globals, line_labels} | None, dataset_notes: [str]} from the
        uploaded dataset manifest; coverage None when the dataset or its coverage is unknown."""


@runtime_checkable
class PriceLookup(Protocol):
    """Cost estimation contract for applying model rates to recorded usage."""
    def estimate(self, usage: dict[str, Any], model: str) -> Any:
        """Object with `.cost_usd: float | None` (None = unknown price, never 0)."""
