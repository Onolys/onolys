"""`report.build`: turns the runs, aggregate and tips into a `Report`, and the
`MitiResult` artifact. Pure: no model call, nothing truncated."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import State
from onolys_engine.implementation.llm import FixtureClient
from onolys_engine.implementation.llm.routes import Route
from onolys_engine.implementation.report.base import Line, Tip, Warning
from onolys_engine.implementation.report.config import ReportConfig, load_report_config
from onolys_engine.implementation.report.details import (
    explain,
    onolys_summaries,
    representative_instances,
)
from onolys_engine.implementation.report.model import (
    BehaviourEntry,
    GlobalEntry,
    Header,
    LayoutEntry,
    Method,
    OnolysGlobal,
    Protocol,
    Report,
    ReportRunInfo,
    RunStats,
    ScorecardRow,
)
from onolys_engine.implementation.scoring.provenance import (
    PackFacts,
    RouteFacts,
    RunInfo,
    RunUsage,
    code_version,
    fixture_route_facts,
    hash_files,
    route_facts,
    usage_of,
)
from onolys_engine.implementation.scoring.result import MitiResult, ProtocolBlock
from onolys_engine.implementation.steps.prepare.prepare import language_of
from onolys_engine.implementation.utils.constants import (
    REASON_WITHHELD_TONE_CODE,
    ROLE_SUBJECT,
    SCHEMA_VERSION,
)


def _stats(s: Any) -> RunStats:
    """Copy the mean, range and individual run values into the report's summary."""
    return RunStats(mean=s.mean, min=s.min, max=s.max, values=list(s.values))


def build_report(
    *,
    protocol: Mapping[str, Any],
    protocol_hash: str,
    result: MitiResult,
    params: Mapping[str, Any],
    stt: Any,
    tips: list[Tip],
    warnings: list[Warning],
    cfg: ReportConfig,
    eval_info: RunInfo,
    request_id: str | None = None,
    created_at: str | None = None,
) -> Report:
    """Assemble the coding results, evidence, tips and method into one report.

    Include warnings from the result and earlier report stages.
    """
    tone = cfg.tone
    rep_idx = result.aggregate.representative_run
    rep = next(r for r in result.results if r.run_index == rep_idx)
    agg = result.aggregate
    items = protocol["items"]
    labels = {i["id"]: i["label"] for i in items}
    global_ids = [i["id"] for i in items if i["kind"] == "global"]
    count_ids = [i["id"] for i in items if i["kind"] == "count"]

    # Top-level result warnings, then every run's own (quote_not_found, overlap,
    # insufficient_evidence, capped, ...). Keep structured counts and omit raw details.
    out_warnings: list[Warning] = [
        Warning(code=w.code, item_id=w.item_id, affected_turn_count=w.affected_turn_count)
        for w in [*result.warnings, *(w for r in result.results for w in r.warnings)]
    ]
    scorecard: list[ScorecardRow] = []
    globals_: list[GlobalEntry] = []
    behaviours: list[BehaviourEntry] = []

    for g in global_ids:
        o, gl = agg.globals[g], rep.globals[g]
        scorecard.append(ScorecardRow(
            item_id=g, kind="global", label=labels[g],
            onolys={"value": gl.score, **_stats(o).model_dump()}))
        evidence = [Line(turn_id=e.turn_id, start=e.start, end=e.end, quote=e.quote)
                    for e in gl.evidence]
        expl, w = explain(item_id=g, kind="global", onolys_value=o.mean,
                          reason=gl.reason, onolys_lines=evidence, rules=tone)
        out_warnings += w
        reason = gl.reason
        if reason and tone.lint(reason):  # same policy as the explanation body: withhold
            reason = None
            out_warnings.append(Warning(code=REASON_WITHHELD_TONE_CODE, item_id=g))
        globals_.append(GlobalEntry(
            item_id=g,
            onolys=OnolysGlobal(score=gl.score, source=gl.source, reason=reason,
                                evidence=evidence),
            explanation=expl))

    for k in count_ids:
        o = agg.counts[k]
        scorecard.append(ScorecardRow(
            item_id=k, kind="count", label=labels[k],
            onolys={"value": o.mean, **_stats(o).model_dump()}))
        inst = representative_instances(result, k)
        for i in inst:
            if i.rationale and tone.lint(i.rationale):  # withhold, keep the quote
                i.rationale = ""
                out_warnings.append(Warning(code=REASON_WITHHELD_TONE_CODE, item_id=k))
        expl, w = explain(item_id=k, kind="count", onolys_value=o.mean, reason=None,
                          onolys_lines=inst, rules=tone)
        out_warnings += w
        behaviours.append(BehaviourEntry(
            item_id=k, onolys_count=_stats(o),
            instances=inst, instances_total=len(inst), explanation=expl))

    seen: set[tuple[str, str | None]] = set()
    final_warnings: list[Warning] = []
    for w in [*out_warnings, *warnings]:
        if (w.code, w.item_id) not in seen:
            seen.add((w.code, w.item_id))
            final_warnings.append(w)

    routes = {n: r.litellm_id for n, r in result.run_info.routes.items()}
    span = result.coded_span
    return Report(
        schema_version=SCHEMA_VERSION,
        request_id=request_id,
        created_at=created_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        header=Header(
            change_goal=result.change_goal or "",
            protocol=Protocol(id=protocol["id"], version=protocol["version"],
                              pack_hash=protocol_hash,
                              label=f"{protocol['id'].upper()} {protocol['version']}"),
            language=result.language,
            coded_span=span.model_dump() if span else None,
            subject_speaker=result.subject_speaker,
            n_runs=result.n_runs, models=routes, stt=stt, preset=params.get("preset"),
            code_version=eval_info.code_version,
            params=dict(params)),
        layout=[LayoutEntry(**e) for e in cfg.layout()],
        scorecard=scorecard, globals=globals_, behaviours=behaviours,
        summaries=onolys_summaries(protocol.get("summaries", []), agg.summaries),
        tips=list(tips),
        method=Method(statement=cfg.method.statement, limits=list(cfg.method.limits)),
        warnings=final_warnings,
        run_info=ReportRunInfo(evaluation=eval_info, miti=result.run_info),
        classifier=rep._classifier)


