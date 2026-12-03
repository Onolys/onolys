"""Models for `transcript.v1.schema.json` that depend only on Pydantic."""

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TranscriptTurn(BaseModel):
    """One turn, in the order it appears in the transcript."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"\S")
    speaker: str = Field(min_length=1, pattern=r"\S")
    role: str | None = Field(
        default=None, json_schema_extra={"enum": ["clinician", "client", None]}
    )
    text: str = Field(min_length=1, pattern=r"\S")
    start_ms: int | None = None
    end_ms: int | None = None

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str | None) -> str | None:
        """Accept clinician, client or an unset role and reject any other label."""
        if value is not None and value not in ("clinician", "client"):
            raise ValueError("role must be clinician, client, or null")
        return value

    @model_validator(mode="after")
    def ordered_times(self):
        """Allow absent timestamps and reject an end before the start when both are present."""
        if self.start_ms is not None and self.end_ms is not None and self.start_ms > self.end_ms:
            raise ValueError("start_ms must be less than or equal to end_ms")
        return self


class Transcript(BaseModel):
    """The transcript shape shared by upload, transcription, and coding."""

    model_config = ConfigDict(extra="forbid")

    language: str | None = "en"
    duration_ms: int | None = None
    turns: list[TranscriptTurn]

    @model_validator(mode="after")
    def unique_ids(self):
        """Reject duplicate turn labels so a quote can identify one transcript turn."""
        ids = [turn.id for turn in self.turns]
        if len(ids) != len(set(ids)):
            raise ValueError("turn ids must be unique")
        return self
