"""`RunRequest.change_goal` is limited to the engine's declared cap and never truncated."""

import pytest
from pydantic import ValidationError

from onolys_engine import MAX_CHANGE_GOAL_CHARS, RunRequest, Transcript

pytestmark = pytest.mark.unit

TRANSCRIPT = Transcript(turns=[{"id": "t0", "speaker": "A", "text": "hi"}])


def test_a_goal_at_the_cap_is_kept_whole():
    goal = "g" * MAX_CHANGE_GOAL_CHARS
    assert RunRequest(transcript=TRANSCRIPT, change_goal=goal).change_goal == goal


def test_a_goal_one_over_the_cap_is_rejected_not_truncated():
    with pytest.raises(ValidationError) as exc:
        RunRequest(transcript=TRANSCRIPT, change_goal="g" * (MAX_CHANGE_GOAL_CHARS + 1))
    assert exc.value.errors()[0]["loc"] == ("change_goal",)


def test_no_goal_is_allowed():
    assert RunRequest(transcript=TRANSCRIPT).change_goal is None
