"""`report.build`: turns the runs, aggregate and tips into the no-rating `Report`, and the
`MitiResult` artifact. Pure: no model call, nothing truncated."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from onolys_engine.constants import REASON_WITHHELD_TONE_CODE, ROLE_SUBJECT, SCHEMA_VERSION
from onolys_engine.llm.routes import Route, resolve_preset
from onolys_engine.models.report import (
    Aggregates,
    BehaviourEntry,
    ClinicianGlobal,
    Diff,
    GlobalEntry,
    Header,
    LayoutEntry,
    Method,
    OnolysGlobal,
    Protocol,
    RatingCoverage,
    Report,
    ReportRunInfo,
    RunStats,
    ScorecardRow,
)
from onolys_engine.models.report_base import Line, Tip, Warning
from onolys_engine.models.report_config import ReportConfig, load_report_config
from onolys_engine.models.result import MitiResult, ProtocolBlock
from onolys_engine.models.run_info import PackFacts, RunInfo, RunUsage
from onolys_engine.runner import step
from onolys_engine.scoring.compare import (
    METHOD_LIMIT,
    explain,
    not_rated_diff,
    onolys_summaries,
    representative_instances,
)
from onolys_engine.scoring.provenance import code_version, hash_files, route_facts, usage_of
from onolys_engine.state import State
from onolys_engine.steps.prepare import language_of


def _stats(s: Any) -> RunStats:
    return RunStats(mean=s.mean, min=s.min, max=s.max, values=list(s.values))


def build_report_no_rating(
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
    """Assemble the no-rating report: Onolys values only, every diff `not_rated`,
    `reasons_audit.status: skipped`, null aggregates, tips and method kept.

    `warnings` are extra report-level warnings from earlier stages (tips); the result's own
    warnings are passed through."""
    tone = cfg.tone
    rep_idx = result.aggregate.representative_run
    rep = next(r for r in result.results if r.run_index == rep_idx)
    agg = result.aggregate
    items = protocol["items"]
    labels = {i["id"]: i["label"] for i in items}
    global_ids = [i["id"] for i in items if i["kind"] == "global"]
    count_ids = [i["id"] for i in items if i["kind"] == "count"]

    # Top-level result warnings, then every run's own (quote_not_found, overlap,
    # insufficient_evidence, capped, ...). The report `Warning` carries code + item only.
    out_warnings: list[Warning] = [
        Warning(code=w.code, item_id=w.item_id)
        for w in [*result.warnings, *(w for r in result.results for w in r.warnings)]
    ]
    scorecard: list[ScorecardRow] = []
    globals_: list[GlobalEntry] = []
    behaviours: list[BehaviourEntry] = []

    for g in global_ids:
        o, gl = agg.globals[g], rep.globals[g]
        diff: Diff = not_rated_diff(o.mean)
        scorecard.append(ScorecardRow(
            item_id=g, kind="global", label=labels[g], clinician={"value": None},
            onolys={"value": gl.score, **_stats(o).model_dump()}, diff=diff))
        evidence = [Line(turn_id=e.turn_id, start=e.start, end=e.end, quote=e.quote)
                    for e in gl.evidence]
        expl, w = explain(item_id=g, kind="global", diff=diff, onolys_value=o.mean,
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
            clinician=ClinicianGlobal(value=None), diff=diff, explanation=expl))

    for k in count_ids:
        o = agg.counts[k]
        diff = not_rated_diff(o.mean)
        scorecard.append(ScorecardRow(
            item_id=k, kind="count", label=labels[k], clinician={"value": None},
            onolys={"value": o.mean, **_stats(o).model_dump()}, diff=diff))
        inst = representative_instances(result, k)
        for i in inst:
            if i.rationale and tone.lint(i.rationale):  # withhold, keep the quote
                i.rationale = ""
                out_warnings.append(Warning(code=REASON_WITHHELD_TONE_CODE, item_id=k))
        expl, w = explain(item_id=k, kind="count", diff=diff, onolys_value=o.mean, reason=None,
                          onolys_lines=inst, rules=tone)
        out_warnings += w
        behaviours.append(BehaviourEntry(
            item_id=k, clinician_count=None, clinician_note=None, onolys_count=_stats(o),
            instances=inst, instances_total=len(inst), diff=diff, explanation=expl))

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
            params=dict(params),
            has_clinician_rating=False,
            rating_coverage=RatingCoverage(rated=0, total=len(global_ids) + len(count_ids))),
        layout=[LayoutEntry(**e) for e in cfg.layout()],
        scorecard=scorecard, globals=globals_, behaviours=behaviours,
        summaries=onolys_summaries(protocol.get("summaries", []), agg.summaries),
        reasons_audit={"status": "skipped", "items": []},
        tips=list(tips),
        method=Method(statement=cfg.method.statement, limits=[*cfg.method.limits, METHOD_LIMIT],
                      not_official_miti_coding=True, citation=cfg.method.citation),
        aggregates=Aggregates(globals_compared=0, avg_abs_global_difference=None,
                              within_one_share=None, counts_flagged=None),
        warnings=final_warnings,
        run_info=ReportRunInfo(evaluation=eval_info, miti=result.run_info))


def _route_facts(state: State) -> dict:
    """Facts of the one route the run used (from the client, else from the request's preset)."""
    ctx = state.ctx
    found = getattr(ctx.llm, "routes", None)
    if not isinstance(found, dict):
        found = resolve_preset(state.request.preset)[0]
    route: Route | None = found.get(ctx.model)
    return {ctx.model: route_facts(route)} if route is not None else {}


def _prompt_hashes(folder, names: list[str]) -> dict[str, str]:
    return {n: hash_files([folder / n]) for n in names}


@step("report.build", reads={"runs", "aggregate", "tips", "span"}, writes={"report", "artifacts"})
def build(state: State, layout: str) -> State:
    ctx, request = state.ctx, state.request
    folder, protocol = ctx.folder, ctx.protocol
    cfg = load_report_config(folder / layout)
    records = ctx.metrics.records if ctx.metrics is not None else []
    split = ctx.records_before_tips if ctx.records_before_tips is not None else len(records)
    routes = _route_facts(state)
    prompt_files = sorted(
        str(p.relative_to(folder))
        for sub in ("prompts", "fewshot")
        for p in (folder / sub).glob("*")
    )
    evaluation = folder.name
    miti_info = RunInfo(
        engine=evaluation,
        code_version=code_version(),
        preset=request.preset,
        routes=routes,
        pack=PackFacts(id=protocol.id, version=protocol.version, hash=protocol.hash),
        prompt_hashes=_prompt_hashes(folder, prompt_files),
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
        prompt_hashes=_prompt_hashes(folder, [n for n in prompt_files if "tips" in n] + [layout]),
        n_runs=result.n_runs,
        usage=usage_of(records[split:]) if ctx.records_before_tips is not None else RunUsage(),
    )
    report = build_report_no_rating(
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
