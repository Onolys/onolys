"""Report documents (`sessions/{sid}/reports/{id}`) and their named operations."""

from datetime import datetime
from typing import Any

from pydantic import Field

from onolys_api.external.firestore.doc import BlobPointer, Doc, utcnow
from onolys_api.external.firestore.store import (
    Db,
    NotFoundError,
    get_doc,
    query,
)
from onolys_api.external.gcs import blobs as blob_data
from onolys_api.utils import constants as c
from onolys_api.utils import paths


class ReportDoc(Doc):
    """A published coding result with payload stored inline or in object storage."""
    version: int
    run_id: str
    report: dict[str, Any] | None = None  # None when stored out of line (pointer set)
    pointer: BlobPointer | None = None
    report_schema_version: str = ""
    created_at: datetime = Field(default_factory=utcnow)


def _resolve_report(db: Db, doc: ReportDoc, resolve: bool) -> ReportDoc:
    """Load an out-of-line payload only when the caller needs its contents."""
    if resolve and doc.pointer is not None:
        doc.report = blob_data.unpack(db.blobs, doc.pointer)
    return doc


def get_report(db: Db, uid: str, sid: str, report_id: str, resolve: bool = True) -> ReportDoc:
    """Read one owned result by document ID, with optional payload loading."""
    return _resolve_report(
        db, get_doc(db, paths.child(sid, c.REPORTS_COLLECTION, report_id), ReportDoc, uid), resolve
    )


def get_report_by_version(
    db: Db, uid: str, sid: str, version: int, resolve: bool = True
) -> ReportDoc:
    """Find an owned result by its publication number or raise when it is missing."""
    page = query(
        db,
        paths.child_collection(sid, c.REPORTS_COLLECTION),
        ReportDoc,
        uid,
        where=(("version", "==", version),),
        limit=1,
    )
    if not page.items:
        raise NotFoundError()
    return _resolve_report(db, page.items[0], resolve)


def list_reports(db: Db, uid: str, sid: str) -> list[ReportDoc]:
    """Read publication metadata in version order without loading report bodies."""
    return sorted(
        query(
            db,
            paths.child_collection(sid, c.REPORTS_COLLECTION),
            ReportDoc,
            uid,
            projection=["version", "run_id", "created_at", "report_schema_version"],
        ).items,
        key=lambda r: r.version,
    )
