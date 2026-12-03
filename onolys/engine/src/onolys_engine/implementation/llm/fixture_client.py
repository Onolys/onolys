"""`FixtureClient`: the one no-network client. Replays stored replies by request hash, answers
from a given function, or raises a given error. It keeps every request it received."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from onolys_engine.implementation.utils.constants import FIXTURE_MODEL

from .decisions import complete_decision
from .errors import FixtureMiss, LLMBadOutput
from .types import (
    DecisionRequest,
    DecisionResult,
    LLMRequest,
    LLMResult,
    MetricsCollector,
    Usage,
)


class FixtureClient:
    """Reply sources, in order: `error` (raised), `replies` (called with the request; an
    exception instance it returns is raised), then a stored file for the request's key.

    `received` lists the requests in the order the calls started; `events` is the timeline of
    `("start", i)` and `("end", i)` over indexes of `received`. Scripted classifier replies
    map question names to answers with a choice and probabilities."""

    def __init__(
        self,
        fixture_dir: str | Path | None = None,
        *,
        error: BaseException | None = None,
        replies: Callable[[LLMRequest | DecisionRequest], Any] | None = None,
    ) -> None:
        self._dir = Path(fixture_dir) if fixture_dir is not None else None
        self._error, self._replies = error, replies
        self.received: list[LLMRequest | DecisionRequest] = []
        self.events: list[tuple[str, int]] = []

    @staticmethod
    def key_for(req: LLMRequest) -> str:
        """Hash of what the model is asked: the messages (with cache marks) and the schema."""
        data = {
            "messages": [[m.role, m.content, m.cache] for m in req.messages],
            "schema": (
                req.response_model.__name__ if req.response_model is not None
                else json.dumps(req.response_schema, sort_keys=True, ensure_ascii=False)
            ),
        }
        return hashlib.sha256(
            json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()

    async def send(self, req: LLMRequest, metrics: MetricsCollector | None = None) -> LLMResult:
        """Replay a chat response and record start and end events even if the call fails."""
        index = len(self.received)
        self.received.append(req)
        self.events.append(("start", index))
        await asyncio.sleep(0)  # let concurrent calls interleave, as real calls would
        try:
            return await self._answer(req, metrics)
        finally:
            self.events.append(("end", index))

    async def decide(
        self, req: DecisionRequest, metrics: MetricsCollector | None = None
    ) -> DecisionResult:
        """Run scripted choices through normal decision checks and track when the request ends."""
        index = len(self.received)
        self.received.append(req)
        self.events.append(("start", index))
        try:
            return await complete_decision(
                req, FIXTURE_MODEL, metrics, lambda: self._decide_once(req)
            )
        finally:
            self.events.append(("end", index))

    async def _decide_once(self, req: DecisionRequest) -> tuple[Mapping[str, object], Usage]:
        """Read scripted answers by question name, raising a fixture miss when none are supplied."""
        await asyncio.sleep(0)
        if self._error is not None:
            raise self._error
        reply = self._replies(req) if self._replies is not None else None
        if isinstance(reply, BaseException):
            raise reply
        if reply is None:
            raise FixtureMiss("no scripted reply for decision")
        if not isinstance(reply, Mapping):
            raise LLMBadOutput("Scripted decision reply must map question names to answers")
        return reply, Usage()

    async def _answer(self, req: LLMRequest, metrics: MetricsCollector | None) -> LLMResult:
        """Use a scripted or saved reply and validate dictionaries against the requested model."""
        if self._error is not None:
            if metrics is not None:
                metrics.record(req, FIXTURE_MODEL, Usage(), 0.0, 1, False)
            raise self._error
        reply = self._replies(req) if self._replies is not None else None
        if isinstance(reply, BaseException):
            raise reply
        if reply is None:
            reply = self._from_files(req)
        if isinstance(reply, dict) and req.response_model is not None:
            reply = req.response_model.model_validate(reply)
        if metrics is not None:
            metrics.record(req, FIXTURE_MODEL, Usage(), 0.0, 1, True)
        return LLMResult(parsed=reply, model=FIXTURE_MODEL)

    def _from_files(self, req: LLMRequest) -> Any:
        """Load the saved JSON reply keyed by the exact fixture request."""
        key = self.key_for(req)
        path = self._dir / f"{key}.json" if self._dir is not None else None
        if path is None or not path.is_file():
            raise FixtureMiss(f"no fixture for key {key}")
        return json.loads(path.read_text(encoding="utf-8"))
