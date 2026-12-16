"""Load a selection of comparable eval runs into a hash-checked projection."""
import logging
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import CostEstimate, PriceBook
from onolys_eval.metrics.operations import final_attempts, gate
from onolys_eval.summary.gold_view import GoldProjection, project_gold
from onolys_eval.summary.run_report import (
    REASON_REPORT_MISSING,
    InvalidReportTip,
    ParsedRun,
    parse_report,
)
from onolys_eval.summary.source import EvalRunSource, SourceNotFound
from onolys_eval.summary.transcript_view import TranscriptChanged, TurnView, project_transcript

from onolys_eval_backend.compare.cache import CompareCache
from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.constants import (
    DETECT_ENGINE,
    MAX_COMPARE_ATTEMPTS,
    MAX_COMPARE_RUNS,
    MAX_RUN_ID_CHARS,
    MAX_UNITS,
    RUN_ID_PATTERN,
    TERMINAL_RUN_STATES,
)
from onolys_eval_backend.eval_sessions import canonical_sha256
from onolys_eval_backend.logs import emit

logger = logging.getLogger(__name__)


def estimate_route_cost(prices: PriceBook, run_doc: Mapping) -> CostEstimate:
    """Price saved cell usage with its pinned route; provider cost (even 0) wins."""
    usage = run_doc.get('usage') or {}
    if run_doc.get("attempt_usage"):
        estimate = None if run_doc["usage_unpriced"] else run_doc["usage_cost_usd"]
        return CostEstimate(estimate, usage.get("cost_usd") is None)
    route = run_doc['route_snapshot']['route']
    return prices.estimate(usage, route.get('litellm_id', ''))


@dataclass(frozen=True)
class LoadedSession:
    """Human labels and shared coded turns for a session, with any transcript change flagged."""
    gold: GoldProjection
    turns: tuple[TurnView, ...]
    transcript_changed: bool = False


@dataclass(frozen=True)
class LoadedRun:
    """A completed attempt's parsed report, coded turns and estimated cost from its saved route."""
    cell: dict[str, Any]
    doc: dict[str, Any]
    parsed: ParsedRun
    turns: tuple[TurnView, ...]
    cost: CostEstimate


@dataclass(frozen=True)
class CompareProjection:
    """A selection's shared sessions, completed outputs and full attempt history."""
    group: dict[str, Any]
    sessions: dict[str, LoadedSession]
    runs: tuple[LoadedRun, ...]  # final done attempts only, including unparseable
    attempts: tuple[dict[str, Any], ...]  # all cells for time, cost, failures and exclusions


def _label_combos(combos):
    """Disambiguate duplicate model labels with engine versions and then run numbers."""
    labels = ["/".join(str(c[field]) for field in ("model", "tier", "effort") if c.get(field))
              for c in combos]
    counts = Counter(labels)
    versioned = [f"{label} (engine-v{c['engine_version']})" if counts[label] > 1 else label
                 for c, label in zip(combos, labels, strict=True)]
    counts = Counter(versioned)
    seen = Counter()
    result = []
    for combo, label in zip(combos, versioned, strict=True):
        seen[label] += 1
        display = f"{label} · Run {seen[label]}" if counts[label] > 1 else label
        result.append({**combo, "label": display})
    return result


def _group(snapshots):
    """Combine runs into one comparison group with total progress and distinct labels."""
    anchor = next(iter(snapshots.values()))
    active = any(run["status"] not in TERMINAL_RUN_STATES for run in snapshots.values())
    return {**anchor, "status": "running" if active else "done",
            "combos": _label_combos([run["combo"] for run in snapshots.values()]),
            "repeats": max(run["repeats"] for run in snapshots.values()),
            "cancelled_at": max((run["cancelled_at"] for run in snapshots.values()
                                 if run["cancelled_at"]), default=None),
            "progress": {field: sum(run["progress"][field] for run in snapshots.values())
                         for field in ("done_units", "total_units")}}


def _tip_failure(engine: str, run_id: str, error: InvalidReportTip) -> ParsedRun:
    """Log an invalid tip and mark the whole saved report unparseable."""
    emit(
        logger, "report_tip_invalid", logging.WARNING,
        run_id=run_id, exc=error,
    )
    return ParsedRun(engine=engine, status="unparseable", reason=str(error))


def verify_tip_quotes(parsed: ParsedRun, run_id: str, turns: Sequence[TurnView]) -> ParsedRun:
    """Reject a report unless every tip quotes its saved clinician turn verbatim."""
    if not parsed.tips:
        return parsed
    clinician_text = {turn.id: turn.text for turn in turns if turn.is_clinician}
    for index, tip in enumerate(parsed.tips):
        quote = tip.quote
        text = clinician_text.get(quote.turn_id, "")
        if (not quote.text or not 0 <= quote.start < quote.end <= len(text)
                or text[quote.start:quote.end] != quote.text):
            return _tip_failure(parsed.engine, run_id, InvalidReportTip(run_id, index))
    return parsed


