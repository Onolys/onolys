"""Firestore document IDs are filled on read and excluded from writes."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel


def utcnow() -> datetime:
    """Current time with an explicit UTC offset for stored timestamps."""
    return datetime.now(UTC)


class Doc(BaseModel):
    """Base record whose ID comes from the snapshot rather than the stored fields."""
    id: str = ""

    def to_store(self) -> dict[str, Any]:
        """Dump the record as Python values, omitting the ID held in the Firestore path."""
        return self.model_dump(mode="python", exclude={"id"})


class BlobPointer(BaseModel):
    """Firestore holds this instead of an object larger than 500 KB."""

    key: str
    uri: str
    size_bytes: int
