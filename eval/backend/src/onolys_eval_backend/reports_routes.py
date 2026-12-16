"""Report and compare endpoints: list and evaluate the shipped reports, and the read-only
reasoning, session lines and turn popup drill-downs."""
import base64
import binascii
import json
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import Engine
from onolys_eval.constants import (
    DEFAULT_EVALUATION,
    LINE_TABLE_EVALUATION,
    uses_quotes_only,
)
from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.metrics.line_drilldown import (
    instance_snippet,
    line_context,
    session_lanes,
    turn_lane,
)
from onolys_eval.metrics.line_table import line_table
from onolys_eval.metrics.lines import MULTI, NONE, LineSession, aligned
from onolys_eval.summary.source import SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged

from onolys_eval_backend.compare.data import CompareData
from onolys_eval_backend.compare.detection import DetectionData
from onolys_eval_backend.compare.global_view import session_globals, verified_evidence
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection
from onolys_eval_backend.compare.request import SelectedRuns, load_selected
from onolys_eval_backend.compare.responses import (
    CompareAllLines,
    CompareGlobals,
    CompareLineMatches,
    CompareLines,
    CompareLineTable,
    CompareReasoning,
    CompareTurn,
    Report,
    Reports,
)
from onolys_eval_backend.constants import DETECTION_TASK, REPORT_PAGE_SIZE
from onolys_eval_backend.errors import error
from onolys_eval_backend.reports import evaluate

compare_router = APIRouter(prefix="/v1/compare")


def load_view(selection: SelectedRuns):
    """Prepare coding metrics for the evidence and line routes."""
    return load_selected(selection, coding_only=True)


def load_report_view(selection: SelectedRuns):
    """Prepare metrics for a coding or detection report."""
    return load_selected(selection)


def load_saved_view(selection: SelectedRuns):
    """Load the saved coding repeats and inputs needed to show globals."""
    return load_selected(selection, saved_only=True)


CompareView = Annotated[CompareData, Depends(load_view)]
ReportView = Annotated[CompareData | DetectionData, Depends(load_report_view)]
SavedView = Annotated[tuple[CompareLoader, CompareProjection, list[str]], Depends(load_saved_view)]


def _line_matches(v):
    """Count aligned human-coded turns per session, with null for changed transcripts."""
    return [{"session_id": sid, "matched_lines": None if s.transcript_changed else len(aligned(
        LineSession(sid, s.gold, s.turns, {}), frozenset(s.gold.counts)))}
        for sid, s in v.projection.sessions.items()]


def envelope(v):
    """The fields every report carries: run header, combos, coverage, exclusions, labels."""
    group = v.projection.group
    detection = isinstance(v, DetectionData)
    header = {"name": group.get("name"), "dataset_id": group.get("dataset_id"),
              "sessions": len(v.session_ids if detection else v.sessions),
              "repeats": group["repeats"],
              "progress": group.get("progress") or {
                  key: group.get(key) or 0
                  for key in ("done_units", "total_units")},
              "pairing": v.common["pairing"],
              "label_coverage": v.dataset_info["label_coverage"],
              "coverage": v.common["coverage"]}
    if not detection:
        header["line_sessions"] = _line_matches(v)
    return {**v.common, "header": header}


def _report_file(request, engines):
    """Select the shared report layout and reject comparisons across evaluation families."""
    families = [request.app.state.reports[engine] for engine in engines]
    if len({family.id for family in families}) != 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"the selected combos use {len(families)} reports from {len({family.id for family in families})} evaluation families; one is required",  # noqa: E501
        )
    return families[0]


def _codes():
    """List protocol count code definitions and the categories for zero or multiple codes."""
    items = Engine.load(DEFAULT_EVALUATION).protocol().data["items"]
    return [{key: item[key] for key in ("id", "label", "definition")}
            for item in items if item["kind"] == "count"] + [
        {"id": NONE, "label": "None", "definition": "No count code assigned to this turn."},
        {"id": MULTI, "label": "Multiple",
         "definition": "More than one count code assigned to this turn."}]


@compare_router.get("/reports", response_model=Reports)
def list_reports(request: Request, selection: SelectedRuns):
    """List the report tabs and count code definitions for the selected comparison."""
    detection = selection.task == DETECTION_TASK
    load_selected(selection, inputs_only=detection, saved_only=not detection)
    family = _report_file(request, selection.engines)
    return {"evaluation": family.id,
            "tabs": [{"id": tab.id, "title": tab.title} for tab in family.tabs],
            "codes": [] if detection else _codes()}


@compare_router.get("/reports/{tab_id}", response_model=Report)
def get_report(request: Request, tab_id: str, data: ReportView):
    """Get the selected report tab with computed metrics, coverage, and cohort information."""
    family = _report_file(request, [c["engine"] for c in data.projection.group["combos"]])
    tab = next((tab for tab in family.tabs if tab.id == tab_id), None)
    if tab is None:
        error(
            ErrorCode.NOT_FOUND,
            detail=f"tab_id did not match any of the {len(family.tabs)} tabs in report {family.id}",
        )
    cohorts = {} if isinstance(data, DetectionData) else data.metrics.cohorts
    return {**evaluate(tab, data, data.keys),
            "meta": {**envelope(data), "cohorts": cohorts}}


