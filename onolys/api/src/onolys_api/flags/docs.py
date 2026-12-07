"""The hand-edited Firestore flag document, read tolerantly."""

from typing import Any

from pydantic import field_validator

from onolys_api.external.firestore.doc import Doc


class FlagDoc(Doc):
    """One flag as typed in the console: a switch and an optional email list.

    Every field is optional and a wrong type reads as absent, so a typo reads as off instead of
    failing the read. Emails are lowercased and stripped. Unknown fields are ignored.
    """

    enabled: bool | None = None
    memberOf: list[str] = []  # noqa: N815 — the Firestore field name, typed by hand in the console

    @field_validator("enabled", mode="before")
    @classmethod
    def _only_bool(cls, value: Any) -> bool | None:
        """Keep a real boolean; anything else counts as unset."""
        return value if isinstance(value, bool) else None

    @field_validator("memberOf", mode="before")
    @classmethod
    def _emails(cls, value: Any) -> list[str]:
        """Normalize string entries of a list; a non-list or non-string entry is ignored."""
        if not isinstance(value, list):
            return []
        return [v.strip().lower() for v in value if isinstance(v, str) and v.strip()]
