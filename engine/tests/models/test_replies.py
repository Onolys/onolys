"""Model replies share evidence shapes and keep their JSON contracts."""

import json

import pytest

from onolys_engine.models.replies import (
    TipsResponse,
    make_code_response_model,
    make_globals_response_model,
    make_oneshot_response_model,
)

pytestmark = pytest.mark.unit


def test_combined_reply_preserves_individual_shapes_and_insertion_order():
    code = make_code_response_model(["sr", "cr"])
    globals_ = make_globals_response_model(["empathy"])
    combined = make_oneshot_response_model(["sr", "cr"], ["empathy"])
    schema = combined.model_json_schema()
    assert list(schema["properties"]) == ["volleys", "globals", "tips"]
    assert schema["required"] == ["volleys", "globals", "tips"]
    for model in (code, globals_, TipsResponse):
        individual = model.model_json_schema()
        for name, shape in individual["properties"].items():
            assert schema["properties"][name] == shape
        for name, shape in individual.get("$defs", {}).items():
            assert schema["$defs"][name] == shape
    assert code.__name__ == "CodeResponse" and globals_.__name__ == "GlobalsResponse"
    assert list(schema["$defs"]["Utterance"]["properties"]) == ["quote", "code", "rationale"]
    assert list(schema["$defs"]["GlobalRating"]["properties"]) == [
        "score", "reason", "evidence", "poor_practice_cited"
    ]
    assert schema["$defs"]["_Quote"]["required"] == ["turn_id", "text"]
    payload = {
        "tips": [{"item_id": "empathy", "observation": "A feeling was reflected.",
                  "quote": {"turn_id": "t1", "text": "You feel unsure."},
                  "alternative": "What feels most uncertain?",
                  "why_it_matters": "This invites the client to say more."}],
        "globals": {"empathy": {"score": 3, "reason": "Limited evidence.",
                                  "evidence": [], "poor_practice_cited": []}},
        "volleys": [{"volley_id": "v1", "utterances": [
            {"quote": "You feel unsure.", "code": "sr", "rationale": "Reflects the feeling."}
        ]}],
    }
    reply = combined.model_validate(payload)
    assert list(json.loads(reply.model_dump_json())) == ["volleys", "globals", "tips"]
    for model in (code, globals_, TipsResponse):
        key = next(iter(model.model_fields))
        assert reply.model_dump()[key] == model.model_validate(payload).model_dump()[key]
