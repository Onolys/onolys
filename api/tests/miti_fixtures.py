"""Engine fixtures for the real-adapter api tests, read from the MITI evaluation's packaged data
and the one stub client (`FixtureClient`) answering the code, globals and tips calls from them."""

import json
from typing import Any

from engine_data import FIXTURES
from onolys_engine import FixtureClient, Transcript

EVALUATION = FIXTURES / "evaluation"


def call_record(**fields) -> dict:
    """One `MetricsCollector.records` entry, for tests that need a call already recorded."""
    return {
        "tier": "mid", "unit": "u", "model": "fixture", "input_tokens": 0, "output_tokens": 0,
        "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": None, "latency_ms": 1.0,
        "attempts": 1, "ok": True, "error_kind": None, **fields,
    }


def load(name: str) -> Any:
    return json.loads((EVALUATION / name).read_text(encoding="utf-8"))


TRANSCRIPT = Transcript.model_validate(load("transcript.json"))
RESULT = load("miti_result.json")
REPORT = load("report_no_rating.json")
SUBJECT = load("speaker_map.json")["subject"]
RUN = RESULT["results"][0]


def _code_reply(req) -> dict:
    user = json.loads(next(m.content for m in req.messages if m.role == "user"))
    volleys = []
    batch = {}
    for turn in user["turns"]:
        if "volley_id" in turn:
            batch.setdefault(turn["volley_id"], []).append(turn["text"])
    for volley_id, texts in batch.items():
        turns = {t.id for t in TRANSCRIPT.turns if t.text in texts}
        volleys.append({
            "volley_id": volley_id,
            "utterances": [
                {"quote": i["quote"], "code": i["code"], "rationale": i["rationale"]}
                for i in RUN["instances"] if i["turn_id"] in turns
            ],
        })
    return {"volleys": volleys}


def _globals_reply() -> dict:
    return {"globals": {
        gid: {
            "score": g["raw_score"], "reason": g["reason"],
            "evidence": [{"turn_id": e["turn_id"], "quote": e["quote"]} for e in g["evidence"]],
            "poor_practice_cited": [],
        }
        for gid, g in RUN["globals"].items()
    }}


def _tips_reply() -> dict:
    return {"tips": [
        {**{k: t[k] for k in ("title", "item_id", "observation", "alternative", "why_it_matters")
            if k in t},
         "quote": {"turn_id": t["quote"]["turn_id"], "text": t["quote"]["text"]}}
        for t in REPORT["tips"]
    ]}


def patch_engine(monkeypatch, failures=(), tips_failure=None):
    """Make the real adapter's LLM a `FixtureClient` that answers from the fixtures.

    `failures` are raised one per coding call first; returns a counter dict (`code`, `tips`)."""
    from onolys_api.adapters import real

    calls = {"code": 0, "tips": 0}
    pending = list(failures)

    def replies(req):
        name = req.response_model.__name__
        if name == "CodeResponse":
            calls["code"] += 1
            return pending.pop(0) if pending else _code_reply(req)
        if name == "GlobalsResponse":
            return _globals_reply()
        calls["tips"] += 1
        return tips_failure if tips_failure is not None else _tips_reply()

    monkeypatch.setattr(real, "_llm_from_routes", lambda routes: FixtureClient(replies=replies))
    return calls
