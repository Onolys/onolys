
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from onolys_engine.implementation.utils.constants import DEFAULT_TIER, MAX_CACHE_BREAKPOINTS

from .failure_log import ReplyDiagnostic
from .routes import Route


@dataclass(frozen=True)
class LLMConfig:
    """Model choice, limits and provider quirks live in routes, not here.

    `routes` None: the registry (the ROUTES_FILE YAML) resolved for `preset`
    (None: DEFAULT_PRESET). An engine may pass its own routes to override the file.
    """

    routes: dict[str, Route] | None = field(default=None, compare=False)
    preset: str | None = None


Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    """One chat message. `cache=True` marks a prompt-cache breakpoint after this message (the
    text before it is the cacheable prefix); consecutive system messages form one system prompt."""

    role: Role
    content: str
    cache: bool = False


@dataclass
class LLMRequest:
    """What a client receives: the messages, the model spec (a route name) and call limits."""

    messages: list[Message]
    model: str = DEFAULT_TIER
    response_model: type[BaseModel] | None = None
    response_schema: dict[str, Any] | None = None
    max_tokens: int | None = None  # None: the route's max_output_tokens; larger is clamped
    temperature: float = 0.0
    timeout_s: float | None = None  # None: the route's timeout_s; larger is clamped
    deadline: float | None = None  # monotonic; bounds the call
    unit: str | None = None  # section index or claim id, for metrics
    retry_bad_output: bool = True  # transport retries remain route-controlled

    def __post_init__(self) -> None:
        if (self.response_model is None) == (self.response_schema is None):
            raise ValueError("supply exactly one of response_model or response_schema")
        if sum(m.cache for m in self.messages) > MAX_CACHE_BREAKPOINTS:
            raise ValueError(f"at most {MAX_CACHE_BREAKPOINTS} cache breakpoints are supported")


@dataclass
class Usage:
    """Token counts and optional cost for the provider responses a request received."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None


@dataclass
class LLMResult:
    """The parsed chat reply and call measurements, including retries and elapsed time."""
    parsed: Any
    usage: Usage = field(default_factory=Usage)
    latency_ms: float = 0.0
    model: str = ""
    attempts: int = 1
    _diagnostic: ReplyDiagnostic | None = field(default=None, repr=False, compare=False)

    def reject(self, reason: str, error: BaseException | None = None) -> None:
        """Record a schema-valid response that failed an evaluation's own validation."""
        if self._diagnostic is not None:
            self._diagnostic.reject(reason, error)


@dataclass(frozen=True)
class DecisionQuestion:
    """One named choice question with ordered (label, description) pairs."""

    name: str
    instructions: str
    choices: list[tuple[str, str]]


@dataclass(frozen=True)
class DecisionRequest:
    """One classifier call using a named route and an optional monotonic deadline."""

    model: str
    input: str
    questions: list[DecisionQuestion]
    unit: str | None = None
    deadline: float | None = None


@dataclass(frozen=True)
class DecisionAnswer:
    """One classifier choice and the probability estimates for the supplied labels."""
    choice: str
    probabilities: dict[str, float]


@dataclass
class DecisionResult:
    """The classifier's answers by question, with usage and timing for the call."""
    answers: dict[str, DecisionAnswer]
    usage: Usage = field(default_factory=Usage)
    latency_ms: float = 0.0
    model: str = ""
    attempts: int = 1


class MetricsCollector:
    """Append-only per-request call log. Holds no prompt or output text."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def record(
        self,
        req: LLMRequest | DecisionRequest,
        model: str,
        usage: Usage,
        latency_ms: float,
        attempts: int,
        ok: bool,
        error_kind: str | None = None,
    ) -> None:
        """Append a request's outcome and usage under its requested tier and actual model."""
        self.records.append(
            {
                "tier": req.model,
                "unit": req.unit,
                "model": model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cache_read_tokens": usage.cache_read_tokens,
                "cache_write_tokens": usage.cache_write_tokens,
                "cost_usd": usage.cost_usd,
                "latency_ms": round(latency_ms, 1),
                "attempts": attempts,
                "ok": ok,
                "error_kind": error_kind,
            }
        )

    def snapshot(self) -> dict[str, Any]:
        """Summarize call outcomes, per-tier token usage and the overall cache-hit ratio."""
        by_tier: dict[str, dict[str, int]] = {}
        for r in self.records:
            t = by_tier.setdefault(
                r["tier"],
                {
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 0,
                },
            )
            t["calls"] += 1
            for k in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
                t[k] += r[k]
        read = sum(r["cache_read_tokens"] for r in self.records)
        total = read + sum(r["input_tokens"] for r in self.records)
        return {
            "cache_hit_ratio": round(read / total, 4) if total else 0.0,
            "calls": len(self.records),
            "ok": sum(1 for r in self.records if r["ok"]),
            "by_tier": by_tier,
            "records": list(self.records),
        }


class LLMClient(Protocol):
    """The lowest seam for parsed chat replies and classifier decisions."""

    async def send(
        self, req: LLMRequest, metrics: MetricsCollector | None = None
    ) -> LLMResult:
        """Get a parsed chat reply that conforms to the requested response shape."""
        ...

    async def decide(
        self, req: DecisionRequest, metrics: MetricsCollector | None = None
    ) -> DecisionResult:
        """Ask the model to choose from supplied labels and report their probabilities."""
        ...
