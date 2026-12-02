"""Re-key the recorded golden replies offline and re-pin the golden report's provenance.

Run from the repo root:  uv run --package onolys-engine python engine/tools/regen_goldens.py

The engine runs the good_practice fixture against a client that records the requests it
receives; the reply files in `tests/fixtures/miti/golden/good_practice/` are then stored under
the key of the request each answers (`FixtureClient.key_for`), reusing the response bytes. No
model is called.
`--responses` supplies `{unit: response}` (a code batch's unit like `v1-v25`, or `globals`) after
hand edits when volleys merge or batches change. Every reply is validated against its schema
and every code quote must sit inside its volley. Unchanged bytes are never rewritten.

The golden report is rebuilt only when the coding content is identical (provenance may differ:
pack hash, prompt hashes, route keys); anything else needs a deliberate rebaseline.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from helpers.equivalence import masked  # noqa: E402

from onolys_engine import Engine, RunOptions, RunRequest, Transcript  # noqa: E402
from onolys_engine.implementation.llm import FixtureClient, LLMRequest  # noqa: E402
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR  # noqa: E402

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "miti"
GOLD = FIX / "golden" / "good_practice"
REPORT = EVALUATIONS_DIR / "miti" / "fixtures" / "evaluation" / "report_no_rating.json"
SPEAKER_MAP = {"subject": "A", "other": "B"}
REQUEST_ID = "req-golden"
CODE_VERSION = "fixture-build"
GOAL = "walk more during the working week"


def golden_tips(report: dict) -> list[dict]:
    return [
        {**t, "quote": {"turn_id": t["quote"]["turn_id"], "text": t["quote"]["text"]}}
        for t in report["tips"]
    ]


def _user(req: LLMRequest) -> dict:
    return json.loads(req.messages[-1].content)


def _kind(req: LLMRequest) -> str:
    return {"CodeResponse": "code", "GlobalsResponse": "globals", "TipsResponse": "tips",
            "ReflectionsResponse": "reflections"}[
        req.response_model.__name__
    ]


def _validate(req: LLMRequest, response: dict) -> None:
    req.response_model.model_validate(response)
    if _kind(req) != "code":
        return
    batch = {}
    for turn in _user(req)["turns"]:
        if "volley_id" in turn:
            batch.setdefault(turn["volley_id"], []).append(turn)
    ids = [v["volley_id"] for v in response["volleys"]]
    if sorted(ids) != sorted(batch):
        raise ValueError(f"{req.unit}: volley ids changed; provide --responses with edited stubs")
    for volley in response["volleys"]:
        turns = batch[volley["volley_id"]]
        for u in volley["utterances"]:
            if not u["quote"] or not any(u["quote"] in t["text"] for t in turns):
                raise ValueError(f"{req.unit}: quote does not locate inside its volley")


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


async def _run(replies, report: dict):
    """One engine run on good_practice; returns (result, the client with `received`)."""
    transcript = Transcript.model_validate(
        json.loads((FIX / "good_practice.json").read_text(encoding="utf-8"))
    )
    client = FixtureClient(replies=replies)
    request = RunRequest(
        transcript=transcript, speaker_map=SPEAKER_MAP, change_goal=GOAL, code_version=CODE_VERSION
    )
    result = await Engine.load("miti").run(
        request, RunOptions(llm=client, request_id=REQUEST_ID)
    )
    return result, client


def regenerate(*, responses: Path | None = None) -> list[Path]:
    """Plan and validate everything, then write only changed files; return changed paths."""
    overrides = json.loads(responses.read_text()) if responses else {}
    old = {p: json.loads(p.read_text()) for p in GOLD.glob("*.json")}
    stubs = {
        "code": sorted(
            (v for v in old.values() if "volleys" in v),
            key=lambda v: min(int(x["volley_id"].removeprefix("v")) for x in v["volleys"]),
        ),
        "globals": [v for v in old.values() if "globals" in v],
        "reflections": [v for v in old.values() if "items" in v],
    }
    report = json.loads(REPORT.read_text())
    code_seen = 0
    chosen: dict[str, dict] = {}  # unit -> response

    def reply(req: LLMRequest):
        nonlocal code_seen
        kind = _kind(req)
        if kind == "tips":
            return {"tips": golden_tips(report)}
        if req.unit in chosen:
            return chosen[req.unit]
        if req.unit in overrides:
            response = overrides[req.unit]
        elif kind == "globals" and stubs["globals"]:
            response = stubs["globals"][0]
        elif kind == "reflections" and stubs["reflections"]:
            response = stubs["reflections"][0]
        elif kind == "code" and code_seen < len(stubs["code"]):
            response = stubs["code"][code_seen]
            code_seen += 1
        else:
            raise ValueError(f"{req.unit}: new request needs a hand-authored --responses stub")
        _validate(req, response)  # raised inside the run, before anything is written
        chosen[req.unit] = response
        return response

    result, client = asyncio.run(_run(reply, report))
    planned: dict[Path, bytes] = {}
    for req in client.received:
        if _kind(req) == "tips":
            continue
        response = chosen[req.unit]
        target = GOLD / f"{FixtureClient.key_for(req)}.json"
        original = next((p for p, payload in old.items() if payload == response), None)
        planned[target] = original.read_bytes() if original else _json_bytes(response)  # keep bytes
    new_report = {**result.output, "created_at": report["created_at"]}
    if masked(new_report) != masked(report):
        raise ValueError("coding content of the golden report changed: rebaseline deliberately")
    planned[REPORT] = _json_bytes(new_report)
    changed = []
    for path, content in planned.items():
        if not path.exists() or path.read_bytes() != content:
            path.write_bytes(content)
            changed.append(path)
    for path in old.keys() - set(planned):
        path.unlink()
        changed.append(path)
    return changed


def regenerate_oneshot(
    evaluation: str = "oneshot-single", *, output: Path | None = None,
) -> list[Path]:
    """Record a one-shot variant's payloads and report from verified MITI fixture replies."""
    recorded = [json.loads(p.read_text()) for p in GOLD.glob("*.json")]
    codes = [r for r in recorded if "volleys" in r]
    codes.sort(key=lambda r: int(r["volleys"][0]["volley_id"].removeprefix("v")))
    report = json.loads(REPORT.read_text())
    response = {
        "volleys": [v for r in codes for v in r["volleys"]],
        "globals": next(r["globals"] for r in recorded if "globals" in r),
        "tips": golden_tips(report),
    }

    def reply(req):
        return {key: response[key] for key in req.response_model.model_fields}

    async def run():
        client = FixtureClient(replies=reply)
        result = await Engine.load(evaluation).run(
            RunRequest(
                transcript=Transcript.model_validate_json((FIX / "good_practice.json").read_text()),
                speaker_map=SPEAKER_MAP, change_goal=GOAL, code_version=CODE_VERSION,
            ), RunOptions(llm=client, request_id=(
                "req-oneshot" if evaluation == "oneshot-single" else "req-oneshot-split")),
        )
        return result, client.received

    result, requests = asyncio.run(run())
    output = output or (
        Path(__file__).resolve().parents[1] / "tests/golden" / evaluation.replace("-", "_")
    )
    payloads = [{
        "messages": [[m.role, m.content, m.cache] for m in req.messages],
        "schema": req.response_model.model_json_schema(),
        "max_tokens": req.max_tokens,
    } for req in requests]
    payload = {**(payloads[0] if evaluation == "oneshot-single" else {"requests": payloads}),
               "report": {**result.output, "created_at": report["created_at"]}}
    planned = {output / "good_practice.json": _json_bytes(payload)}
    for req in requests:
        raw = reply(req)
        req.response_model.model_validate(raw)
        if evaluation == "oneshot-split":
            _validate(req, raw)
        planned[output / "recorded" / f"{FixtureClient.key_for(req)}.json"] = _json_bytes(raw)
    changed = []
    for path, content in planned.items():
        if not path.exists() or path.read_bytes() != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            changed.append(path)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--responses", type=Path, help="JSON object {unit: response} of hand-edited stubs"
    )
    parser.add_argument(
        "--evaluation", choices=["miti", "oneshot-single", "oneshot-split"], default="miti",
    )
    args = parser.parse_args()
    changed = (regenerate(responses=args.responses) if args.evaluation == "miti"
               else regenerate_oneshot(args.evaluation))
    print("\n".join(str(p) for p in changed) if changed else "No changes.")


if __name__ == "__main__":
    main()
