"""Serve versioned release notes from the installed engine."""

from typing import Annotated, Literal

import onolys_engine
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, BeforeValidator

router = APIRouter(prefix="/v1/engine")

# Parse the query text as an integer without coercing decimal strings like "3.0".
Version = Annotated[int, BeforeValidator(int)]


class ChangelogLine(BaseModel):
    """One release note tagged as an engine or protocol change."""

    tag: Literal["Engine", "Protocol"]
    text: str


class ChangelogEntry(BaseModel):
    """A dated release and the changes it introduced."""

    version: int
    date: str
    lines: list[ChangelogLine]


class ChangelogResponse(BaseModel):
    """The installed engine version and the release notes in the requested range."""

    installed: int
    entries: list[ChangelogEntry]


@router.get("/changelog")
def engine_changelog(after: Version, upto: Version) -> ChangelogResponse:
    """Get the installed version and release notes with `after` exclusive and `upto` inclusive."""
    if after >= upto:
        raise HTTPException(status_code=422, detail="after must be less than upto")

    return ChangelogResponse(
        installed=onolys_engine.engine_version(),
        entries=[
            ChangelogEntry(
                version=entry.version,
                date=entry.date,
                lines=[ChangelogLine(tag=tag, text=text) for tag, text in entry.lines],
            )
            for entry in onolys_engine.changelog()
            if after < entry.version <= upto
        ],
    )
