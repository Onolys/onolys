"""Firestore document IDs are filled on read and excluded from writes."""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Doc(BaseModel):
    id: str = ""

    def to_store(self) -> dict[str, Any]:
        return self.model_dump(mode="python", exclude={"id"})


class BlobPointer(BaseModel):
    """Firestore holds this instead of an object larger than 500 KB."""

    key: str
    uri: str
    size_bytes: int
