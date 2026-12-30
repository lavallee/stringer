"""The chronology, derived: dated events from the sources, in order, with what the record says
about them that a person should see. Pure: no file, network or clock access; the feature
(``features/chronology.py``) reads the records and the held copies and passes them in.

The record (``story/chronology.json``, owned by the chronology feature) holds events:

    {id: "E1", when: {date: "YYYY[-MM[-DD]]" | null, precision: "day"|"month"|"year"|"range"|"undated",
     end?: "YYYY[-MM[-DD]]", as_stated: "<the source's own words for the time>"}, what: "<one sentence>",
     sources: [{source, passage}], cast: [ids], names?: [unresolved names], claims: [ids],
     status: "proposed"|"kept"|"set aside", by, at, held?: [{code, says}], merged_from?: [ids],
     merged_into?: id, merges?: [...], ruled?: {by, at, status, reason?}}

Ids: ``E`` plus a number for events. flip uses A F T C Q D K R; stringer uses S AU RQ P B AS ST
and, for the cast, ``PE`` (a person) and ``OG`` (an organisation). ``E`` is no one else's.

What is derived here, never typed:

- ``date_support``: whether the date recorded is what the source's own words say, at the
  precision they say it. A date the words do not state is never taken as stated.
- ``ordered``: mixed precision in one order. A year-only event sorts at the head of its year and
  a month-only one at the head of its month, in either direction, and says so in its label.
- ``groups``: the same event reported by several sources (dates compatible within their
  precision, and overlapping wording or the same claims), shown as one row. Derived on every
  read, so it is reversible: a person keeps two apart, or merges them for good.
- ``conflicts``: what looks like the same event with incompatible dates or different figures.
  Surfaced, never merged.
- ``gaps``: stretches of time the questions say matter that the chronology does not cover.
- ``date_mentions`` and ``residue``: claims that mention a date no event places.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date as _date
from typing import Any

from . import standards as S

PRECISIONS = ("day", "month", "year", "range", "undated")
STATUSES = ("proposed", "kept", "set aside")
EVENT_PREFIX = "E"
EVENT_ID = re.compile(r"^E\d+$")

#: Two events whose words overlap this much (shared content words over all) read as one event.
SAME_WORDING = 0.45
#: With a person or organisation in common, this much overlap is enough.
SAME_WORDING_WITH_CAST = 0.3
#: Wording this close, with dates that cannot both be right, is a conflict.
CONFLICT_WORDING = 0.6
#: Words that name which step of a process an event is: two events whose words differ in one of
#: these are two steps, never one event told twice.
STEP_WORDS = frozenset(["preliminary", "tentative", "final", "first", "second", "third", "fourth", "initial", "interim", "revised", "amended", "proposed", "adopted", "draft", "special", "regular", "annual", "emergency", "supplemental"])
#: Different figures in otherwise these-much-the-same words (figures aside) are a dispute over a figure.
FIGURES_WORDING = 0.8
#: Dates further apart than this are read as two occurrences (a budget adopted each year), not a conflict.
CONFLICT_WINDOW_DAYS = 120
#: Two day-dated events this few days apart, from different sources, sharing a word that at most
#: this share of the chronology's events use, may be one happening dated differently.
NEAR_DAYS = 7
NEAR_RARE = 0.08
NEAR_SHARE = 0.5
#: A stretch with no event, inside the span the questions ask about, this long or longer is a gap.
GAP_MIN_DAYS = 365
#: Longest ``what``.
WHAT_MAX = 300

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
_MON = {**_MONTHS, **{k[:3]: v for k, v in _MONTHS.items()}, "sept": 9}
_MONTH_RE = r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?"
_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
_PREC_RANK = {"year": 0, "month": 1, "range": 1, "day": 2}


# --- dates --------------------------------------------------------------------------------

def parse_date(s: Any) -> tuple[int, int | None, int | None] | None:
    """``"2026-05-04"`` -> (2026, 5, 4); ``"2026"`` -> (2026, None, None); anything else None."""
    m = _DATE_RE.match(s) if isinstance(s, str) else None
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)) if m.group(2) else None, int(m.group(3)) if m.group(3) else None
    try:
        _date(y, mo or 1, d or 1)
    except ValueError:
        return None
    if not 1000 <= y <= 2999:
        return None
    return y, mo, d


def granularity(parts: tuple[int, int | None, int | None]) -> str:
    return "day" if parts[2] else "month" if parts[1] else "year"


def _last_day(y: int, m: int) -> int:
    return (_date(y + (m == 12), m % 12 + 1, 1) - _date(y, m, 1)).days


def bounds(parts: tuple[int, int | None, int | None]) -> tuple[int, int]:
    """The first and last day a date of this precision could be, as ordinals."""
    y, m, d = parts
    if d:
        o = _date(y, m, d).toordinal()  # type: ignore[arg-type]
        return o, o
    if m:
        return _date(y, m, 1).toordinal(), _date(y, m, _last_day(y, m)).toordinal()
    return _date(y, 1, 1).toordinal(), _date(y, 12, 31).toordinal()


def check_when(when: Any) -> tuple[dict[str, Any] | None, str | None]:
    """A ``when`` as recorded, cleaned, or why it cannot be."""
    if not isinstance(when, Mapping):
        return None, "when must be an object: {date, precision, as_stated}"
    precision = when.get("precision")
    as_stated = when.get("as_stated")
    if as_stated is None:
        as_stated = ""
    if not isinstance(as_stated, str) or len(as_stated) > 200:
        return None, "when.as_stated must be the source's own words for the time (at most 200 characters)"
    as_stated = " ".join(as_stated.split())
    if precision not in PRECISIONS:
        return None, f"when.precision must be one of: {', '.join(PRECISIONS)}"
    if precision == "undated":
        if when.get("date") not in (None, ""):
            return None, "an undated event has no date (date: null)"
        return {"date": None, "precision": "undated", "as_stated": as_stated}, None
    if not as_stated:
        return None, "when.as_stated must give the source's own words for the date"
    start = parse_date(when.get("date"))
    if start is None:
        return None, "when.date must be a real date written YYYY, YYYY-MM or YYYY-MM-DD"
    out: dict[str, Any] = {"date": when["date"], "precision": precision}
    if precision == "range":
        end = parse_date(when.get("end"))
        if end is None:
            return None, "a range needs when.end, written YYYY, YYYY-MM or YYYY-MM-DD"
        if bounds(end)[1] < bounds(start)[0]:
            return None, "when.end is before when.date"
        out["end"] = when["end"]
    else:
        if when.get("end") not in (None, ""):
            return None, "only a range has an end"
        if granularity(start) != precision:
            return None, f"a {precision} needs a date written {'YYYY-MM-DD' if precision == 'day' else 'YYYY-MM' if precision == 'month' else 'YYYY'}"
    out["as_stated"] = as_stated
    return out, None


def interval(when: Mapping[str, Any] | None) -> tuple[int, int] | None:
    """The days an event could fall on, as ordinals; None if it is undated."""
    if not when or when.get("precision") == "undated":
        return None
    start = parse_date(when.get("date"))
    if start is None:
        return None
    lo, hi = bounds(start)
    if when.get("precision") == "range":
        end = parse_date(when.get("end"))
        if end is not None:
            hi = max(hi, bounds(end)[1])
    return lo, hi


def stated_dates(text: str) -> list[tuple[int | None, int | None, int | None]]:
    """The dates written in a phrase, as (year, month, day) with what it does not say left None.
    Fiscal years name both calendar years they span ("FY2026-27", "2026-27")."""
    t = str(text or "")
    out: list[tuple[int | None, int | None, int | None]] = []
    used: list[tuple[int, int]] = []

    def take(m: re.Match, item: tuple[int | None, int | None, int | None]) -> None:
        if any(a < m.end() and m.start() < b for a, b in used):
            return
        used.append((m.start(), m.end()))
        out.append(item)

    mon = lambda s: _MON.get(s.lower().rstrip("."))  # noqa: E731
    for m in re.finditer(rf"\b{_MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", t, re.IGNORECASE):
        if int(m.group(2)) <= 31:
            take(m, (int(m.group(3)) if m.group(3) else None, mon(m.group(1)), int(m.group(2))))
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_RE}(?:,?\s+(\d{{4}}))?\b", t, re.IGNORECASE):
        if int(m.group(1)) <= 31:
            take(m, (int(m.group(3)) if m.group(3) else None, mon(m.group(2)), int(m.group(1))))
    for m in re.finditer(r"\b(\d{4})([-.])(\d{2})\2(\d{2})\b", t):
        # 2026-05-04, and 2026.05.04 as file names and minutes write it
        if 1 <= int(m.group(3)) <= 12 and 1 <= int(m.group(4)) <= 31:
            take(m, (int(m.group(1)), int(m.group(3)), int(m.group(4))))
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", t):
        y = int(m.group(3))
        take(m, (y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2))))
    for m in re.finditer(rf"\b{_MONTH_RE}(?:,?\s+(?:of\s+)?(\d{{4}}))\b", t, re.IGNORECASE):
        take(m, (int(m.group(2)), mon(m.group(1)), None))
    # A fiscal or school year ("2026-27", "FY2011-12") before a year and month: "2011-12" is a
    # fiscal year far more often than December 2011.
    for m in re.finditer(r"\b(?:FY\s?)?(\d{4})\s?[-–/]\s?(\d{2}|\d{4})\b(?!-\d)", t, re.IGNORECASE):
        a, b = int(m.group(1)), m.group(2)
        bb = int(b) if len(b) == 4 else (a // 100) * 100 + int(b)
        if bb == a + 1 and not any(x < m.end() and m.start() < y for x, y in used):
            used.append((m.start(), m.end()))
            out += [(a, None, None), (bb, None, None)]
    for m in re.finditer(r"\b(\d{4})-(0[1-9]|1[0-2])\b(?!-\d)", t):
        take(m, (int(m.group(1)), int(m.group(2)), None))
    for m in re.finditer(r"\bFY\s?'?(\d{4}|\d{2})\b", t, re.IGNORECASE):
        # A fiscal year named by one year ends in it and starts in the year before.
        y = int(m.group(1))
        y = y + 2000 if y < 100 else y
        if not any(a < m.end() and m.start() < b for a, b in used):
            used.append((m.start(), m.end()))
            out += [(y - 1, None, None), (y, None, None)]
    for m in re.finditer(r"\b(1[89]\d{2}|20\d{2})\b", t):
        take(m, (int(m.group(1)), None, None))
    for m in re.finditer(rf"\b{_MONTH_RE}\b", t):
        # A bare month: only as a word, so "may" (the verb) is not a month.
        if m.group(0)[0].isupper() and not (m.group(0).lower() == "may" and not re.match(r"\s+(?:\d|of\b|in\b)", t[m.end():])):
            take(m, (None, mon(m.group(1)), None))
    return out


def _support_point(parts: tuple[int, int | None, int | None], stated: list[tuple[int | None, int | None, int | None]]) -> tuple[str, str]:
    """How the words support one point: stated, inferred (not said, not contradicted),
    over-precise (they say less than recorded), or contradicts."""
    y, m, d = parts
    years = {s[0] for s in stated if s[0]}
    exact = [s for s in stated if s[1] is not None]
    if d:
        if any(s == (y, m, d) for s in stated) or (any(s[1:] == (m, d) and s[0] is None for s in stated) and y in years):
            return "stated", ""
        if any(s[1:] == (m, d) and s[0] is None for s in stated) and not years:
            return "inferred", "the words give the day and month but not the year"
        if any(s[0] == y and s[1] == m and s[2] is None for s in stated) and not any(s[2] for s in stated):
            return "over-precise", "the words give the month, not the day"
        if any(s[1] is not None and s[2] is not None and (s[1], s[2]) != (m, d) for s in stated) or (years and y not in years):
            return "contradicts", "the words give a different date"
        if y in years and not exact:
            return "over-precise", "the words give the year, not the day"
        return "inferred", "the words do not state this date"
    if m:
        if any(s[0] == y and s[1] == m for s in stated) or (any(s[1] == m and s[0] is None for s in stated) and y in years):
            return "stated", ""
        if any(s[1] == m and s[0] is None for s in stated) and not years:
            return "inferred", "the words give the month but not the year"
        if any(s[1] is not None and s[1] != m for s in stated) or (years and y not in years):
            return "contradicts", "the words give a different month or year"
        if y in years:
            return "over-precise", "the words give the year, not the month"
        return "inferred", "the words do not state this month"
    if y in years:
        return "stated", ""
    if years:
        return "contradicts", "the words give a different year"
    return "inferred", "the words do not state this year"


def date_support(when: Mapping[str, Any] | None) -> dict[str, str]:
    """Whether the date recorded is what ``as_stated`` says: ``{level, why}``, level one of
    stated, inferred, over-precise, contradicts, undated."""
    if not when or when.get("precision") == "undated":
        return {"level": "undated", "why": "no source dates it"}
    stated = stated_dates(when.get("as_stated") or "")
    points = [parse_date(when.get("date"))]
    if when.get("precision") == "range":
        points.append(parse_date(when.get("end")))
    worst, why = "stated", ""
    order = ("stated", "inferred", "over-precise", "contradicts")
    for p in points:
        if p is None:
            return {"level": "contradicts", "why": "the date cannot be read"}
        level, because = _support_point(p, stated)
        if order.index(level) > order.index(worst):
            worst, why = level, because
    return {"level": worst, "why": why}


_MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _point_label(parts: tuple[int, int | None, int | None]) -> str:
    y, m, d = parts
    if d:
        return f"{d} {_MONTH_NAMES[m - 1]} {y}"  # type: ignore[index]
    if m:
        return f"{_MONTH_NAMES[m - 1]} {y}"
    return str(y)


def date_label(when: Mapping[str, Any] | None) -> str:
    """The date in the precision the source supports: "4 May 2026", "May 2026", "2026",
    "July 2026 to June 2027", "Undated"."""
    if not when or when.get("precision") == "undated":
        return "Undated"
    start = parse_date(when.get("date"))
    if start is None:
        return "Undated"
    if when.get("precision") == "range":
        end = parse_date(when.get("end"))
        if end is not None:
            return f"{_point_label(start)} to {_point_label(end)}"
    return _point_label(start)


def sort_key(event: Mapping[str, Any], newest_first: bool = False) -> tuple:
    """Year, then (within a year) year-only events first, then months, then (within a month)
    month-only events first, then days. ``newest_first`` reverses the years, months and days but
    keeps the coarser events at the head of their year or month. Undated events sort last."""
    when = event.get("when") or {}
    start = parse_date(when.get("date")) if when.get("precision") != "undated" else None
    n = _id_number(event.get("id"))
    if start is None:
        return (1, 0, 0, 0, 0, 0, 0, n)
    y, m, d = start
    s = -1 if newest_first else 1
    hi = (interval(when) or (0, 0))[1]
    return (0, s * y, 1 if m else 0, s * (m or 0), 1 if d else 0, s * (d or 0), s * hi, n)


def ordered(events: Iterable[Mapping[str, Any]], newest_first: bool = False) -> list[Mapping[str, Any]]:
    return sorted(events, key=lambda e: sort_key(e, newest_first))


def _id_number(i: Any) -> int:
    m = re.search(r"\d+", str(i or ""))
    return int(m.group()) if m else 0


# --- the same event, and conflicts --------------------------------------------------------

def live(events: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Events that stand on the chronology: not set aside and not merged into another."""
    return [e for e in events if e.get("status") != "set aside" and not e.get("merged_into")]


