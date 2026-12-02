import asyncio

import pytest
from helpers import litellm_capture


@pytest.fixture(autouse=True)
async def drain_litellm_logging():
    """LiteLLM logs a call just after returning; let late events land before the next test."""
    yield
    await asyncio.sleep(0.05)


@pytest.fixture
def call_log():
    return litellm_capture.fresh_log()
