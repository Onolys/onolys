"""Execute a packaged config with one structured-output model call."""

from copy import deepcopy
from importlib.metadata import version

from onolys_engine.constants import DEFAULT_TIER
from onolys_engine.context import RunContext
from onolys_engine.engine import (
    Engine,
    EngineResult,
    ProgressCb,
    RunInfo,
    RunUsage,
)
from onolys_engine.errors import ConfigError, InputError
from onolys_engine.llm.errors import LLMBadOutput
from onolys_engine.llm.routes import Route, resolve_preset
from onolys_engine.llm.send import send_json
from onolys_engine.llm.types import Message
from onolys_engine.text_limits import (
    ALTERNATIVE_MAX,
    MAX_TIPS_PROPOSED,
    OBSERVATION_MAX,
    SENTENCE_MAX,
    clip,
)
from onolys_engine.transcript_v1 import TranscriptV1

from .config import load_config
from .render import render_prompt


def _route(client, preset: str | None) -> Route:
    """The route of the run's one model spec (the client's own routes, else the preset's)."""
    routes = getattr(client, "routes", None)
    if routes is None:
        routes, _ = resolve_preset(preset)
    try:
        return routes[DEFAULT_TIER]
    except KeyError:
        raise ConfigError(f"unknown LLM route {DEFAULT_TIER!r}") from None


_TIP_LIMITS = {
    "observation": OBSERVATION_MAX, "alternative": ALTERNATIVE_MAX, "why_it_matters": SENTENCE_MAX,
}


def limit_tips(output: dict) -> dict:
    """Cap the model's tips list and cut overlong tip text (no warning channel: kept, shortened)."""
    tips = output.get("tips")
    if not isinstance(tips, list):
        return output
    out = []
    for tip in tips[:MAX_TIPS_PROPOSED]:
        if isinstance(tip, dict):
            tip = {k: clip(v, _TIP_LIMITS[k])[0] if k in _TIP_LIMITS and isinstance(v, str) else v
                   for k, v in tip.items()}
        out.append(tip)
    return {**output, "tips": out}


class OneshotEngine(Engine):
    """A schema-bound config, safe to share between concurrent runs.

    Callers bind the selected variant with ``OneshotEngine(config=variant_id)``
    before validation or registry inspection. Every run still requires the matching
    ``params['config']``. Binding keeps ``output_schema()`` deterministic before and
    after execution; selecting another variant requires another engine instance.
    """

    name = "oneshot"
    version = version("onolys-oneshot")
    accepts_feedback = True

    def __init__(self, config: str = "miti") -> None:
        self._config = load_config(config)

    def output_schema(self) -> dict:
        return deepcopy(self._config.schema)

    async def run(
        self,
        ctx: RunContext,
        transcript: TranscriptV1,
        params: dict,
        progress_cb: ProgressCb | None = None,
    ) -> EngineResult:
        config = self._config
        if params.get("config") != config.name:
            raise InputError("One-shot params.config must match the engine's bound config.")
        route = _route(ctx.llm, params.get("preset"))
        prompt = render_prompt(
            config, transcript, params, structured_output_mode=route.structured_output_mode,
        )
        user = prompt.user
        if ctx.feedback:
            user += "\n\nValidation feedback:\n" + ctx.feedback
        response = await send_json(
            ctx.llm,
            [Message("system", prompt.system), Message("user", user)],
            self.output_schema(),
            model=DEFAULT_TIER,
            metrics=ctx.metrics,
            max_tokens=config.max_output_tokens,
            deadline=ctx.deadline,
        )
        if not isinstance(response.parsed, dict):
            raise LLMBadOutput("One-shot response must be a JSON object.")
        usage = response.usage
        span = params.get("coded_span")
        applied_span = (
            {key: value for key, value in span.items() if value is not None}
            if span is not None else {"start_turn": 0, "end_turn": len(transcript.turns)}
        )
        return EngineResult(
            output=limit_tips(response.parsed),
            run_info=RunInfo(
                engine=self.name,
                config=config.name,
                config_version=config.version,
                config_hash=config.config_hash,
                span=applied_span,
                model=response.model,
                route=config.route,
                structured_output_mode=route.structured_output_mode,
                usage=RunUsage(
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    calls=1,
                    cost_usd=usage.cost_usd,
                    cache_read_tokens=usage.cache_read_tokens,
                    cache_write_tokens=usage.cache_write_tokens,
                ),
            ),
        )
