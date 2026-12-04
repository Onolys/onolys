"""Spread billed variable dollars (llm, stt, voice) onto sessions; attributed == billed to the cent.

Pure stdlib. Inputs are plain dicts/lists (the source adapters produce them, never uids):

    sessions:    [{"id": str, "completed": bool}]          every session started in the window
                 ("completed" = report published, i.e. `latest_report_version` set)
    runs:        [{"session_id": str, "status": str,        status "failed" = failed run (retries
                  "cost_usd": float | None,                 are separate runs and count as runs)
                  "input_tokens": int, "output_tokens": int}]   `run_info.usage` fields; cost_usd
                                                            None/missing = unpriced
    recordings:  [{"session_id": str, "duration_ms": int,   adapter sets "in_window" False for
                  "in_window": bool (default True)}]        sessions whose transcribe step started
                                                            outside the window (weight 0)
    interviews:  [{"session_id": str | None,                 `interviews.session_id`, None = orphan
                  "duration_s": float}]
    billed:      {"llm": usd, "stt": usd, "voice": usd}      from the billing export / provider APIs

Pools: llm weighted by run cost (unpriced runs: input + 5*output tokens, scaled to priced runs),
stt by recording duration_ms, voice by interview duration_s. Each pool is rounded to whole cents
with the largest-remainder method (ties by input order), so amounts sum exactly to billed.
$ that cannot land on a listed session (unknown session id, orphan interview, or a pool with
zero weight) goes to the orphan bucket, loaded on the all-sessions total. An interview and the
session it creates are one session (counted once); interviews also keep their own count/minutes/$.
Failed runs stay in every total and also appear on their own line.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from fractions import Fraction

POOLS = ("llm", "stt", "voice")
FAILED = "failed"
TOKEN_OUT_WEIGHT = 5


def _cents(usd: float) -> int:
    return round(float(usd) * 100)


def _spread(total_cents: int, weights: list[Fraction]) -> list[int]:
    """Largest-remainder split of total_cents by weights; sums exactly to total_cents."""
    wsum = sum(weights)
    if total_cents <= 0 or wsum <= 0:
        return [0] * len(weights)
    exact = [Fraction(total_cents) * w / wsum for w in weights]
    out = [int(e) for e in exact]  # floor (non-negative)
    left = total_cents - sum(out)
    order = sorted(range(len(weights)), key=lambda i: (-(exact[i] - out[i]), i))
    for i in order[:left]:
        out[i] += 1
    return out


def _run_weights(runs: list[Mapping]) -> tuple[list[Fraction], float]:
    """Dollar-scale weights per run and the $/token factor used for unpriced runs."""

    def tok(r: Mapping) -> int:
        return int(r.get("input_tokens") or 0) + TOKEN_OUT_WEIGHT * int(r.get("output_tokens") or 0)

    priced = [r for r in runs if r.get("cost_usd") is not None]
    ptokens = sum(tok(r) for r in priced)
    pcost = sum(float(r["cost_usd"]) for r in priced)
    factor = pcost / ptokens if ptokens > 0 and pcost > 0 else 1.0
    weights = [
        Fraction(float(r["cost_usd"])) if r.get("cost_usd") is not None else Fraction(tok(r) * factor)
        for r in runs
    ]
    return weights, factor


def attribute(
    sessions: Iterable[Mapping],
    runs: Iterable[Mapping],
    recordings: Iterable[Mapping],
    interviews: Iterable[Mapping],
    billed: Mapping[str, float],
) -> dict:
    sessions, runs = list(sessions), list(runs)
    recordings, interviews = list(recordings), list(interviews)
    known = {s["id"] for s in sessions}
    cents = {p: _cents(billed.get(p, 0.0)) for p in POOLS}

    per = {s["id"]: dict.fromkeys(POOLS, 0) for s in sessions}
    orphan = dict.fromkeys(POOLS, 0)
    scale: dict[str, float | None] = {}

    def land(pool: str, sid: str | None, amount: int) -> None:
        (per[sid] if sid in known else orphan)[pool] += amount

    # llm
    rw, _ = _run_weights(runs)
    llm_amounts = _spread(cents["llm"], rw)
    for r, a in zip(runs, llm_amounts, strict=True):
        land("llm", r.get("session_id"), a)
    scale["llm"] = (cents["llm"] / 100) / float(sum(rw)) if sum(rw) > 0 else None
    failed_cents = sum(a for r, a in zip(runs, llm_amounts, strict=True) if r.get("status") == FAILED)

    # stt
    sw = [
        Fraction(max(int(x.get("duration_ms") or 0), 0)) if x.get("in_window", True) else Fraction(0)
        for x in recordings
    ]
    for x, a in zip(recordings, _spread(cents["stt"], sw), strict=True):
        land("stt", x.get("session_id"), a)
    scale["stt"] = (cents["stt"] / 100) / (float(sum(sw)) / 60000) if sum(sw) > 0 else None  # $/min

    # voice
    vw = [Fraction(max(float(i.get("duration_s") or 0), 0.0)) for i in interviews]
    v_amounts = _spread(cents["voice"], vw)
    for i, a in zip(interviews, v_amounts, strict=True):
        land("voice", i.get("session_id"), a)
    scale["voice"] = (cents["voice"] / 100) / (float(sum(vw)) / 60) if sum(vw) > 0 else None  # $/min

    # pools with no weight: billed $ still has to land somewhere
    for pool, w in (("llm", rw), ("stt", sw), ("voice", vw)):
        if sum(w) <= 0:
            orphan[pool] += cents[pool]

    linked = {i["session_id"] for i in interviews if i.get("session_id") in known}
    n_linked = sum(1 for i in interviews if i.get("session_id") in known)
    iv_cents = sum(a for i, a in zip(interviews, v_amounts, strict=True))
    iv_orphan_cents = sum(a for i, a in zip(interviews, v_amounts, strict=True) if i.get("session_id") not in known)

    def total(d: Mapping[str, int]) -> int:
        return sum(d.values())

    def group(ids: set[str]) -> dict:
        sess = [s for s in sessions if s["id"] in ids]
        c = sum(total(per[s["id"]]) for s in sess)
        done = sum(1 for s in sess if s.get("completed"))
        return {
            "started": len(sess),
            "completed": done,
            "variable": c / 100,
            "per_completed": c / 100 / done if done else None,
            "per_attempted": c / 100 / len(sess) if sess else None,
        }

    all_c = sum(total(v) for v in per.values()) + total(orphan)
    n_done = sum(1 for s in sessions if s.get("completed"))
    failed_runs = [r for r in runs if r.get("status") == FAILED]
    all_row = {
        "started": len(sessions),
        "completed": n_done,
        "variable": all_c / 100,
        "per_completed": all_c / 100 / n_done if n_done else None,
        "per_attempted": all_c / 100 / len(sessions) if sessions else None,
    }
    return {
        "billed": {p: cents[p] / 100 for p in POOLS},
        "attributed": {
            p: (sum(v[p] for v in per.values()) + orphan[p]) / 100 for p in POOLS
        },
        "scale": scale,  # llm: billed / weighted-estimate; stt, voice: billed $ per minute
        "per_session": {sid: {**{p: v[p] / 100 for p in POOLS}, "total": total(v) / 100} for sid, v in per.items()},
        "orphan": {**{p: orphan[p] / 100 for p in POOLS}, "total": total(orphan) / 100},
        "rows": {
            "all": all_row,
            "upload": group(known - linked),
            "interview": group(linked),
        },
        "failed_runs": {"count": len(failed_runs), "usd": failed_cents / 100},
        "runs": len(runs),
        "interviews": {
            "count": len(interviews),
            "linked": n_linked,
            "orphan": len(interviews) - n_linked,
            "minutes": sum(max(float(i.get("duration_s") or 0), 0.0) for i in interviews) / 60,
            "usd": iv_cents / 100,
            "orphan_usd": iv_orphan_cents / 100,
        },
    }
