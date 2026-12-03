"""Shared model replies for coding, global ratings and evidence-backed tips."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model


def make_code_response_model(codes: list[str]) -> type[BaseModel]:
    """Response model whose `code` enum is the MITI count ids (or null for uncoded)."""
    code_type = Literal[tuple(codes)] | None  # type: ignore[valid-type]
    utterance = create_model(
        "Utterance", quote=(str, ...), code=(code_type, ...), rationale=(str, ...)
    )
    volley = create_model(
        "VolleyCodes",
        volley_id=(str, ...),
        utterances=(list[utterance], ...),  # type: ignore[valid-type]
    )
    return create_model("CodeResponse", volleys=(list[volley], ...))  # type: ignore[valid-type]


def make_part_response_model(codes: list[str]) -> type[BaseModel]:
    """Response model with a plain id and a MITI count code or null for each part."""
    code_type = Literal[tuple(codes)] | None  # type: ignore[valid-type]
    config = ConfigDict(extra="forbid")
    part = create_model(
        "PartCode", __config__=config, id=(str, ...), code=(code_type, ...),
    )
    return create_model(
        "PartResponse",
        __config__=config,
        parts=(list[part], ...),  # type: ignore[valid-type]
    )


def make_globals_response_model(ids: list[str]) -> type[BaseModel]:
    """Response model with one required entry per global id."""
    cited = create_model("Cited", turn_id=(str, ...), quote=(str, ...))
    one = create_model(
        "GlobalRating",
        score=(int, ...),
        reason=(str, ...),
        evidence=(list[cited], ...),  # type: ignore[valid-type]
        poor_practice_cited=(list[cited], ...),  # type: ignore[valid-type]
    )
    holder = create_model("Globals", **{i: (one, ...) for i in ids})  # type: ignore[call-overload]
    return create_model("GlobalsResponse", globals=(holder, ...))


# Docstrings on these reply classes would change the schemas sent to the model.
# The judge's reason for finding a sign of a complex reflection.
class _Marker(BaseModel):
    marker: str
    reason: str


_REFLECTIONS_DOC = (
    "The reflection judge's reply: per item, the complex-reflection markers found, then sr/cr."
)


def make_reflections_response_model(labels: list[str]) -> type[BaseModel]:
    """The reflection judge's reply: per item, the complex-reflection markers found, then one
    label from `labels` (the protocol's reflection group)."""
    reflection = create_model(
        "_Reflection", item=(int, ...), markers=(list[_Marker], ...),
        label=(Literal[tuple(labels)], ...),  # type: ignore[valid-type]
    )
    return create_model(
        "ReflectionsResponse", __doc__=_REFLECTIONS_DOC,
        items=(list[reflection], ...),  # type: ignore[valid-type]
    )


# The transcript excerpt a coaching suggestion cites as evidence.
class _Quote(BaseModel):
    turn_id: str
    text: str


# A coaching suggestion tied to a scoring item and a transcript excerpt.
class Proposal(BaseModel):  # noqa: D101
    title: str | None = None
    item_id: str
    observation: str
    quote: _Quote
    alternative: str
    why_it_matters: str


# The collection of coaching suggestions awaiting evidence and tone checks.
class TipsResponse(BaseModel):  # noqa: D101
    tips: list[Proposal]


def make_oneshot_response_model(codes: list[str], globals_: list[str]) -> type[BaseModel]:
    """One reply, ordered as coding, global ratings, then tips."""
    code = make_code_response_model(codes)
    ratings = make_globals_response_model(globals_)
    return create_model(
        "OneshotResponse",
        volleys=(code.model_fields["volleys"].annotation, ...),
        globals=(ratings.model_fields["globals"].annotation, ...),
        tips=(TipsResponse.model_fields["tips"].annotation, ...),
    )
