"""A small generic protocol and evaluation folder, and a `State` builder for step tests."""

import json
from pathlib import Path

from onolys_engine.implementation.core.request import ProtocolInfo, RunRequest
from onolys_engine.implementation.core.state import RunCtx, State
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.llm import FixtureClient

DEMO_DATA = {
    "pack_format": "0.0.1",
    "id": "demo",
    "version": "1.0.0",
    "speaker_roles": {"subject": "clinician", "other": "client"},
    "fewshot": {"fewshot/code.json": "[]", "fewshot/globals.json": "[]"},
    "items": [
        {
            "id": "g1", "kind": "global", "label": "Global one", "definition": "d",
            "scale": {"min": 1, "max": 5, "default": 3}, "evidence_min": 2,
            "caps": [{"max": 3, "when": "poor_practice_cited", "source": "manual p. 1"}],
        },
        {"id": "g2", "kind": "global", "label": "Global two", "definition": "d",
         "scale": {"min": 1, "max": 5, "default": 3}, "evidence_min": 1},
        {"id": "a", "kind": "count", "label": "A", "definition": "d", "examples": ["x"]},
        {"id": "b", "kind": "count", "label": "B", "definition": "d", "examples": []},
        {"id": "c", "kind": "count", "label": "C", "definition": "d", "examples": []},
    ],
    "rules": [
        {"kind": "one_code_per_utterance"},
        {"kind": "max_per_unit", "unit": "volley", "code": "any", "n": 1},
        {"kind": "exclusive_group", "unit": "volley", "codes": ["b", "c"], "precedence": ["c", "b"]},
    ],
    "summaries": [
        {"id": "s1", "label": "Mean", "expr": "(a+b)/2", "format": "0.0",
         "reference": {"fair": 1.0, "good": 2.0, "direction": "higher_better"}},
    ],
}
DEMO = ProtocolInfo(id="demo", version="1.0.0", hash="demohash", data=DEMO_DATA)

PROMPTS = {
    "prompts/code.md": "code system\n\n{{codes}}\n\n{{fewshot_code}}",
    "prompts/globals.md": "globals system\n\n{{globals}}\n\n{{fewshot_globals}}",
    "prompts/tips.md": "tips system\n\n{{items}}",
}


def demo_folder(root: Path, **override: str) -> Path:
    """An evaluation folder with prompt and few-shot files for the demo protocol."""
    for name, body in {**PROMPTS, **override}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return root


def make_state(
    folder: Path, *, llm=None, protocol: ProtocolInfo = DEMO, transcript: Transcript | None = None,
    metrics=None, deadline=None, **request,
) -> State:
    transcript = transcript or Transcript(turns=[{"id": "t0", "speaker": "A", "text": "hi"}])
    ctx = RunCtx(
        llm=llm if llm is not None else FixtureClient(), metrics=metrics, request_id="req-1",
        protocol=protocol, folder=folder, deadline=deadline,
    )
    return State(
        request=RunRequest(transcript=transcript, **request), transcript=transcript, ctx=ctx
    )


def user_json(req) -> dict:
    """The JSON payload of a request's last (user) message."""
    return json.loads(req.messages[-1].content)