def wording(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """Shared content words of two events' ``what``, over all of them (0 to 1)."""
    x, y = S.content_words(a.get("what") or ""), S.content_words(b.get("what") or "")
    return len(x & y) / len(x | y) if x and y else 0.0


def _pair(a: Any, b: Any) -> tuple[str, str]:
    return (a, b) if str(a) <= str(b) else (b, a)


def apart_pairs(rows: Iterable[Mapping[str, Any]] | None) -> set[tuple[str, str]]:
    out = set()
    for r in rows or []:
        ids = r.get("ids") if isinstance(r, Mapping) else None
        if isinstance(ids, list) and len(ids) == 2:
            out.add(_pair(*ids))
    return out


def _overlap(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    ia, ib = interval(a.get("when")), interval(b.get("when"))
    return bool(ia and ib and ia[0] <= ib[1] and ib[0] <= ia[1])


def _distance(a: Mapping[str, Any], b: Mapping[str, Any]) -> int | None:
    ia, ib = interval(a.get("when")), interval(b.get("when"))
    if not ia or not ib:
        return None
    return max(0, ia[0] - ib[1], ib[0] - ia[1])


def _figures(e: Mapping[str, Any]) -> set[str]:
    return set(S.split_figures(e.get("what") or "")[0])


def _shared(a: Mapping[str, Any], b: Mapping[str, Any], key: str) -> set[str]:
    return set(a.get(key) or []) & set(b.get(key) or [])


def _sources(e: Mapping[str, Any]) -> set[str]:
    return {str(x.get("source")) for x in e.get("sources") or [] if isinstance(x, Mapping)}


def _plain_words(e: Mapping[str, Any]) -> set[str]:
    return {w for w in S.content_words(e.get("what") or "") if not re.fullmatch(r"[\d.,$%]+", w)}


def looks_same(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Whether two events read as one happening, whatever their dates say. Their words overlap
    enough, or somewhat with a person, organisation or claim in common. A shared claim alone is
    not enough: one claim can rest on several steps of a process."""
    if (_plain_words(a) ^ _plain_words(b)) & STEP_WORDS:
        return False  # a preliminary vote and a final one are two steps, however alike the words
    w = wording(a, b)
    if w >= SAME_WORDING:
        return True
    return w >= SAME_WORDING_WITH_CAST and bool(_shared(a, b, "cast") or _shared(a, b, "claims"))


def same_passage(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Whether two events rest on one passage of one source (one inside the other): with dates
    that agree and no step word between them, they are one event recorded twice."""
    if (_plain_words(a) ^ _plain_words(b)) & STEP_WORDS:
        return False
    for x in a.get("sources") or []:
        for y in b.get("sources") or []:
            if x.get("source") == y.get("source"):
                px, py = " ".join(S.words(x.get("passage") or "")), " ".join(S.words(y.get("passage") or ""))
                if px and py and (f" {px} " in f" {py} " or f" {py} " in f" {px} "):
                    return True
    return False


def _different_figures(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    fa, fb = _figures(a), _figures(b)
    return bool(fa and fb and fa != fb)


def in_series(e: Mapping[str, Any], events: Iterable[Mapping[str, Any]]) -> bool:
    """Whether a source tells this event as one of a series: the same source has another event in
    nearly the same words on another date (a meeting listed every month, a deadline each year)."""
    mine = _sources(e)
    return any(o is not e and o.get("id") != e.get("id") and mine & _sources(o) and wording(e, o) >= CONFLICT_WORDING
               and not _overlap(e, o) and interval(o.get("when")) for o in events)


def conflict_between(a: Mapping[str, Any], b: Mapping[str, Any], events: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any] | None:
    """Why two events conflict, or None. A conflict is two different sources telling what reads as
    one happening differently: incompatible dates, or different figures in otherwise the same
    words. Events that share a source are never in conflict here (a source listing a series of
    meetings, or two adjustments in one resolution, is not disputing itself)."""
    if _sources(a) & _sources(b) or (_plain_words(a) ^ _plain_words(b)) & STEP_WORDS:
        return None
    pa, pb = _plain_words(a), _plain_words(b)
    same_words = len(pa & pb) / len(pa | pb) if pa and pb else 0.0
    if _overlap(a, b) and _different_figures(a, b) and same_words >= FIGURES_WORDING:
        fa, fb = _figures(a), _figures(b)
        return {"kind": "figures", "says": f"{a['id']} and {b['id']} look like one event on the same date, but give different figures "
                                           f"({', '.join(sorted(fa - fb)) or '—'} against {', '.join(sorted(fb - fa)) or '—'})."}
    dist = _distance(a, b)
    if dist and dist <= CONFLICT_WINDOW_DAYS and not _different_figures(a, b) and wording(a, b) >= CONFLICT_WORDING \
            and not in_series(a, events) and not in_series(b, events):
        return {"kind": "date", "says": f"{a['id']} and {b['id']} look like one event, but their sources date it "
                                        f"{date_label(a.get('when'))} and {date_label(b.get('when'))}."}
    return None


_GENERIC = frozenset(["list", "lists", "listed", "announce", "announced", "announces", "set", "sets", "held", "hold", "holds", "scheduled", "schedule", "posted", "post", "published", "publish", "issued", "issue", "record", "records", "recorded"])
_CALENDAR = frozenset(m.lower() for m in _MONTH_NAMES) | frozenset(
    ["jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"])


def _told_words(e: Mapping[str, Any]) -> set[str]:
    """The content words of an event and its passages, without figures, calendar words or the
    verbs every listing uses."""
    text = " ".join([str(e.get("what") or ""), *(str(s.get("passage") or "") for s in e.get("sources") or [] if isinstance(s, Mapping))])
    return {w for w in S.content_words(text) if not re.fullmatch(r"[\d.,$%']+", w) and w not in _CALENDAR and w not in _GENERIC}


def rare_words(events: Sequence[Mapping[str, Any]]) -> tuple[dict[str, set[str]], dict[str, int], int]:
    """Each event's told words; in how many distinct passages each word occurs (an event recorded
    twice from one passage counts once); and the most passages a word may be in to count as rare."""
    words = {str(e.get("id")): _told_words(e) for e in events}
    seen: dict[tuple, set[str]] = {}
    for e in events:
        key = tuple(sorted((str(x.get("source")), " ".join(S.words(x.get("passage") or ""))) for x in e.get("sources") or [] if isinstance(x, Mapping)))
        seen.setdefault(key, set()).update(words[str(e.get("id"))])
    df: dict[str, int] = {}
    for ws in seen.values():
        for w in ws:
            df[w] = df.get(w, 0) + 1
    return words, df, max(2, int(NEAR_RARE * len(seen)))


def near_date(a: Mapping[str, Any], b: Mapping[str, Any], words: Mapping[str, set[str]], df: Mapping[str, int], cut: int) -> dict[str, Any] | None:
    """Two sources dating what may be one happening a few days apart, though their words differ:
    both dated to the day, under ``NEAR_DAYS`` apart, and sharing a word few other events use
    (a board retreat on November 10 in one source and November 11 in another). Shown as a
    possible dispute; a person says whether it is one."""
    if _sources(a) & _sources(b) or (a.get("when") or {}).get("precision") != "day" or (b.get("when") or {}).get("precision") != "day":
        return None
    d = _distance(a, b)
    if not d or d > NEAR_DAYS:
        return None
    ra = {w for w in words.get(str(a.get("id")), set()) if df.get(w, 0) <= cut}
    rb = {w for w in words.get(str(b.get("id")), set()) if df.get(w, 0) <= cut}
    # the rare words they share must be much of what is distinctive about the barer of the two
    if not ra or not rb or len(ra & rb) / min(len(ra), len(rb)) < NEAR_SHARE:
        return None
    shared = sorted(ra & rb, key=lambda w: (df.get(w, 0), -len(w), w))  # the rarest, then the longest, names it
    return {"kind": "near-date", "says": f"{a['id']} and {b['id']} may be one event (both mention “{shared[0]}”), dated "
                                         f"{date_label(a.get('when'))} and {date_label(b.get('when'))} by different sources."}


def conflicts(events: Sequence[Mapping[str, Any]], apart: Iterable[Mapping[str, Any]] | None = None,
              rulings: Iterable[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Pairs of standing events that cannot both be right as recorded. A pair a person has kept
    apart or ruled on is not a conflict any more (``ruled`` carries the ruling)."""
    kept_apart = apart_pairs(apart)
    ruled = {_pair(*r["ids"]): r for r in rulings or [] if isinstance(r, Mapping) and isinstance(r.get("ids"), list) and len(r["ids"]) == 2}
    out = []
    ev = live(events)
    words, df, cut = rare_words(ev)
    for i, a in enumerate(ev):
        for b in ev[i + 1:]:
            p = _pair(a["id"], b["id"])
            if p in kept_apart:
                continue
            c = conflict_between(a, b, ev) or near_date(a, b, words, df, cut)
            if c is None:
                continue
            out.append({"ids": list(p), **c, **({"ruled": ruled[p]} if p in ruled else {})})
    return out


def groups(events: Sequence[Mapping[str, Any]], apart: Iterable[Mapping[str, Any]] | None = None) -> list[list[str]]:
    """Events that are one happening told by several sources, as lists of ids (the first is the
    lead: the most precise date, then the lowest id). Every member's date is compatible with every
    other's and none gives different figures or was kept apart; and each pair either rests on one
    passage of one source (one event recorded twice), or reads as one happening told by two
    different sources that do not conflict. Singletons are included."""
    kept_apart = apart_pairs(apart)
    standing = live(events)
    ev = sorted(standing, key=lambda e: (-_PREC_RANK.get((e.get("when") or {}).get("precision"), -1), _id_number(e.get("id"))))
    out: list[list[Mapping[str, Any]]] = []
    for e in ev:
        if interval(e.get("when")) is None:
            out.append([e])
            continue
        home = None
        for g in out:
            if interval(g[0].get("when")) is None:
                continue
            if all(_overlap(e, m) and _pair(e["id"], m["id"]) not in kept_apart and not _different_figures(e, m)
                   and (same_passage(e, m) or (looks_same(e, m) and not (_sources(e) & _sources(m))
                                               and conflict_between(e, m, standing) is None)) for m in g):
                home = g
                break
        if home is None:
            out.append([e])
        else:
            home.append(e)
    return [[m["id"] for m in g] for g in out]


# --- gaps ---------------------------------------------------------------------------------

_NUMBER_WORDS = {"a": 1, "one": 1, "two": 2, "couple": 2, "a couple": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                 "seven": 7, "eight": 8, "nine": 9, "ten": 10, "few": 3, "several": 3}
_NUM_WORD = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|couple|few|several)"
_NEXT = re.compile(rf"\b(?:next|coming)\s+(?:(?:a\s+)?{_NUM_WORD}(?:\s+of)?(?:\s*(?:to|-|or)\s*{_NUM_WORD})?\s+)?(years?|months?)\b", re.IGNORECASE)
_BETWEEN = re.compile(r"\b(?:between|from)\s+(1[89]\d{2}|20\d{2})\s+(?:and|to|through|until)\s+(1[89]\d{2}|20\d{2})\b", re.IGNORECASE)
_PAST = re.compile(rf"\b(?:past|last|previous)\s+(?:{_NUM_WORD}(?:\s+of)?(?:\s*(?:to|-|or)\s*{_NUM_WORD})?\s+)?(years?|months?)\b", re.IGNORECASE)


def _n(word: str | None) -> int:
    if not word:
        return 1
    return int(word) if word.isdigit() else _NUMBER_WORDS.get(word.lower(), 1)


def _months_from(y: int, m: int, n: int) -> int:
    """The first day of the month ``n`` months after (or before) y-m, as an ordinal."""
    k = y * 12 + (m - 1) + n
    return _date(k // 12, k % 12 + 1, 1).toordinal()


#: Question statuses whose time no longer bears on the story. An answered or dormant question
#: still says which stretch of time the story is about.
QUESTION_CLOSED = ("closed", "withdrawn", "dropped", "superseded")


def question_spans(questions: Iterable[Mapping[str, Any]], today: str | None) -> list[dict[str, Any]]:
    """The stretches of time each open question names: the years it mentions, and "the next
    three to five years" counted from ``today`` (the snapshot's date)."""
    now = parse_date((today or "")[:10]) if today else None
    out = []
    for q in questions:
        if q.get("status") in QUESTION_CLOSED:
            continue
        text = str(q.get("text") or "")
        if now is not None:
            y, mo = now[0], now[1] or 1
            for m in _NEXT.finditer(text):
                n = max(_n(m.group(1)), _n(m.group(2))) * (12 if m.group(3).lower().startswith("year") else 1)
                out.append({"question": q.get("id"), "words": m.group(0), "lo": _months_from(y, mo, 0), "hi": _months_from(y, mo, n) - 1})
            for m in _PAST.finditer(text):
                n = max(_n(m.group(1)), _n(m.group(2))) * (12 if m.group(3).lower().startswith("year") else 1)
                out.append({"question": q.get("id"), "words": m.group(0), "lo": _months_from(y, mo, -n), "hi": _months_from(y, mo, 1) - 1})
        spanned: set[int] = set()
        for m in _BETWEEN.finditer(text):
            a, b = sorted((int(m.group(1)), int(m.group(2))))
            spanned |= set(range(a, b + 1))
            out.append({"question": q.get("id"), "words": m.group(0), "lo": bounds((a, None, None))[0], "hi": bounds((b, None, None))[1]})
        for y in sorted({s[0] for s in stated_dates(text) if s[0] and 1900 <= s[0] <= 2100} - spanned):
            lo, hi = bounds((y, None, None))
            out.append({"question": q.get("id"), "words": str(y), "lo": lo, "hi": hi})
    return out


def _ordinal_label(o: int) -> str:
    d = _date.fromordinal(o)
    return f"{_MONTH_NAMES[d.month - 1]} {d.year}"


def gaps(events: Sequence[Mapping[str, Any]], questions: Iterable[Mapping[str, Any]], today: str | None) -> list[dict[str, Any]]:
    """Stretches the questions say matter (any question not closed) with no standing event in
    them, each with the words of the question that make it matter. With no question naming a time, nothing is a gap: the
    chronology does not decide on its own which silence matters."""
    spans = question_spans(questions, today)
    dated = sorted(i for i in (interval(e.get("when")) for e in live(events)) if i)
    out = []
    for sp in spans:
        cursor = sp["lo"]
        holes = []
        for lo, hi in dated:
            if hi < sp["lo"] or lo > sp["hi"]:
                continue
            if lo - cursor >= GAP_MIN_DAYS:
                holes.append((cursor, lo - 1))
            cursor = max(cursor, hi + 1)
        if sp["hi"] - cursor + 1 >= GAP_MIN_DAYS:
            holes.append((cursor, sp["hi"]))
        for lo, hi in holes:
            item = {"from": _date.fromordinal(lo).isoformat()[:7], "to": _date.fromordinal(hi).isoformat()[:7],
                    "question": sp["question"], "words": sp["words"],
                    "says": f"{sp['question']} asks about “{sp['words']}”; nothing in the chronology falls between "
                            f"{_ordinal_label(lo)} and {_ordinal_label(hi)}."}
            item["_span"] = (lo, hi)
            out.append(item)
    # One stretch is said once: a gap inside a wider one (the next two years, inside the next five) goes.
    kept = [g for g in out if not any(o is not g and o["_span"][0] <= g["_span"][0] and g["_span"][1] <= o["_span"][1]
                                       and (o["_span"] != g["_span"] or out.index(o) < out.index(g)) for o in out)]
    for g in kept:
        g.pop("_span")
    return kept


# --- residue ------------------------------------------------------------------------------

def date_mentions(text: str) -> list[dict[str, Any]]:
    """Dates a text names at day or month precision (a bare year names a period, not a happening)."""
    out = []
    for y, m, d in stated_dates(text):
        if y and m:
            iso = f"{y:04d}-{m:02d}" + (f"-{d:02d}" if d else "")
            if parse_date(iso) and not any(x["date"] == iso for x in out):
                out.append({"date": iso, "precision": "day" if d else "month"})
    return out


def placed(mention: Mapping[str, Any], events: Sequence[Mapping[str, Any]]) -> bool:
    parts = parse_date(mention["date"])
    if parts is None:
        return True
    lo, hi = bounds(parts)
    return any(i and i[0] <= hi and lo <= i[1] for i in (interval(e.get("when")) for e in live(events)))


def claim_residue(claims: Iterable[Mapping[str, Any]], events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Claims that name a date no standing event covers, and that no event cites."""
    cited = {c for e in live(events) for c in e.get("claims") or []}
    out = []
    for c in claims:
        if c.get("status") in S.SET_ASIDE or c.get("id") in cited:
            continue
        loose = [m for m in date_mentions(c.get("text") or "") if not placed(m, events)]
        if loose:
            out.append({"claim": c.get("id"), "dates": [m["date"] for m in loose]})
    return out


# --- what a person must see ---------------------------------------------------------------

HOLD_SAYS = {
    "undated": "No source dates it. Find the date, or keep it undated.",
    "date-inferred": "The date is not in the source's words",
    "sensitive": "It involves someone the sources show to be a private individual, a minor or a victim",
    "adverse-private": "It is unfavourable to someone the sources show to be a private individual, a minor or a victim",
}


def holds(event: Mapping[str, Any], *, sensitive: Iterable[str] = ()) -> list[dict[str, str]]:
    """Why an event cannot be kept by default: what about it is a person's to look at."""
    out: list[dict[str, str]] = []
    support = date_support(event.get("when"))
    if support["level"] == "undated":
        out.append({"code": "undated", "says": HOLD_SAYS["undated"]})
    elif support["level"] != "stated":
        out.append({"code": "date-inferred", "says": f"{HOLD_SAYS['date-inferred']}: {support['why']}."})
    touched = set(event.get("cast") or []) & set(sensitive)
    if touched:
        reading, _ = S.adverse_reading({"text": event.get("what") or ""})
        code = "adverse-private" if reading != "not-adverse" else "sensitive"
        out.append({"code": code, "says": f"{HOLD_SAYS[code]} ({', '.join(sorted(touched))})."})
    return out


def thin(event: Mapping[str, Any]) -> bool:
    """Whether the passage shares fewer than two content words with the event as written. Shown,
    never a reason to hold an event back: overlap of words is no test of meaning (a correct table
    row can share none), so it only marks the row for a reader."""
    passage_words: set[str] = set()
    for s in event.get("sources") or []:
        passage_words |= S.content_words(s.get("passage") or "")
    what = S.content_words(event.get("what") or "")
    return bool(what) and len(what & passage_words) < min(2, len(what))


RANK = {"adverse-private": 0, "conflict": 1, "sensitive": 2, "date-inferred": 3, "thin-passage": 4, "undated": 5}


def exceptions(events: Sequence[Mapping[str, Any]], conflict_list: Sequence[Mapping[str, Any]], cap: int = 10) -> dict[str, Any]:
    """What waits on a person, ranked by consequence and capped: unruled conflicts, and events held
    back from keeping by default with why. Past the cap the rest are counted, not dropped."""
    items = []
    open_pairs = [c for c in conflict_list if "ruled" not in c]
    in_conflict = {i for c in open_pairs for i in c["ids"]}
    for c in open_pairs:
        items.append({"code": "conflict", "ids": c["ids"], "says": c["says"]})
    for e in live(events):
        if e.get("status") != "proposed":
            continue
        held = [h for h in e.get("held") or [] if not (h.get("code") == "conflict" and e["id"] in in_conflict)]
        if not held and e["id"] in in_conflict:
            continue  # the conflict above says it
        held = held or [{"code": "proposed", "says": "Proposed and not yet kept."}]
        top = min(held, key=lambda h: RANK.get(h.get("code"), 9))
        items.append({"code": top.get("code"), "ids": [e["id"]], "says": "; ".join(h.get("says", "") for h in held)})
    items.sort(key=lambda i: (RANK.get(i["code"], 9), _id_number(i["ids"][0])))
    return {"open": min(len(items), cap), "cap": cap, "overflow": max(0, len(items) - cap), "items": items[:cap]}


# --- the held text: where a passage is ----------------------------------------------------

_TOKEN = re.compile(r"[A-Za-z0-9'%$‘’]+")


def _tokens(text: str) -> list[tuple[str, int, int]]:
    """``S.words`` with each word's place in the text."""
    out = []
    for m in _TOKEN.finditer(text):
        raw = m.group(0)
        w = raw.lower().replace("’", "'").replace("‘", "'")
        lead = len(w) - len(w.lstrip("'"))
        w2 = w.strip("'")
        if w2:
            start = m.start() + lead
            out.append((w2, start, start + len(w2)))
    return out


def locate(passage: str, held: str) -> tuple[int, int] | None:
    """Where a passage's words are, one after another, in the held text: (start, end) as
    character offsets of the first word's start and the last word's end; None if they are not."""
    want = S.words(passage)
    if not want:
        return None
    toks = _tokens(held)
    n = len(want)
    first = want[0]
    for i, (w, _, _) in enumerate(toks):
        if w == first and i + n <= len(toks) and all(toks[i + k][0] == want[k] for k in range(1, n)):
            return toks[i][1], toks[i + n - 1][2]
    return None


def trim_cut_words(passage: str, held: str) -> str | None:
    """A passage whose only fault is a word cut short at either end (copied by character count,
    "…planning sessions involvin"), trimmed to its whole words; None if that is not its fault.
    The trimmed passage is word for word in the held copy, and the cut pieces must be the start
    or the end of the words that stand there in the held copy."""
    raw = " ".join(str(passage or "").split())
    want = S.words(raw)
    if len(want) < 4:
        return None
    toks = _tokens(held)
    for drop_first in (False, True):
        for drop_last in (False, True):
            if not (drop_first or drop_last):
                continue
            inner = want[1 if drop_first else 0: len(want) - 1 if drop_last else len(want)]
            n = len(inner)
            for i, (w, _, _) in enumerate(toks):
                if w != inner[0] or i + n > len(toks) or any(toks[i + k][0] != inner[k] for k in range(1, n)):
                    continue
                if drop_first and not (i > 0 and toks[i - 1][0].endswith(want[0])):
                    continue
                if drop_last and not (i + n < len(toks) and toks[i + n][0].startswith(want[-1])):
                    continue
                out = raw
                if drop_first:
                    out = out.split(" ", 1)[1] if " " in out else ""
                if drop_last:
                    out = out.rsplit(" ", 1)[0] if " " in out else ""
                out = out.strip()
                return out if S.words(out) == inner else None
    return None


def contiguous(passage: str, held: str) -> bool:
    """Whether the passage's words appear one after another in the held text (case, punctuation
    and line breaks aside). Stricter than ``S.quote_matches``: an ellipsis does not join pieces."""
    want = " ".join(S.words(passage))
    return bool(want) and (" " + want + " ") in (" " + " ".join(S.words(held)) + " ")


def utf16(text: str, offset: int) -> int:
    """A character offset as the browser counts it (UTF-16 code units)."""
    return len(text[:offset].encode("utf-16-le")) // 2


def names_in(text: str, names: Iterable[str]) -> bool:
    """Whether any of the names appears, word for word, in the text."""
    hay = " " + " ".join(S.words(text)) + " "
    return any(" " + " ".join(S.words(n)) + " " in hay for n in names if S.words(n))
