"""Helpers shared by the Firestore source adapters."""

from __future__ import annotations

from datetime import datetime


def iso(value) -> str | None:
    """ISO text of a Firestore timestamp, or None."""
    return value.isoformat() if isinstance(value, datetime) else None
