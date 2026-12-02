"""Equivalence of the pipeline engine with the MITI behaviour it replaced.

The baselines in `tests/fixtures/equivalence/` were captured once on the old packages: every
provider payload the old code sent for each case, the masked report and the aggregate. The new
code is compared at its one seam, the requests `FixtureClient` received: messages flattened to
`(role, text, cache)` with the same normalization, plus the code-call warm-up order. Replies come
from `responses/<fixture>.json` (`{call_tag: reply}`, run 0 tags); each is stored in a temporary
fixture dir under the key of the request the baseline says is sent, so any request that differs
from the baseline misses its fixture and fails.
"""

import json
import re
from pathlib import Path

from onolys_engine import Engine, RunOptions, RunRequest, Transcript
from onolys_engine.implementation.llm import FixtureClient, LLMRequest, Message
from onolys_engine.implementation.steps.common.replies import (
    TipsResponse,
    make_reflections_response_model,
)
from onolys_engine.implementation.steps.common.replies import make_code_response_model as code_model
from onolys_engine.implementation.steps.common.replies import (
    make_globals_response_model as globals_model,
)

TESTS = Path(__file__).resolve().parents[1]
OUT = TESTS / "fixtures" / "equivalence"
RESPONSES = OUT / "responses"
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "miti"
REQUEST_ID = "req-equivalence"
SPEAKER_MAP = {"subject": "A", "other": "B"}

# case -> (fixture, n_runs)
CASES = {
    "good_practice": ("good_practice", 1),
    "good_practice_n3": ("good_practice", 3),
    "poor_practice": ("poor_practice", 1),
    "batch_edge": ("batch_edge", 1),
    "reflection_answer": ("reflection_answer", 1),
}
FIXTURES = ("good_practice", "poor_practice", "batch_edge")

# test_golden.py's mask: run provenance and environment, not coding output.
VOLATILE_TOP = ("created_at", "request_id", "run_info")
VOLATILE_HEADER = ("code_version", "params", "models", "preset", "stt")

_KIND_BY_SCHEMA = {"CodeResponse": "miti_code", "GlobalsResponse": "miti_globals",
                   "TipsResponse": "tips", "ReflectionsResponse": "miti_reflections"}
_SCHEMA_BY_KIND = {
    "miti_code": code_model(["x"]), "miti_globals": globals_model(["x"]), "tips": TipsResponse,
    "miti_reflections": make_reflections_response_model(["sr", "cr"]),
}


def masked(report: dict) -> dict:
    """The report without run provenance. The protocol's content hash changes by design (the
    protocol moved into its own folder), so it is masked too."""
    out = {k: v for k, v in report.items() if k not in VOLATILE_TOP}
    out["header"] = {k: v for k, v in report["header"].items() if k not in VOLATILE_HEADER}
    out["header"]["protocol"] = {**report["header"]["protocol"], "pack_hash": "<hash>"}
    return out


def baseline(case: str) -> dict:
    return json.loads((OUT / f"{case}.json").read_text("utf-8"))


def _run0_tag(tag: str) -> str:
    return re.sub(r":r\d+", ":r0", tag)


def baseline_messages(payload: dict) -> list[Message]:
    """The messages of a baseline provider payload (system blocks become system messages)."""
    out = []
    for m in payload["messages"]:
        blocks = m["content"] if isinstance(m["content"], list) else [{"text": m["content"]}]
        out += [Message(m["role"], b["text"], cache="cache_control" in b) for b in blocks]
    return out


def _kind(payload: dict) -> str:
    return payload["call_tag"].split(":")[0]


def normalized(kind: str, messages: list[Message]) -> str:
    return json.dumps([kind, [[m.role, m.content, m.cache] for m in messages]],
                      ensure_ascii=False)


def fixture_dir(case: str, directory: Path) -> Path:
    """Write the reply for every request the baseline sent, under its `FixtureClient` key."""
    replies = json.loads((RESPONSES / f"{CASES[case][0]}.json").read_text("utf-8"))
    for p in baseline(case)["payloads"]:
        req = LLMRequest(baseline_messages(p), response_model=_SCHEMA_BY_KIND[_kind(p)])
        reply = replies[_run0_tag(p["call_tag"])]
        (directory / f"{FixtureClient.key_for(req)}.json").write_text(json.dumps(reply), "utf-8")
    return directory


async def run_case(case: str, directory: Path) -> tuple[dict, FixtureClient]:
    """Run the pipeline on the fixture's replies; return the engine result and the client."""
    fixture, n_runs = CASES[case]
    import yaml

    spec = yaml.safe_load((FIX / "expected.yaml").read_text("utf-8"))["fixtures"][fixture]
    transcript = Transcript.model_validate(json.loads((FIX / spec["transcript"]).read_text("utf-8")))
    client = FixtureClient(fixture_dir(case, directory))
    request = RunRequest(
        transcript=transcript, speaker_map=SPEAKER_MAP, change_goal=spec["change_goal"],
        n_runs=n_runs,
    )
    result = await Engine.load("miti").run(
        request, RunOptions(llm=client, request_id=REQUEST_ID)
    )
    return result, client


def received_normalized(client: FixtureClient) -> list[str]:
    return sorted(
        normalized(_KIND_BY_SCHEMA[r.response_model.__name__], r.messages) for r in client.received
    )


def baseline_normalized(case: str) -> list[str]:
    return sorted(normalized(_kind(p), baseline_messages(p)) for p in baseline(case)["payloads"])


def warm_up(client: FixtureClient) -> dict:
    """Code calls that started before / after the first code call returned."""
    code = [i for i, r in enumerate(client.received) if r.response_model.__name__ == "CodeResponse"]
    first = code[0]
    done = client.events.index(("end", first))
    before = [i for kind, i in client.events[:done] if kind == "start" and i in code and i != first]
    after = [i for kind, i in client.events[done:] if kind == "start" and i in code]
    return {"first_is_earliest": first == min(code), "before": len(before), "after": len(after)}


def baseline_warm_up(case: str) -> dict:
    w = baseline(case)["warm_up"]
    return {"first_is_earliest": True, "before": len(w["started_before_first_returned"]),
            "after": len(w["started_after_first_returned"])}
