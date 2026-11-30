"""`FixtureClient`: the one no-network client. Replays recorded replies by request hash, can
record them from a live client (env LLM_RECORD=1), answers from a given function, or raises a
given error. It keeps every request it received."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .decisions import complete_decision
from .errors import FixtureMiss, LLMBadOutput
from .types import (
    DecisionRequest,
    DecisionResult,
    LLMClient,
    LLMRequest,
    LLMResult,
    MetricsCollector,
    Usage,
)

_SAFE_KEY = re.compile(r"^[A-Za-z0-9._-]+$")


class FixtureClient:
    """Reply sources, in order: `error` (raised), `replies` (called with the request; an
    exception instance it returns is raised), a recorded file for the request's key, and, when
    `inner` is given, the live client (its reply is recorded under that key).

    `received` lists the requests in the order the calls started; `events` is the timeline of
    `("start", i)` and `("end", i)` over indexes of `received`. Scripted classifier replies
    map question names to answers with a choice and probabilities. Recording mode passes
    decisions through to the live client."""

    def __init__(
        self,
        fixture_dir: str | Path | None = None,
        *,
        inner: LLMClient | None = None,
        error: BaseException | None = None,
        replies: Callable[[LLMRequest | DecisionRequest], Any] | None = None,
    ) -> None:
        self._dir = Path(fixture_dir) if fixture_dir is not None else None
        self._inner, self._error, self._replies = inner, error, replies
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
        index = len(self.received)
        self.received.append(req)
        self.events.append(("start", index))
        try:
            if self._error is None and self._replies is None and self._inner is not None:
                return await self._inner.decide(req, metrics)
            return await complete_decision(req, "fixture", metrics, lambda: self._decide_once(req))
        finally:
            self.events.append(("end", index))

    async def _decide_once(self, req: DecisionRequest) -> tuple[Mapping[str, object], Usage]:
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
        if self._error is not None:
            if metrics is not None:
                metrics.record(req, "fixture", Usage(), 0.0, 1, False)
            raise self._error
        reply = self._replies(req) if self._replies is not None else None
        if isinstance(reply, BaseException):
            raise reply
        if reply is None:
            reply = self._from_files(req)
        if reply is None:
            result = await self._inner.send(req, metrics)  # type: ignore[union-attr]
            self._record(req, result.parsed)
            return result
        if isinstance(reply, dict) and req.response_model is not None:
            reply = req.response_model.model_validate(reply)
        if metrics is not None:
            metrics.record(req, "fixture", Usage(), 0.0, 1, True)
        return LLMResult(parsed=reply, model="fixture")

    def _from_files(self, req: LLMRequest) -> Any:
        key = self.key_for(req)
        path = self._dir / f"{key}.json" if self._dir is not None else None
        if path is not None and path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        if self._inner is None:
            raise FixtureMiss(f"no fixture for key {key}")
        return None

    def _record(self, req: LLMRequest, parsed: Any) -> None:
        key = self.key_for(req)
        if self._dir is None or not _SAFE_KEY.match(key):
            return
        self._dir.mkdir(parents=True, exist_ok=True)
        payload = (
            parsed.model_dump_json() if isinstance(parsed, BaseModel)
            else json.dumps(parsed, ensure_ascii=False)
        )
        (self._dir / f"{key}.json").write_text(payload, encoding="utf-8")
