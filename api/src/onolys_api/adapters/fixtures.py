"""Replay packaged synthetic dialogue and recorded model replies through the real engine."""

import json
from functools import cache
from typing import Any

from onolys_engine import LLMBadOutput, LLMClient, LLMConfig, LLMRequest, make_client

from onolys_api.engines import miti_engine

FAIL_CODE = "[fail:code]"
FAIL_TIPS = "[fail:tips]"
FAIL_NO_SPEECH = "[fail:no_speech]"
FAIL_SPEAKERS = "[fail:speakers_not_separated]"
FAIL_TRANSCRIPTION = "[fail:transcription_failed]"
STUB_HINT_KEY = "stub_hint"


def stub_hint(title: str | None) -> str:
    """Reduce a local failure marker to one non-sensitive fixture option."""
    for marker, hint in (
        (FAIL_NO_SPEECH, "no_speech"),
        (FAIL_SPEAKERS, "one_speaker"),
        (FAIL_TRANSCRIPTION, "transcription_failed"),
        (FAIL_CODE, "code"),
        (FAIL_TIPS, "tips"),
    ):
        if marker in (title or ""):
            return hint
    return "ok"


@cache
def fixture_data() -> dict[str, Any]:
    folder = miti_engine().folder / "fixtures" / "evaluation"
    return {
        name: json.loads((folder / f"{name}.json").read_text())
        for name in ("transcript", "miti_result", "report_no_rating")
    }


def fixture_reply(req: LLMRequest, hint: str = "ok") -> Any:
    """Find only recorded evidence that exists in this request, adapting ids to its turns."""
    name = req.response_model.__name__ if req.response_model else ""
    if (hint == "code" and name in {"CodeResponse", "GlobalsResponse"}) or (
        hint == "tips" and name == "TipsResponse"
    ):
        return LLMBadOutput("injected fixture failure")
    data = fixture_data()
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


def fixture_client(preset: str | None, hint: str = "ok") -> LLMClient:
    return make_client(
        LLMConfig(llm_mode="stub", preset=preset), replies=lambda req: fixture_reply(req, hint)
    )