def validate_run_ids(run_ids: Sequence[str]) -> None:
    """Reject malformed, repeated or oversized selections before reading any saved runs."""
    if len(run_ids) > MAX_COMPARE_RUNS:
        raise CompareError(
            ErrorCode.INVALID_PARAMETERS,
            f"{len(run_ids)} runs selected; the maximum is {MAX_COMPARE_RUNS}",
        )
    if (
        not run_ids
        or any(
            len(rid) > MAX_RUN_ID_CHARS or not re.fullmatch(RUN_ID_PATTERN, rid)
            for rid in run_ids
        )
        or len(set(run_ids)) != len(run_ids)
    ):
        raise CompareError(
            ErrorCode.INVALID_PARAMETERS,
            f"{len(run_ids)} run ids ({len(set(run_ids))} distinct) include an empty, repeated or malformed id",  # noqa: E501
        )


class CompareLoader:
    """Read bounded selections, match saved inputs and cache the comparison snapshots."""
    def __init__(self, source: EvalRunSource, prices: PriceBook,
                 cache: CompareCache | None = None, max_runs: int = MAX_UNITS,
                 max_attempts: int = MAX_COMPARE_ATTEMPTS):
        self.source, self.prices = source, prices
        self.cache = cache if cache is not None else CompareCache()
        self.max_runs, self.max_attempts = max_runs, max_attempts

    def match(self, run_ids: Sequence[str]):
        """Verify each source and keep only saved session identities shared by all runs."""
        validate_run_ids(run_ids)
        # Keep projection order and duplicate labels independent of request order.
        snapshots = {rid: self.source.eval_run(rid) for rid in sorted(run_ids)}
        if len({(run["dataset_id"], run["upload_id"]) for run in snapshots.values()}) != 1:
            raise CompareError(
                ErrorCode.INVALID_PARAMETERS,
                f"runs {sorted(run_ids)} use different input sources",
            )
        shared = set.intersection(*(
            {entry["identity"] for entry in run["sessions"]} for run in snapshots.values()
        ))
        if not shared:
            raise CompareError(
                ErrorCode.INVALID_PARAMETERS, f"runs {sorted(run_ids)} share no pinned sessions",
            )
        return snapshots, shared

    def pin(self, run_ids: Sequence[str]):
        """Project cells from the matching sessions under public item IDs."""
        snapshots, shared = self.match(run_ids)
        statuses = {rid: run["status"] for rid, run in snapshots.items()}
        group = _group(snapshots)
        # Compare uses the requested item ID. Saved SIDs also depend on launch settings.
        item_ids = {
            entry["identity"]: f"item:{entry['dataset_session_id']}"
            for entry in group["sessions"] if entry["identity"] in shared
        }
        group["sessions"] = [{**entry, "session_id": item_ids[entry["identity"]]}
                             for entry in group["sessions"] if entry["identity"] in shared]
        group["session_count"] = len(shared)
        group["blocked"] = None
        scoped = any(len(run["sessions"]) != len(shared) for run in snapshots.values())
        if scoped:
            group["progress"] = {"done_units": 0, "total_units": 0}
            group["cancelled_at"] = None
        cells = []
        for (rid, snapshot), combo in zip(snapshots.items(), group["combos"], strict=True):
            session_ids = {entry["session_id"]: entry["identity"] for entry in snapshot["sessions"]}
            canonical = {sid: item_ids[item] for sid, item in session_ids.items() if item in shared}
            attempts = self.source.cells(rid)
            latest = final_attempts(attempts)
            if (len(snapshot["sessions"]) > self.max_runs or len(attempts) > self.max_attempts
                    or len(latest) > self.max_runs):
                raise ReadLimitExceeded(rid)
            if any(c["sid"] not in session_ids for c in attempts):
                raise SourceNotFound("cell outside eval run")
            detection = snapshot["combo"]["engine"] == DETECT_ENGINE
            blocked = gate(snapshot, attempts, compare_failed=detection)
            if blocked and not group["blocked"]:
                group["blocked"] = blocked
            cells.extend({**c, "sid": canonical[c["sid"]], "source_sid": c["sid"]}
                         for c in attempts if c["sid"] in canonical)
            if scoped:
                used = [cell for cell in latest if cell["sid"] in canonical]
                done = sum(cell["status"] == "done" for cell in used)
                group["progress"]["done_units"] += done
                group["progress"]["total_units"] += len(used)
                combo["failed_units"] = sum(cell["status"] == "failed" for cell in used)
                if done == len(used) and snapshot["status"] in TERMINAL_RUN_STATES:
                    combo["status"] = "done"
                elif snapshot["cancelled_at"] and (
                    not group["cancelled_at"] or snapshot["cancelled_at"] > group["cancelled_at"]
                ):
                    group["cancelled_at"] = snapshot["cancelled_at"]
        return statuses, group, cells

    def load(self, run_ids: Sequence[str]) -> CompareProjection:
        """Match pinned session inputs and check saved outputs once all selected runs end."""
        statuses, group, cells = self.pin(run_ids)
        cached = self.cache.get(statuses, cells)
        if cached is not None:
            return cached
        if group["blocked"]:
            projection = CompareProjection(group, {}, (), tuple(cells))
            self.cache.put(statuses, cells, projection)
            return projection
        entries = {s["session_id"]: s for s in group["sessions"]}
        sessions, transcripts, golds = {}, {}, {}
        for sid, entry in entries.items():
            sha = entry.get("gold_sha256")
            if sha and sha not in golds:
                gold = self.source.gold(sha)
                if canonical_sha256(gold) != sha:
                    raise GoldHashMismatch(sha)
                golds[sha] = project_gold(gold)
            human = golds[sha] if sha else GoldProjection(None, {}, {}, None, None)
            sessions[sid] = LoadedSession(human, ())
        runs, turns_by_session = [], {}
        for cell in final_attempts(cells):
            if cell["status"] != "done" or not cell.get("run_id"):
                continue
            sid, rid = cell["source_sid"], cell["run_id"]
            canonical_sid = cell["sid"]
            doc = self.source.run_doc(sid, rid)
            engine = doc["engine"]
            try:
                report = self.source.report(sid, rid)
            except SourceNotFound:
                report = None
            try:
                parsed = (
                    ParsedRun(engine=engine, status="unparseable", reason=REASON_REPORT_MISSING)
                    if report is None else parse_report(engine, report, run_id=rid))
            except InvalidReportTip as exc:
                parsed = _tip_failure(engine, rid, exc)
            if sid not in transcripts:
                transcripts[sid] = self.source.transcript(sid)
            try:
                turns = project_transcript(doc, transcripts[sid])
            except TranscriptChanged:
                turns = ()
                sessions[canonical_sid] = LoadedSession(sessions[canonical_sid].gold, (), True)
            runs.append(LoadedRun(dict(cell), doc, parsed, turns,
                                  estimate_route_cost(self.prices, doc)))
            turns_by_session.setdefault(canonical_sid, []).append(turns)
        for sid, turns in turns_by_session.items():
            session = sessions[sid]
            if not session.transcript_changed:
                sessions[sid] = LoadedSession(session.gold, _common_turns(turns))
        checked_runs = tuple(
            replace(run, parsed=verify_tip_quotes(run.parsed, run.cell["run_id"], run.turns))
            if run.parsed.tips and not sessions[run.cell["sid"]].transcript_changed else run
            for run in runs
        )
        projection = CompareProjection(group, sessions, checked_runs, tuple(dict(c) for c in cells))
        self.cache.put(statuses, cells, projection)
        return projection

    def session_run_turns(self, projection: CompareProjection, sid: str
                          ) -> dict[str, tuple[TurnView, ...]]:
        """Reverify this session's saved transcripts after a terminal cache hit."""
        if sid not in projection.sessions:
            raise SourceNotFound(sid)
        transcripts, turns = {}, {}
        for run in projection.runs:
            if run.cell["sid"] != sid:
                continue
            source_sid = run.cell["source_sid"]
            if source_sid not in transcripts:
                transcripts[source_sid] = self.source.transcript(source_sid)
            turns[run.cell["run_id"]] = project_transcript(run.doc, transcripts[source_sid])
        return turns

    def session_transcript(self, projection: CompareProjection, sid: str) -> tuple[TurnView, ...]:
        """Return verified source context in the same transcript and roles as the line view."""
        run = next((run for run in projection.runs if run.cell["sid"] == sid), None)
        if run is None:
            raise SourceNotFound(sid)
        source = self.source.transcript(run.cell["source_sid"])
        return project_transcript(run.doc, source, include_ungraded=True)

    def session_turns(self, projection: CompareProjection, sid: str) -> tuple[TurnView, ...]:
        """Return the freshly verified turns that all selected results have in common."""
        turns = self.session_run_turns(projection, sid)
        return _common_turns(list(turns.values())) if turns else ()


def _common_turns(turns_by_run):
    """Keep turns inside every result's coded span, in transcript order."""
    shared = set.intersection(*({turn.id for turn in turns} for turns in turns_by_run))
    return tuple(turn for turn in turns_by_run[0] if turn.id in shared)
