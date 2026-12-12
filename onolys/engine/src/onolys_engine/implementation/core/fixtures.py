"""Packaged synthetic dialogue and recorded model replies of an evaluation, for stub runs.

The shipped fixtures live in `config/evaluations/<name>/fixtures/evaluation/`.
`fixture_transcript` returns the dialogue, and `fixture_reply` answers a request from the
recorded evidence. `fixture_client` uses those replies for every request.
"""

import json
from functools import cache
from typing import Any

from ..llm import DecisionRequest, FixtureClient, FixtureMiss, LLMBadOutput, LLMRequest
from ..utils.constants import DETECT_CLINICIAN_QUESTION, DETECT_CLINICIAN_UNIT
from .clinician_detection import ClinicianDetectionResponse
from .engine import Engine
from .transcript_v1 import Transcript


@cache
def _fixture_data(evaluation: str) -> dict[str, Any]:
    """Load the packaged `transcript.json`, `miti_result.json` and `report_no_rating.json`."""
    folder = Engine.load(evaluation).folder / "fixtures" / "evaluation"
    return {
        name: json.loads((folder / f"{name}.json").read_text())
        for name in ("transcript", "miti_result", "report_no_rating")
    }


def fixture_transcript(evaluation: str) -> Transcript:
    """The synthetic dialogue packaged with the evaluation."""
    return Transcript.model_validate(_fixture_data(evaluation)["transcript"])


def fixture_reply(req: LLMRequest | DecisionRequest, evaluation: str, hint: str = "ok") -> Any:
    """Find only recorded evidence that exists in this request, adapting ids to its turns.

    `hint` `code` or `tips` makes that stage fail with bad output, to exercise failure paths.
    The detection fixture assigns the first speaker the role of clinician, or the
    client when `hint` is `client`."""
    first = "client" if hint == "client" else "clinician"
    if isinstance(req, DecisionRequest):
        if req.unit == DETECT_CLINICIAN_UNIT:
            other = "clinician" if first == "client" else "client"
            return {DETECT_CLINICIAN_QUESTION: {
                "choice": first, "probabilities": {first: 0.9, other: 0.1},
            }}
        raise FixtureMiss("no recorded fixture for classifier decisions")
    if req.response_model is ClinicianDetectionResponse:
        return {"first_speaker_is": first}
    name = req.response_model.__name__ if req.response_model else ""
    if (hint == "code" and name in {"CodeResponse", "GlobalsResponse"}) or (
        hint == "tips" and name == "TipsResponse"
    ):
        return LLMBadOutput("injected fixture failure")
    data = _fixture_data(evaluation)
    recorded = data["miti_result"]["results"][0]
    original = {t["id"]: t["text"] for t in data["transcript"]["turns"]}
    user = json.loads(next(m.content for m in req.messages if m.role == "user"))
    turns = user.get("turns", user.get("clinician_turns", []))

    def quote(source_id: str, text: str) -> dict[str, Any] | None:
        return next(
            (t for t in turns if t["text"] == original.get(source_id) and text in t["text"]), None
        )

    if name == "CodeResponse":
        volleys: dict[str, list[dict]] = {}
        for turn in turns:
            if "volley_id" not in turn:
                continue
            utterances = volleys.setdefault(turn["volley_id"], [])
            utterances.extend(
                {k: i[k] for k in ("quote", "code", "rationale")}
                for i in recorded["instances"]
                if turn["text"] == original.get(i["turn_id"]) and i["quote"] in turn["text"]
            )
        return {"volleys": [{"volley_id": v, "utterances": u} for v, u in volleys.items()]}
    if name == "ReflectionsResponse":
        recorded_label = {i["quote"]: i["code"] for i in recorded["instances"]}
        return {
            "items": [
                {"item": item["item"], "markers": [],
                 "label": recorded_label.get(item["reflection"], "sr")}
                for item in user.get("items", [])
            ]
        }
    if name == "GlobalsResponse":
        return {
            "globals": {
                gid: {
                    "score": g["raw_score"],
                    "reason": g["reason"],
                    "poor_practice_cited": [],
                    "evidence": [
                        {"turn_id": t["turn_id"], "quote": e["quote"]}
                        for e in g["evidence"]
                        if (t := quote(e["turn_id"], e["quote"])) is not None
                    ],
                }
                for gid, g in recorded["globals"].items()
            }
        }
    if name == "TipsResponse":
        return {
            "tips": [
                {
                    **{
                        k: tip[k]
                        for k in (
                            "title",
                            "item_id",
                            "observation",
                            "alternative",
                            "why_it_matters",
                        )
                        if k in tip
                    },
                    "quote": {"turn_id": t["turn_id"], "text": tip["quote"]["text"]},
                }
                for tip in data["report_no_rating"]["tips"]
                if (t := quote(tip["quote"]["turn_id"], tip["quote"]["text"])) is not None
            ]
        }
    raise ValueError("unsupported fixture request")


def fixture_client(evaluation: str, hint: str = "ok") -> FixtureClient:
    """A client that answers every request from the evaluation's recorded evidence."""
    return FixtureClient(replies=lambda req: fixture_reply(req, evaluation, hint))
