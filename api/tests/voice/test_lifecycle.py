"""Practice interview use cases accept explicit inputs without an HTTP request."""

from datetime import UTC, datetime, timedelta

import pytest

from onolys_api.config import Settings
from onolys_api.data.models import ClientInfo
from onolys_api.voice.interviews import create_interview, end_interview


@pytest.fixture
def repo(repo_factory, blobs):
    return repo_factory(blobs)


def test_create_and_end_keep_client_provenance_and_refund_once(repo):
    settings = Settings(env="test")
    now = datetime(2026, 11, 21, 12, tzinfo=UTC)
    doc = create_interview(
        repo, settings, {"sample": {"voice": "Kore"}}, ["Kore"], None,
        "alice", "sample", None, ClientInfo(web_version="build1", user_agent="browser1"), lambda: now,
    )
    assert (doc.uid, doc.scenario_id, doc.voice, doc.reservation_date) == (
        "alice", "sample", "Kore", "2026-11-21"
    )
    def settle_time():
        # The refund time is sampled after persisting the end call's recorder details.
        assert repo.get_interview("alice", doc.id).client.recorder_mime == "audio/webm"
        return now + timedelta(seconds=3)

    ended = end_interview(
        repo, settings, "alice", doc.id, False,
        ClientInfo(web_version="build2", user_agent="browser2", recorder_mime="audio/webm"),
        settle_time,
    )
    assert ended.refunded and ended.state == "ended"
    assert ended.client.web_version == "build1" and ended.client.user_agent == "browser1"
    assert ended.client.recorder_mime == "audio/webm"
    end_interview(repo, settings, "alice", doc.id, False, ClientInfo(), lambda: now)
    usage = repo.get_usage_doc("alice", "2026-11-21")
    assert (usage.interviews, usage.interview_refunds) == (0, 1)