def _snippet(run, instance):
    """Attach the session, combo, repeat, and turn to an instance's evidence."""
    turn = next((t for t in run.turns if t.id == instance.turn_id), None)
    return {"session_id": run.cell["sid"], "combo_key": run.cell["combo_key"],
            "repeat": run.cell["repeat"], "turn_id": instance.turn_id,
            **instance_snippet(run.parsed, instance, turn)}


def _cursor_decode(cursor, scope):
    """Read a nonnegative page offset only if the cursor matches the current filters."""
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor))
        if data["scope"] == scope and type(data["offset"]) is int and data["offset"] >= 0:
            return data["offset"]
    except (ValueError, TypeError, KeyError, binascii.Error):
        pass
    error(
        ErrorCode.INVALID_PARAMETERS,
        detail=f"a {len(cursor)}-char cursor is not a valid page token for the current filters",
    )


def _human_notes(v, code, session):
    """Associate human coder notes with aligned count codes, skipping changed transcripts."""
    rows = []
    for sid, saved in v.projection.sessions.items():
        if saved.transcript_changed or session is not None and sid != session:
            continue
        line_session = LineSession(sid, saved.gold, saved.turns, {})
        turns_of = dict(aligned(line_session, frozenset(saved.gold.counts)))
        for row in saved.gold.utterance_codes or ():
            if not row.note or row.turn_id not in turns_of:
                continue
            for metric in sorted(turns_of[row.turn_id]):
                if code is None or code == metric:
                    rows.append((metric, "human_notes", {
                        "session_id": sid, "turn_id": row.turn_id, "note": row.note}))
    return rows


@compare_router.get("/reasoning", response_model=CompareReasoning)
def reasoning(v: CompareView, code: str | None = None, combo: str | None = None,
              session: str | None = None, kind: str | None = None,
              cursor: str | None = Query(None, max_length=2048)):
    """Page through coding evidence and eligible human notes, grouped by code or rating."""
    invalid_filters = [name for name, invalid in (
        ("combo", combo is not None and combo not in v.keys),
        ("code", bool(code) and code not in (*COUNT_IDS, *GLOBAL_IDS)),
        ("kind", kind not in (None, "global")),
    ) if invalid]
    if invalid_filters:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"invalid reasoning filters: {', '.join(invalid_filters)}",
        )
    if session is not None and session not in v.projection.sessions:
        error(ErrorCode.NOT_FOUND, detail="session filter did not match any selected session")
    scope = [sorted(v.keys), code, combo, session, kind]
    offset = _cursor_decode(cursor, scope) if cursor else 0
    rows = []
    for run in v.projection.runs:
        if run.parsed.status != "ok" or combo and run.cell["combo_key"] != combo \
                or session is not None and run.cell["sid"] != session:
            continue
        if kind is None:
            for inst in run.parsed.instances:
                if code is None or code == inst.code:
                    rows.append((inst.code, "snippets", _snippet(run, inst)))
        quote_only = uses_quotes_only(run.parsed.engine)
        turns = {t.id: t for t in run.turns}
        for metric, reason in run.parsed.global_reasons.items():
            if code is None or code == metric:
                evidence = verified_evidence(reason, turns)
                if quote_only and not evidence:
                    continue
                rows.append((metric, "snippets", {"session_id": run.cell["sid"],
                    "combo_key": run.cell["combo_key"], "repeat": run.cell["repeat"],
                    "rationale": "" if quote_only else reason.reason,
                    "withheld": not quote_only and reason.reason == "", "evidence": evidence}))
    # Gold notes share the same page budget and are omitted for AI-only/global requests.
    if combo is None and kind is None:
        rows.extend(_human_notes(v, code, session))
    grouped = {}
    for metric, section, snippet in rows[offset:offset + REPORT_PAGE_SIZE]:
        group = grouped.setdefault(metric, {"code": metric, "snippets": []})
        group.setdefault(section, []).append(snippet)
    next_cursor = base64.urlsafe_b64encode(json.dumps({"scope": scope, "offset": offset + 50})
                                         .encode()).decode() if len(rows) > offset + 50 else None
    return {**v.common, "groups": list(grouped.values()), "next_cursor": next_cursor}


def _engines(v):
    """Index the evaluation used by each model and configuration combination."""
    return {c["combo_key"]: c["engine"] for c in v.combos}


@contextmanager
def _source_errors():
    """Single-session routes: a changed or absent source is the registry's 409 or 404."""
    try:
        yield
    except TranscriptChanged as exc:
        error(ErrorCode.CONFLICT, detail="the selected session transcript changed", exc=exc)
    except SourceNotFound as exc:
        error(ErrorCode.NOT_FOUND, detail="the requested transcript is unavailable", exc=exc)


def _session(v, sid):
    """Pair one session's comparison results with its verified source turns."""
    turns = v.loader.session_turns(v.projection, sid)
    s = next(s for s in v.sessions if s.session_id == sid)
    return s, turns


