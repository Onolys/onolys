"""The single offset-resolution function: exact, normalized, guarded fuzzy, ellipsis, hint."""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from rapidfuzz import fuzz

from onolys_engine.constants import (
    LOCATE_FUZZY_MIN_LEN,
    LOCATE_FUZZY_THRESHOLD,
    LOCATE_HULL_MAX,
    LOCATE_WINDOW_MAX,
    LOCATE_WINDOW_MIN,
)

from .normalize import normalize

_TIER_RANK = {"exact": 0, "normalized": 1, "fuzzy": 2}
_ELLIPSIS = re.compile(r"\[\s*(?:\.{3,}|…)\s*\]|\.{3,}|…")
_TOKEN = re.compile(r"\w+(?:'\w+)*")
_NUMBER_WORDS = frozenset(
    "zero one two three four five six seven eight nine ten eleven twelve once twice thrice "
    "daily weekly monthly yearly hourly nightly".split()
)
_NEGATORS = frozenset("no not never none nobody nothing neither nor without cannot".split())


class LocateConfig(Protocol):
    """The two fuzzy-match knobs `locate` reads (any Settings-like object satisfies this)."""

    fuzzy_threshold: float
    fuzzy_min_len: int


@dataclass(frozen=True)
class FuzzyConfig:
    fuzzy_threshold: float = LOCATE_FUZZY_THRESHOLD
    fuzzy_min_len: int = LOCATE_FUZZY_MIN_LEN


LOCATE_CFG = FuzzyConfig()


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    tier: str
    score: float
    occurrences: int = 1


def _pick(starts: list[int], hint: int | None) -> int:
    if hint is None or len(starts) == 1:
        return starts[0]
    return min(starts, key=lambda s: (abs(s - hint), s))


def _trim(text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if end > start else None


def _find_all(hay: str, needle: str) -> list[int]:
    """Start offsets of `needle` in `hay` that begin and end on a word boundary ("you" is not
    found inside "young")."""
    out, i = [], hay.find(needle)
    while i != -1:
        end = i + len(needle)
        starts_mid_word = i > 0 and needle[0].isalnum() and hay[i - 1].isalnum()
        ends_mid_word = end < len(hay) and needle[-1].isalnum() and hay[end].isalnum()
        if not (starts_mid_word or ends_mid_word):
            out.append(i)
        i = hay.find(needle, i + 1)
    return out


_TOKEN_TYPO_MIN = 75


def _tokens_differ_by_typos(needle: str, window: str) -> bool:
    """True when every word present on one side only has a close spelling on the other
    (a typo); False when a word was swapped for a different word."""
    a, b = Counter(_TOKEN.findall(needle)), Counter(_TOKEN.findall(window))
    only_a, only_b = list((a - b).elements()), list((b - a).elements())
    for left, right in ((only_a, only_b), (only_b, only_a)):
        for tok in left:
            if not right or max(fuzz.ratio(tok, o) for o in right) < _TOKEN_TYPO_MIN:
                return False
    return True


def _guard_tokens(s: str) -> Counter:
    c: Counter = Counter()
    for tok in _TOKEN.findall(s):
        if (
            any(ch.isdigit() for ch in tok)
            or tok in _NUMBER_WORDS
            or tok in _NEGATORS
            or tok.endswith("n't")
        ):
            c[tok] += 1
    return c


def _locate_one(text: str, needle: str, hint: int | None, cfg: LocateConfig) -> Match | None:
    stripped = needle.strip()
    if not stripped:
        return None
    # Tier 1: exact
    starts = _find_all(text, stripped)
    if starts:
        s = _pick(starts, hint)
        return Match(s, s + len(stripped), "exact", 100.0, len(starts))
    # Tier 2: normalized
    ntext, imap = normalize(text)
    nneedle, _ = normalize(stripped)
    nneedle = nneedle.strip()
    if not nneedle:
        return None
    starts = _find_all(ntext, nneedle)
    if starts:
        if hint is None:
            a = starts[0]
        else:
            a = min(starts, key=lambda x: (abs(imap[x] - hint), x))
        t = _trim(text, imap[a], imap[a + len(nneedle) - 1] + 1)
        if t:
            return Match(t[0], t[1], "normalized", 100.0, len(starts))
        return None
    # Tier 3: guarded fuzzy
    if len(nneedle) < cfg.fuzzy_min_len or len(nneedle) > len(ntext):
        return None
    al = fuzz.partial_ratio_alignment(nneedle, ntext, score_cutoff=cfg.fuzzy_threshold)
    if al is None or al.score < cfg.fuzzy_threshold:
        return None
    ds, de = al.dest_start, al.dest_end
    while 0 < ds < len(ntext) and ntext[ds - 1].isalnum() and ntext[ds].isalnum():
        ds -= 1
    while 0 < de < len(ntext) and ntext[de - 1].isalnum() and ntext[de].isalnum():
        de += 1
    window = ntext[ds:de].strip()
    if not window:
        return None
    ratio = len(window) / len(nneedle)
    if not LOCATE_WINDOW_MIN <= ratio <= LOCATE_WINDOW_MAX:
        return None
    if _guard_tokens(nneedle) != _guard_tokens(window):
        return None
    if not _tokens_differ_by_typos(nneedle, window):
        return None
    lead = len(ntext[ds:de]) - len(ntext[ds:de].lstrip())
    a, b = ds + lead, ds + lead + len(window)
    t = _trim(text, imap[a], imap[b - 1] + 1)
    if not t:
        return None
    return Match(t[0], t[1], "fuzzy", float(al.score))


def locate(text: str, needle: str, hint: int | None, cfg: LocateConfig) -> Match | None:
    """Find `needle` in `text`. Offsets are code points in `text` exactly as received."""
    whole = _locate_one(text, needle, hint, cfg)
    if whole is not None and whole.tier != "fuzzy":
        return whole
    if not _ELLIPSIS.search(needle):
        return whole
    frags = [f.strip() for f in _ELLIPSIS.split(needle) if f.strip()]
    if not frags:
        return None
    pos, matches = 0, []
    for f in frags:
        m = _locate_one(text[pos:], f, None if hint is None else hint - pos, cfg)
        if m is None:
            return None
        matches.append(Match(m.start + pos, m.end + pos, m.tier, m.score, m.occurrences))
        pos = matches[-1].end
    start, end = matches[0].start, matches[-1].end
    if len(matches) > 1 and (end - start) > LOCATE_HULL_MAX * sum(len(f) for f in frags):
        return None
    tier = max((m.tier for m in matches), key=_TIER_RANK.__getitem__)
    return Match(start, end, tier, min(m.score for m in matches), matches[0].occurrences)