def _route_facts(state: State) -> dict[str, RouteFacts]:
    """Record the actual client route for this run, including offline fixtures."""
    ctx = state.ctx
    routes = getattr(ctx.llm, "routes", None)
    route: Route | None = routes.get(ctx.model) if isinstance(routes, Mapping) else None
    if route is not None:
        return {ctx.model: route_facts(route)}
    if isinstance(ctx.llm, FixtureClient):
        return {ctx.model: fixture_route_facts()}
    return {}


@step("report.build", reads={"runs", "aggregate", "tips", "span"}, writes={"report", "artifacts"})
def build(state: State, layout: str) -> State:
    """Assemble the report with separate coding and coaching usage and audit records."""
    ctx, request = state.ctx, state.request
    folder, protocol = ctx.folder, ctx.protocol
    cfg = load_report_config(folder / layout)
    records = ctx.metrics.records if ctx.metrics is not None else []
    split = ctx.records_before_tips if ctx.records_before_tips is not None else len(records)
    routes = _route_facts(state)
    evaluation = folder.name
    miti_info = RunInfo(
        engine=evaluation,
        code_version=code_version(),
        preset=request.preset,
        routes=routes,
        pack=PackFacts(id=protocol.id, version=protocol.version, hash=protocol.hash),
        prompt_hashes=dict(sorted(ctx.prompt_hashes.items())),
        n_runs=request.n_runs,
        usage=usage_of(records[:split]),
        span=state.span.info(),
    )
    result = MitiResult(
        schema_version=SCHEMA_VERSION,
        request_id=ctx.request_id,
        protocol=ProtocolBlock(
            id=protocol.id, version=protocol.version, pack_hash=protocol.hash,
            pack_format=protocol.data["pack_format"],
        ),
        language=language_of(state),
        change_goal=request.change_goal,
        coded_span=state.span.coded_span,
        subject_speaker=request.speaker_map[ROLE_SUBJECT],
        n_runs=request.n_runs,
        results=state.runs,
        aggregate=state.aggregate,
        warnings=state.warnings,
        run_info=miti_info,
    )
    eval_info = RunInfo(
        engine=evaluation,
        code_version=request.code_version or code_version(),
        preset=request.preset,
        routes=routes,
        stt=request.stt_run,
        pack=PackFacts(id=protocol.id, version=protocol.version, hash=protocol.hash),
        prompt_hashes={**dict(sorted(ctx.tip_prompt_hashes.items())),
                       layout: hash_files([folder / layout])},
        n_runs=result.n_runs,
        usage=usage_of(records[split:]) if ctx.records_before_tips is not None else RunUsage(),
    )
    report = build_report(
        protocol=protocol.data,
        protocol_hash=protocol.hash,
        result=result,
        params=request.params_view(),
        stt=request.stt_run,
        tips=state.tips.valid if state.tips else [],
        warnings=state.tip_warnings,
        cfg=cfg,
        eval_info=eval_info,
        request_id=ctx.request_id,
    )
    state.report = report.model_dump(mode="json")
    state.artifacts = {
        "code": result.model_dump(mode="json"),
        "tips": state.tips.model_dump(mode="json") if state.tips else None,
    }
    return state