def _session_lines(v, sid, model_codes=False):
    """Build one session's line payload from the shared compare view."""
    s, turns = _session(v, sid)
    missing = "human" if s.human.utterance_codes is None else None
    lanes, disagreement = {}, {}
    if not missing or model_codes:
        lanes, disagreement = session_lanes(
            s.human, s.runs, _engines(v), v.keys, turns, model_codes=model_codes)
        for key in v.keys:
            lanes[key]["repeat_indices"] = []
        # Match the parseable projection order used to build s.runs.
        for run in v.projection.runs:
            cell = run.cell
            if cell["sid"] == sid and run.parsed.status == "ok":
                lanes[cell["combo_key"]]["repeat_indices"].append(cell["repeat"])
    return {**v.common, "session_id": sid, "turns": [t.to_dict() for t in turns],
            "gold": s.human.to_dict(), "missing": missing, "lanes": lanes,
            "disagreement": disagreement,
            "globals": {"human": dict(s.human.globals), "combos": {
                key: [dict(r.globals) for r in s.runs.get(key, ())] for key in v.keys}},
            "dataset_notes": v.dataset_notes}


@compare_router.get("/line-matches", response_model=CompareLineMatches)
def line_matches(v: CompareView):
    """Get aligned human-coded turn counts per session, with null for changed transcripts."""
    return {"sessions": _line_matches(v)}


@compare_router.get("/line-table", response_model=CompareLineTable)
def get_line_table(request: Request, v: CompareView):
    """Get the utterance-level comparison table for supported evaluations."""
    family = _report_file(request, [c["engine"] for c in v.combos])
    if family.id != LINE_TABLE_EVALUATION:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"report {family.id} has no line table (only {LINE_TABLE_EVALUATION} does)",
        )
    return line_table(v)


def _all_sessions(projection, build):
    """Collect session results while recording missing or changed sources separately."""
    sessions, unavailable = [], []
    for sid in projection.sessions:
        try:
            sessions.append(build(sid))
        except TranscriptChanged:
            unavailable.append({"session_id": sid, "reason": ErrorCode.CONFLICT.code})
        except SourceNotFound:
            unavailable.append({"session_id": sid, "reason": ErrorCode.NOT_FOUND.code})
    return {"sessions": sessions, "unavailable": unavailable}


@compare_router.get("/lines", response_model=CompareLines | CompareAllLines)
def lines(v: CompareView, session: str | None = None, model_codes: bool = False):
    """Get transcript turns and coding disagreements for one session or all available sessions."""
    if session not in (None, "all"):
        with _source_errors():
            return _session_lines(v, session, model_codes)
    return _all_sessions(v.projection, lambda sid: _session_lines(v, sid, model_codes))


@compare_router.get("/globals", response_model=CompareGlobals)
def globals_view(view: SavedView, session: str | None = None,
                 global_ids: str | None = Query(None, alias="globals")):
    """Compare global ratings and evidence for selected sessions and rating IDs."""
    selected = global_ids.split(",") if global_ids else GLOBAL_IDS
    unknown = sum(key not in GLOBAL_IDS for key in selected)
    if unknown:
        error(ErrorCode.INVALID_PARAMETERS, detail=f"{unknown} unknown global ids in selection")
    loader, projection, run_ids = view

    def build(sid):
        turns = loader.session_run_turns(projection, sid)
        return session_globals(projection, sid, run_ids, selected, turns)

    if session not in (None, "all"):
        with _source_errors():
            return {"sessions": [build(session)]}
    return _all_sessions(projection, build)


@compare_router.get("/turn", response_model=CompareTurn)
def turn_popup(v: CompareView, session: str, turn_id: str, model_codes: bool = False,
               include_context: bool = False):
    """Get one transcript turn with human codes and model coding evidence where available."""
    with _source_errors():
        s, turns = _session(v, session)
    turn = next((t for t in turns if t.id == turn_id), None)
    if turn is None:
        error(ErrorCode.NOT_FOUND, detail="the requested turn is absent from the transcript")
    human = next((row for row in s.human.utterance_codes or () if row.turn_id == turn_id), None)
    engines = _engines(v)
    combos_out = {}
    for key in v.keys:
        loaded = [r for r in v.projection.runs if r.cell["sid"] == session
                  and r.cell["combo_key"] == key and r.parsed.status == "ok"]
        combos_out[key] = {
            **turn_lane(human, s.human.counts, [r.parsed for r in loaded], engines[key], turn_id,
                        model_codes=model_codes),
            "rationales": [_snippet(r, i) for r in loaded for i in r.parsed.instances
                           if i.turn_id == turn_id]}
    context = {}
    if include_context:
        with _source_errors():
            transcript = v.loader.session_transcript(v.projection, session)
        context["context"] = [item.to_dict() for item in line_context(transcript, turn_id)]
    return {**v.common, **context, "session_id": session, "turn_id": turn_id, "text": turn.text,
            "human": {"codes": list(human.codes), "note": human.note} if human else None,
            "combos": combos_out if model_codes or s.human.utterance_codes is not None else {},
            "missing": "human" if s.human.utterance_codes is None else None}
