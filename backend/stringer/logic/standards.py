"""The desk's written standards, and settling claims and sources by them.

Every item in a notebook is settled in exactly one of five ways (``docs/standards.md``):
by a written standard checked mechanically, by default (the agent goes ahead and the work shows
in a digest), by sample (a person audited what a standard settled), by exception (a short
queue ranked by consequence) or by a person, always. This module decides which, for every
claim and every source, from the flip snapshot and stringer's story records alone.

Rules of construction:

- Pure. No file, network or clock access. Held copies are read through an injected reader
  (``MappingReader`` in tests); the caller does the I/O.
- Deterministic checks establish; nothing else does. Model opinions arrive through ``routing``
  and may only move an item toward a person (``exception``); they can never raise a standing.
- Conservative. When the record cannot decide, the item goes to a person or stays unsettled;
  it is never guessed toward "established".
- The standard set is data, versioned, and every assessment names the rule and the exact set
  (id, version and digest) that decided it, so a settlement can be traced and reversed.

Public surface: ``DEFAULT_STANDARDS``, ``effective``, ``digest_of``, ``assess``,
``settlements``, ``classify``, ``origins``, ``load_bearing``, ``adverse_reading``,
``derive_grade``, ``quote_matches``, ``figures_in``, ``candidate_passages``, ``carriage``, ``said``,
``stem``, ``MappingReader``, ``Assessment``, ``Check``, ``Action``; and for the server ``NUM``, ``canon``,
``split_figures`` and ``active_settlements``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit

WAYS = ("standard", "default", "sample", "exception", "person")
STANDINGS = ("established", "probable", "contested", "not established")
_STANDING_ORDER = {s: i for i, s in enumerate(("not established", "contested", "probable", "established"))}
SET_ASIDE = ("false-positive", "retracted", "superseded")
GRADES = ("A", "B", "C", "D", "?")
_GRADE_RANK = {"A": 4, "B": 3, "C": 2, "D": 1, "?": 0}
STRONG_BASES = ("official-record", "platform-data", "measured")
ACTOR = "tool:stringer-standard"

#: flip's built-in profile bars (flip 0.26, src/flip/profiles/*.toml). Outcome kinds with no
#: profile file fall back to flip's defaults (2, grade A suffices). A notebook-local profile can
#: override these; pass ``profile=`` to ``assess`` when it does.
FLIP_PROFILES: dict[str, dict[str, Any]] = {
    "pursuit": {"claim_min_independent": 2, "claim_grade_a_suffices": True},
    "research-review": {"claim_min_independent": 2, "claim_grade_a_suffices": True},
    "engagement": {"claim_min_independent": 2, "claim_grade_a_suffices": True},
    "ledger": {"claim_min_independent": 2, "claim_grade_a_suffices": True},
    "data-investigation": {"claim_min_independent": 1, "claim_grade_a_suffices": True},
    "scout": {"claim_min_independent": 1, "claim_grade_a_suffices": True},
}
FLIP_DEFAULT_PROFILE = {"claim_min_independent": 2, "claim_grade_a_suffices": True}

# ---------------------------------------------------------------------------------------------
# The standard set
# ---------------------------------------------------------------------------------------------

DEFAULT_STANDARDS: dict[str, Any] = {
    "schema": "stringer-standards/1",
    "id": "desk-default",
    "version": 2,
    "title": "The desk's default standards",
    "adopted_by": None,
    "adopted_at": None,
    "rules": {
        "grade": {
            "id": "grade", "version": 1, "enabled": True,
            "says": "A source's grade stands when flip can read the judgment, the letter follows from "
                    "the recorded tuple, the bytes are held, a capture that brought back almost "
                    "nothing is not graded above C, and any record-authority assessment names the "
                    "copy that is held.",
            "block_thin_capture": True,
            "require_custody": True,
        },
        "background": {
            "id": "background", "version": 2, "enabled": True,
            "says": "A background claim is established by one passage, quoted exactly from a held "
                    "grade-A primary document that carries the claim (every name, figure and "
                    "contrast it states, and at least 60 percent of its words), or by two sources "
                    "of independent origin graded A or B; every figure it states must appear in a "
                    "held copy it cites; and nothing contrary may be on record.",
            "allow_passage_path": True,
            "passage_min_grade": "A",
            "passage_bases": list(STRONG_BASES),
            "min_independent_origins": 2,
            "origin_min_grade": "B",
            "figures_must_appear": True,
            "passage_min_coverage": 0.6,
        },
        "document": {
            "id": "document", "version": 2, "enabled": True,
            "says": "A claim about what a document says, cited as its subject, is established when a "
                    "recorded passage of it matches the held copy word for word and carries the "
                    "claim: every figure, name and contrast the claim states (\u201crather than\u2026\u201d, "
                    "\u201cnot\u2026\u201d) is in the passage, and so are at least 60 percent of the words "
                    "of what the claim says the document says.",
            "require_subject_citation": True,
            "min_passage_words": 6,
            "min_coverage": 0.6,
            "figures_in_passage": True,
        },
        "number": {
            "id": "number", "version": 1, "enabled": True,
            "says": "A computed number is established when its recorded derivation reproduces it, "
                    "at the precision it is stated, from pinned data.",
            "require_pin": True,
            "accept_figure_sources": True,
        },
        "quotation": {
            "id": "quotation", "version": 1, "enabled": True,
            "says": "A quotation from a held document is established by an exact match against it; "
                    "a quotation from an interview is certified by the reporter who heard it.",
            "min_words": 4,
        },
    },
    "load_bearing": {
        "says": "Load-bearing: any claim the recorded answer cites, the claims of the first beat "
                "of any piece, and any claim flip records as load-bearing.",
        "answer_cites": True,
        "first_beat": True,
        "flip_flag": True,
    },
    "always_person": {
        "says": "Always a person's: adverse claims about an identifiable person or organisation, "
                "claims that the record cannot show are not adverse, claims of absence, "
                "load-bearing claims, and quotations from interviews.",
        "adverse": True,
        "adverse_cannot_tell": True,
        "absence": True,
        "load_bearing": True,
        "interview_quotation": True,
    },
    "thin_evidence": "default",
    "queue": {"cap": 10},
    "sample": {"rate": 0.10, "tightened": 0.25, "reduced": 0.05, "floor": 0.05, "minimum": 3},
}

# A rule a desk adds to its set for family history (``standards.md`` §Family lines); no desk has it
# unless a person adopts it. A parent link is graded from its citations by the genealogy pack's
# proof rule: what kind of record, what kind of evidence, whether two records are about the same
# person, whether anything conflicts. That is a written standard checked mechanically, so it takes
# the place of the passage and two-origin rules, which one good register entry read from a picture
# cannot meet.
LINEAGE_RULE: dict[str, Any] = {
    "id": "lineage", "version": 1, "enabled": True,
    "says": "A parent link takes its standing from the grade the genealogy record derives from its "
            "citations: documented is established; probable and inferred are probable; a candidate "
            "or compiled-only link is not established; an unresolved conflict is contested. A claim "
            "that two records are about one person stands the same way: resolved is established.",
    "standings": {"documented": "established", "probable": "probable", "inferred": "probable",
                  "candidate": "not established", "compiled-only": "not established",
                  "resolved": "established", "rejected": "not established"},
}

# How a commission may move each parameter. Anything not listed is the desk's alone.
#   min: a higher number is tighter      require: True is tighter      disable: False is tighter
#   grade: a higher letter is tighter    subset: fewer members is tighter
#   order: later in the list is tighter
_TIGHTEN: dict[str, tuple] = {
    "rules.*.enabled": ("disable",),
    "rules.grade.block_thin_capture": ("require",),
    "rules.grade.require_custody": ("require",),
    "rules.background.allow_passage_path": ("disable",),
    "rules.background.passage_min_grade": ("grade",),
    "rules.background.passage_bases": ("subset",),
    "rules.background.min_independent_origins": ("min",),
    "rules.background.origin_min_grade": ("grade",),
    "rules.background.figures_must_appear": ("require",),
    "rules.document.require_subject_citation": ("require",),
    "rules.document.min_passage_words": ("min",),
    "rules.document.figures_in_passage": ("require",),
    "rules.document.min_coverage": ("min",),
    "rules.background.passage_min_coverage": ("min",),
    "rules.number.require_pin": ("require",),
    "rules.number.accept_figure_sources": ("disable",),
    "rules.quotation.min_words": ("min",),
    "load_bearing.answer_cites": ("require",),
    "load_bearing.first_beat": ("require",),
    "load_bearing.flip_flag": ("require",),
    "always_person.*": ("require",),
    "thin_evidence": ("order", ["default", "exception"]),
    "sample.rate": ("min",),
    "sample.floor": ("min",),
    "sample.minimum": ("min",),
}


def _flatten(d: Mapping, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, Mapping):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def _tighten_kind(path: str) -> tuple | None:
    if path in _TIGHTEN:
        return _TIGHTEN[path]
    parts = path.split(".")
    for pattern, kind in _TIGHTEN.items():
        p = pattern.split(".")
        if len(p) == len(parts) and all(a == "*" or a == b for a, b in zip(p, parts)):
            return kind
    return None


def _is_tighter_or_equal(kind: tuple, old: Any, new: Any) -> bool:
    k = kind[0]
    try:
        if k == "min":
            return float(new) >= float(old)
        if k == "require":
            return bool(new) or not bool(old)
        if k == "disable":
            return (not bool(new)) or bool(old)
        if k == "grade":
            return _GRADE_RANK.get(str(new), -1) >= _GRADE_RANK.get(str(old), 99)
        if k == "subset":
            return set(new) <= set(old)
        if k == "order":
            order = kind[1]
            return order.index(new) >= order.index(old)
    except (TypeError, ValueError):
        return False
    return False


def _set_path(d: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    for p in parts[:-1]:
        d = d.setdefault(p, {})
    d[parts[-1]] = value


def digest_of(standards: Mapping) -> str:
    """The sha256 of a standard set's rules, so a settlement names exactly what decided it.

    Metadata (who adopted it, when, the commission note) is left out: two sets with the same
    rules have the same digest."""
    body = {k: v for k, v in standards.items()
            if k not in ("adopted_by", "adopted_at", "tightened_by", "refused", "digest", "title")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def effective(desk: Mapping, commission: Mapping | None) -> dict[str, Any]:
    """The standards that apply to one pursuit: the desk's, tightened by its commission.

    A commission carries its changes in ``standards`` (the same shape as a standard set, partial).
    A change that would loosen a parameter below the desk's value, or touch one a commission may
    not move (the queue cap, rule texts, ids), is refused and listed in ``refused``; it is never
    applied. The commission's free-text ``answer_standard`` is carried for people to read and is
    not executed. The result names the desk set and the commission, and carries its own digest.
    """
    out = copy.deepcopy(dict(desk))
    out.pop("tightened_by", None)
    out["refused"] = []
    changes = []
    overrides = (commission or {}).get("standards") or {}
    desk_flat = _flatten(desk)
    for path, new in _flatten(overrides).items():
        kind = _tighten_kind(path)
        if kind is None:
            out["refused"].append({"param": path, "value": new, "why": "a commission cannot change this; it is the desk's"})
            continue
        if path not in desk_flat:
            out["refused"].append({"param": path, "value": new, "why": "not a parameter of the desk's standards"})
            continue
        old = desk_flat[path]
        if not _is_tighter_or_equal(kind, old, new):
            out["refused"].append({"param": path, "value": new, "desk": old,
                                   "why": "this would loosen the desk standard; a commission may only tighten it"})
            continue
        if new != old:
            _set_path(out, path, copy.deepcopy(new))
            changes.append({"param": path, "desk": old, "value": new})
    if commission:
        out["tightened_by"] = {
            "commission": commission.get("id") or "story/commission.json",
            "by": commission.get("commissioned_by"),
            "at": commission.get("commissioned_at"),
            "changes": changes,
            "answer_standard": commission.get("answer_standard"),
        }
    out["digest"] = digest_of(out)
    return out


def _std_ref(standards: Mapping) -> dict[str, Any]:
    return {"id": standards.get("id"), "version": standards.get("version"),
            "digest": standards.get("digest") or digest_of(standards)}


def _rule_ref(standards: Mapping, name: str) -> str:
    r = standards["rules"][name]
    return f"{r['id']}.v{r['version']}"


# ---------------------------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Check:
    """One deterministic check. ``passed`` is None when the check could not be run."""
    name: str
    passed: bool | None
    detail: str
    ids: tuple[str, ...] = ()
    param: str | None = None


@dataclass
class Assessment:
    item: str
    item_type: str                      # "claim" | "source"
    way: str                            # one of WAYS
    standing: str | None                # claims: one of STANDINGS; sources: None
    rule: str | None                    # "document.v1", or None when no rule decided
    reasons: list[str]
    checks: list[Check]
    standards: dict[str, Any]
    why: str | None = None              # for exception / person: why a person must look
    why_code: str | None = None
    rank: tuple[int, int] = (9, 0)      # (consequence tier, -reach): lower sorts first
    kinds: tuple[str, ...] = ()         # claim kinds, from the record
    load_bearing: tuple[str, ...] = ()  # the bases on which it is load-bearing
    adverse: str = "not-adverse"        # adverse | cannot-tell | not-adverse
    evidence: dict[str, Any] = field(default_factory=dict)  # quality, kept apart from standing
    assumes: list[str] = field(default_factory=list)        # what is taken as given
    reach: dict[str, int] = field(default_factory=dict)
    next: str | None = None             # the next move, and whose
    grade: str | None = None            # sources only
    flip_status: str | None = None
    routed_by: list[dict] = field(default_factory=list)
    set_aside: bool = False
    awaiting: bool = False              # a person must act on it now

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["rank"] = list(self.rank)
        d["kinds"] = list(self.kinds)
        d["load_bearing"] = list(self.load_bearing)
        return d


@dataclass
class Action:
    """A flip command that would record a settlement, as data. Nothing here is executed."""
    item: str
    act: str                       # settle | reopen
    rule: str | None
    argv: list[str]
    undo: list[list[str]]
    journal: dict[str, Any]
    note: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Reader(Protocol):
    def text(self, source_id: str) -> str | None: ...
    def claim_page(self, claim_id: str) -> Mapping | None: ...


class MappingReader:
    """A reader over plain dicts: held texts by source id, extra claim frontmatter by claim id."""

    def __init__(self, texts: Mapping[str, str] | None = None, claim_pages: Mapping[str, Mapping] | None = None):
        self._texts = dict(texts or {})
        self._pages = dict(claim_pages or {})

    def text(self, source_id: str) -> str | None:
        return self._texts.get(source_id)

    def claim_page(self, claim_id: str) -> Mapping | None:
        return self._pages.get(claim_id)


_NO_READER = MappingReader()

# ---------------------------------------------------------------------------------------------
# Text: words, quotations, figures
# ---------------------------------------------------------------------------------------------

def words(s: str) -> list[str]:
    s = str(s or "").lower().replace("’", "'").replace("‘", "'")
    return [w.strip("'") for w in re.split(r"[^a-z0-9'%$]+", s) if w.strip("'")]


def quote_matches(quote: str, held: str) -> bool:
    """Whether a quotation appears word for word in held text. An ellipsis may join pieces,
    which must then appear in order. Case, punctuation and line breaks are ignored; words are
    not."""
    hay = " " + " ".join(words(held)) + " "
    start = 0
    pieces = [p for p in re.split(r"\.\.\.|…|\[\.\.\.\]", str(quote)) if words(p)]
    if not pieces:
        return False
    for piece in pieces:
        needle = " " + " ".join(words(piece)) + " "
        at = hay.find(needle, start)
        if at < 0:
            return False
        start = at + len(needle) - 1
    return True


def quotations_in(text: str, min_words: int = 4) -> list[str]:
    out = []
    for m in re.finditer(r"“([^”]+)”|\"([^\"]+)\"", str(text or "")):
        q = (m.group(1) or m.group(2)).strip()
        if len(words(q)) >= min_words:
            out.append(q)
    return out


_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?")


def _canon(intpart: str, frac: str | None) -> str:
    try:
        d = Decimal(intpart.replace(",", "") + (frac or ""))
    except InvalidOperation:
        return intpart
    s = format(d.normalize(), "f")
    return s


def figures_in(text: str) -> list[str]:
    """The figures a text states, canonical (commas and trailing zeros dropped, sign ignored):
    "$3,418,905" -> "3418905", "6.00%" -> "6". Identifiers made of digits count as figures."""
    return [_canon(m.group(1), m.group(2)) for m in _NUM.finditer(str(text or ""))]


def _distinctive(figures: Iterable[str]) -> list[str]:
    """Figures specific enough that finding them in a document says something: three or more
    digits, or a decimal part. "4-bit" and "8-bit" are found in almost anything."""
    return [f for f in figures if "." in f or len(f.replace(".", "")) >= 3]


def _is_year(f: str) -> bool:
    return f.isdigit() and len(f) == 4 and 1900 <= int(f) <= 2100


_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATES = [re.compile(p) for p in (
    rf"\b{_MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?",
    r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b",
    r"\b(\d{4})-(\d{2})(?:-(\d{2}))?\b",
    r"\b(?:FY\s?)?(\d{4})[-\u2013/](\d{2})\b",
    r"\bFY\s?(\d{2,4})\b",
)]


def date_figures(text: str) -> set[str]:
    """The figures that are parts of dates (May 11 2026, 06/30/2027, FY2026-27, FY27)."""
    out: set[str] = set()
    for pat in _DATES:
        for m in pat.finditer(str(text or "")):
            out |= {_canon(g, None) for g in m.groups() if g}
    return out


def _split_figures(text: str) -> tuple[list[str], list[str]]:
    """(figures that must be in the passage, date and year figures that need only be in the
    held copy)."""
    dates = date_figures(text)
    figs = list(dict.fromkeys(figures_in(text)))
    return [f for f in figs if f not in dates and not _is_year(f)], [f for f in figs if f in dates or _is_year(f)]


_STOPWORDS = {"a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for", "from", "has", "have", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this", "to", "was", "were", "with", "which", "while", "than", "versus", "vs", "per", "each", "all", "any", "also"}


def content_words(text: str) -> set[str]:
    return {w for w in words(text) if w not in _STOPWORDS and len(w) > 2 and not re.fullmatch(r"[\d$%.']+", w)}


def _main_text(text: str) -> str:
    return " ".join(x for i, x in enumerate(_clauses(text)) if not (i and _CAVEAT_LEAD.match(x)))


#: Words that turn or limit what a claim says. A passage that drops the clause one of these opens
#: does not carry the claim, however many of its other words it shares.
CONTRAST = ("rather than", "instead of", "no longer", "unlike", "despite", "except", "without", "never",
            "only", "not", "neither", "nor")
_CONTRAST = re.compile(r"\b(" + "|".join(re.escape(m).replace(r"\ ", r"\s+") for m in CONTRAST) + r")\b(?:n't)?", re.IGNORECASE)
_NUMBER_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                 "eight": "8", "nine": "9", "ten": "10", "twelve": "12", "hundred": "100"}
_DATE_WORDS = re.compile(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|"
                         r"FY\s?\d{2,4}(?:[-\u2013/]\d{2})?)\b")


def stem(w: str) -> str:
    """A light stem, so "levies" meets "levy" and "reserves" meets "reserve"."""
    for suf in ("ies", "es", "s", "ed", "ing", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def frame_end(text: str) -> int:
    """Where the attribution frame of a document claim ends: after the last reporting verb in its
    first clause ("NAFSD published May 11 2026 user friendly budget lists"). The frame names the
    document; what follows is what the document is said to say. 0 when there is no frame."""
    first = _first_clause(text)
    end = 0
    for m in _REPORTING.finditer(first):
        before = first[: m.start()]
        if len(words(before)) > 16:
            break
        if _has_name(before) or _DOC_NOUNS.search(before):
            end = m.end()
    return end


def said(text: str) -> str:
    """What a claim says its document says: the main text after the attribution frame, without
    the claim's own stated limits and without dates (dates need only be in the held copy)."""
    main = _main_text(text)
    end = frame_end(main)
    body = main[end:] if end else main
    for pat in _DATES:
        body = pat.sub(" ", body)
    return _DATE_WORDS.sub(" ", body)


def _names(text: str) -> list[str]:
    toks = re.findall(r"[A-Za-z][A-Za-z.&'\u2019-]*", text)
    out = []
    for i, t in enumerate(toks):
        t = t.strip(".'\u2019-")
        if len(t) > 1 and t[0].isupper() and not (i == 0 and t.lower() in _STARTERS) and t.lower() not in _STOPWORDS:
            out.append(t)
    return list(dict.fromkeys(out))


def _contrasts(text: str) -> list[str]:
    """Each contrast or negation in the text with the words it governs, up to the next comma,
    semicolon or full stop: "rather than discretionary litigation reserves"."""
    out = []
    for m in _CONTRAST.finditer(text):
        rest = re.split(r"[,;:.]", text[m.start():], maxsplit=1)[0].strip()
        out.append(re.sub(r"\s+", " ", rest))
    return out


def carriage(claim_text: str, passages: Iterable[str]) -> dict[str, Any]:
    """Whether recorded passages carry what a claim says, read deterministically.

    Over what the claim says its document says (``said``): ``coverage`` is the share of its
    content words, lightly stemmed, found in the passages (number words count when the passage
    has the digit); ``names`` lists the proper names not found; ``contrasts`` lists each contrast
    or negation clause (``CONTRAST``) whose marker or words are not all found; ``words`` lists the
    content words not found. Lexical, so it can refuse a passage that carries the claim in other
    words; it never accepts one that drops a name, a figure or a turn of the claim."""
    texts = [str(p or "") for p in passages]
    body = said(claim_text)
    have = {stem(w) for t in texts for w in words(t)}
    figs = {f for t in texts for f in figures_in(t)}
    have |= {w for w, d in _NUMBER_WORDS.items() if d in figs}
    hay = " " + " ".join(w for t in texts for w in words(t)) + " "
    want = sorted(content_words(body))
    found = [w for w in want if stem(w) in have]
    coverage = round(len(found) / len(want), 2) if want else None
    names = [n for n in _names(body) if not all(stem(w) in have for w in words(n))]
    contrasts = []
    for phrase in _contrasts(body):
        marker = _CONTRAST.match(phrase).group(1)
        inner = content_words(phrase[len(marker):])
        marker_ok = (" " + " ".join(words(marker)) + " ") in hay or (marker.lower() == "not" and " n't " in hay)
        if not marker_ok or not all(stem(w) in have for w in inner):
            contrasts.append(phrase)
    return {"coverage": coverage, "names": names, "contrasts": contrasts,
            "words": [w for w in want if stem(w) not in have], "of": len(want)}


def _carriage_check(c: Mapping, texts: list[str], min_coverage: float, param: str) -> Check:
    car = carriage(c.get("text"), texts)
    short = []
    if car["contrasts"]:
        short.append("; ".join(f"\u201c{x}\u201d" for x in car["contrasts"]))
    if car["names"]:
        short.append("the name" + ("s " if len(car["names"]) > 1 else " ") + ", ".join(car["names"]))
    cov = car["coverage"]
    low = cov is not None and cov < min_coverage
    pct = f"{round((cov or 0) * 100)}%"
    if short or low:
        missing = ", ".join(car["words"][:12])
        detail = ("the passage does not carry: " + "; ".join(short) if short else
                  f"the passage carries {pct} of the words of what the claim says, under the standard's {int(min_coverage * 100)}%")
        if short and cov is not None:
            detail += f" (it carries {pct} of the claim's words)"
        if missing:
            detail += f"; words not in it: {missing}"
        return Check("passage-carries-claim", False, detail, (), param)
    return Check("passage-carries-claim", True,
                 f"the passage carries {pct} of the words of what the claim says, and every name and contrast" if cov is not None
                 else "the claim says nothing beyond its figures and frame", (), param)


def _line_around(held: str, a: int, b: int, max_words: int, min_words: int) -> tuple[int, int, str]:
    start = held.rfind("\n", 0, a) + 1
    end = held.find("\n", b)
    end = len(held) if end < 0 else end
    passage = held[start:end].strip()
    if len(words(passage)) > max_words:
        start, end = a, b
        passage = held[a:b]
    while len(words(passage)) < min_words and (start > 0 or end < len(held)):
        start = held.rfind("\n", 0, max(0, start - 1)) + 1
        nxt = held.find("\n", end + 1)
        end = len(held) if nxt < 0 else nxt
        passage = held[start:end].strip()
    return start, end, passage


def candidate_passages(claim_text: str, held: str, *, max_words: int = 80, min_words: int = 6,
                       max_passages: int = 4) -> list[str]:
    """Stretches of the held text that together carry every figure the claim states (years
    need only appear somewhere in the held copy), or [] when that cannot be done in at most
    ``max_passages`` passages of at most ``max_words`` words, or the claim states no
    distinctive figure. The shortest single window is preferred; failing that, whole lines are
    taken greedily, the line covering most of what is still missing first.

    A proposal for the agent's default move ("record the passage the claim rests on"),
    deterministic so anyone can re-run it. Cut from the held text, it matches word for word by
    construction; whether it SAYS what the claim says is the part no rule checks, which is why
    standard-settled items are sampled."""
    want, dates = _split_figures(claim_text)
    figs = want + dates
    if not held or not _distinctive(want):
        return []
    have = _figure_set(held)
    if any(f not in have for f in figs):
        return []
    occ = [(m.start(), m.end(), _canon(m.group(1), m.group(2))) for m in _NUM.finditer(held)]
    occ = [o for o in occ if o[2] in want]
    best: tuple[int, int] | None = None
    count: dict[str, int] = {}
    lo = 0
    for hi in range(len(occ)):
        count[occ[hi][2]] = count.get(occ[hi][2], 0) + 1
        while len(count) == len(want):
            span = (occ[lo][0], occ[hi][1])
            if best is None or span[1] - span[0] < best[1] - best[0]:
                best = span
            f = occ[lo][2]
            count[f] -= 1
            if not count[f]:
                del count[f]
            lo += 1
    if best is not None:
        _, _, p = _line_around(held, best[0], best[1], max_words, min_words)
        n = len(words(p))
        if min_words <= n <= max_words and set(want) <= _figure_set(p):
            return [p]
    # greedy cover by lines
    out: list[str] = []
    missing = set(want)
    lines: dict[tuple[int, int], str] = {}
    for a, b, _ in occ:
        st, en, p = _line_around(held, a, b, max_words, min_words)
        if min_words <= len(words(p)) <= max_words:
            lines[(st, en)] = p
    while missing and len(out) < max_passages:
        pick = max(lines.values(), key=lambda p: (len(missing & _figure_set(p)), -len(p)), default=None)
        if pick is None or not (missing & _figure_set(pick)):
            break
        out.append(pick)
        missing -= _figure_set(pick)
    return out if not missing else []


def _figure_set(text: str) -> set[str]:
    return set(figures_in(text))


def _clauses(text: str) -> list[str]:
    parts = re.split(r"(?<=[;:])\s+|(?<=[.!?])\s+(?=[A-Z])|\s+[—–]\s+", str(text or ""))
    return [p.strip() for p in parts if p.strip()]


# ---------------------------------------------------------------------------------------------
# Classifying a claim from the record
# ---------------------------------------------------------------------------------------------

_REPORTING = re.compile(
    r"\b(documents|documented|reports|reported|lists|states|says|said|identifies|describes|announces|"
    r"defines|projects|sets|allows|distinguishes|publishes|published|shows|contains|labels|recommends|"
    r"requires|specifies|writes|wrote|told)\b", re.IGNORECASE)
_DOC_NOUNS = re.compile(
    r"\b(table|report|budget|page|directory|abstract|guidance|manual|resolution|card|slice|overview|"
    r"recap|plan|release|filing|statement|study|paper|document|minutes|agenda|memo|letter|website|"
    r"readme|specification|specifications|notice|order|rule|press release|transcript|dataset)\b", re.IGNORECASE)
_STAT = re.compile(
    r"\b(spearman|pearson|correlat\w*|regression|residuals?|percentiles?|midrank|quartile|median|"
    r"standard deviation|minus|net to|sum of|model specifications?|fits?)\b", re.IGNORECASE)
_COMPUTED_NOTE = re.compile(r"\b(computed|calculated|derived|deterministic|reconcile\w*|build\.py|script)\b", re.IGNORECASE)
_ABSENCE_LEAD = re.compile(r"^(no|none|nothing|neither|there (is|are|was|were) no|nobody|no one)\b", re.IGNORECASE)
_ABSENCE_ANY = re.compile(
    r"\b(has not|have not|had not|does not|do not|did not|is not|are not|was not|were not|never)\s+"
    r"(been\s+)?(exist\w*|estimat\w*|publish\w*|report\w*|disclos\w*|found|available|record\w*|"
    r"quantif\w*|mention\w*|includ\w*|collect\w*|releas\w*|provid\w*)\b"
    r"|\bno (public|published|available|national|record|evidence|dataset|data|such)\b", re.IGNORECASE)
_CAVEAT_LEAD = re.compile(
    r"^(this|these|that|those|it|they|the (report|label|table|figure|figures|estimate|estimates|"
    r"results?|numbers?|claim))\b", re.IGNORECASE)


def _first_clause(text: str) -> str:
    return re.split(r"[:;]|\s[—–]\s", str(text or ""), maxsplit=1)[0]


def _reporting_verb(text: str) -> re.Match | None:
    """The reporting verb of a claim phrased as what a document or its issuer says: within the
    first clause and the first sixteen words, after a name or a document noun."""
    first = _first_clause(text)
    for m in _REPORTING.finditer(first):
        before = first[: m.start()]
        if len(words(before)) > 16:
            return None
        if _has_name(before) or _DOC_NOUNS.search(before):
            return m
    return None


_STARTERS = {"the", "a", "an", "this", "these", "that", "those", "its", "it", "in", "under", "among", "across", "for", "on", "at", "by", "from", "with", "no", "some", "all", "most", "many", "each", "every"}


def _has_name(text: str) -> bool:
    """A capitalised word that is not merely the first word of the sentence."""
    toks = re.findall(r"[A-Za-z][A-Za-z.&'\u2019-]*", text)
    return any(t[0].isupper() and len(t) > 1 and (i > 0 or t.lower() not in _STARTERS) for i, t in enumerate(toks))


def _document_phrased(text: str) -> bool:
    return _reporting_verb(text) is not None


def _absence_reading(text: str, page: Mapping | None) -> tuple[str | None, str | None]:
    """('recorded'|'phrased'|None, detail). flip records an absence on the claim page
    (``absence: {scope, surfaces}``); the snapshot does not carry it, so the reader supplies
    the page. Failing that, the claim's own main clauses are read for an assertion of absence.
    Caveat clauses after the first ("this does not establish ...") narrow a claim and are not
    absences."""
    if page and page.get("absence"):
        a = page["absence"]
        return "recorded", f"flip records an absence claim, scope {a.get('scope', 'unstated')}"
    clauses = _clauses(text)
    for i, c in enumerate(clauses):
        if i and _CAVEAT_LEAD.match(c):
            continue
        if _ABSENCE_LEAD.match(c) or _ABSENCE_ANY.search(c):
            return "phrased", f"the claim asserts that something is not there: “{c[:90]}”"
    return None, None


def _caveats(text: str) -> list[str]:
    out = []
    for i, c in enumerate(_clauses(text)):
        if i and _CAVEAT_LEAD.match(c) and re.search(r"\bnot\b|\brather than\b", c, re.IGNORECASE):
            out.append(c.rstrip("."))
    return out


# Adverse reading. Strong words describe wrongdoing; weak words are unfavourable but need not be.
_STRONG = re.compile(
    r"\b(fraud\w*|illegal\w*|unlawful\w*|violat\w*|breach\w*|misled|mislead\w*|deceiv\w*|decepti\w*|"
    r"lied|lying|falsif\w*|conceal\w*|cover-?up|misconduct|corrupt\w*|brib\w*|embezzl\w*|negligen\w*|"
    r"abus\w*|harass\w*|discriminat\w*|accused|alleg\w*|indict\w*|charged with|convicted|sued|lawsuits?|"
    r"penalt\w*|fined|sanction\w*|under investigation|investigation into|mismanag\w*|misrepresent\w*|"
    r"overcharg\w*|kickbacks?|scandal\w*|unsafe|defective)\b", re.IGNORECASE)
_WEAK = re.compile(
    r"\b(fail\w*|poor\w*|worse|worst|deficits?|shortfalls?|cuts?|layoffs?|lost|losing|loss(es)?|"
    r"delay\w*|missed|broken|unreliable|errors?|wrong|inaccura\w*|refus\w*|declined to|overspen\w*|"
    r"over budget|litigation|disput\w*|complain\w*|withh[eo]ld\w*|did not disclose|does not disclose|"
    r"misstat\w*|late)\b", re.IGNORECASE)
_ORG_MARK = re.compile(
    r"\b(Inc|Corp|Corporation|Company|Co|LLC|Ltd|Board|Department|District|Council|Authority|Agency|"
    r"University|Association|Foundation|Network|Group|Commission|Office|Bureau|Institute|Trust|Bank|"
    r"Hospital|Police|Court|City|County|Township|School|Schools|Party|Committee)\b")
_HONORIFIC = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof|Sen|Rep|Gov|Mayor|Superintendent|Chief|President|CEO|Director|Commissioner|Judge|Officer)\.?\s+[A-Z][a-z]+")
_MONTHS = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}
#: All-caps tokens that are units, standards or common abbreviations, not parties.
_NOT_PARTIES = {"US", "USA", "UK", "EU", "USD", "EV", "EVs", "FY", "K", "PM", "AM", "API", "APIs", "ID", "IDs", "ZCTA", "ZCTAs", "ZIP", "ZIPs", "NJ", "NY", "CA", "GB", "MB", "KB", "TB", "MS", "CFR", "AI", "LLM", "LLMs", "CPU", "GPU", "HTTP", "JSON", "CSV", "PDF", "URL", "Q1", "Q2", "Q3", "Q4", "TDT", "WER", "SNR", "dB", "HVAC", "NACS", "CCS", "DC", "AC", "MOE", "ACS", "EJI", "PLACES", "MLX", "ML", "OK", "II", "III", "IV"}


def _party_candidates(text: str, parties: Iterable[str] = ()) -> list[str]:
    """Names in a text that may be an identifiable person or organisation."""
    t = str(text or "")
    out: list[str] = []
    for p in parties:
        if p and re.search(rf"\b{re.escape(p)}\b", t, re.IGNORECASE):
            out.append(p)
    out += [m.group(0) for m in _HONORIFIC.finditer(t)]
    for m in re.finditer(r"\b([A-Z][A-Za-z.&'’-]*(?:\s+(?:of\s+|the\s+|&\s+)?[A-Z][A-Za-z.&'’-]*)*)", t):
        name = m.group(1).strip()
        toks = name.replace("’s", "").replace("'s", "").split()
        if not toks:
            continue
        if len(toks) == 1:
            tok = toks[0].strip(".'")
            if tok in _MONTHS or tok in _NOT_PARTIES:
                continue
            possessive = re.match(r"[A-Z][A-Za-z.&-]*(’s|'s)\b", t[m.start():])
            acronym = bool(re.fullmatch(r"[A-Z][A-Z&.]{1,}[A-Z]?s?", tok))
            if possessive or acronym:
                out.append(tok)
        elif _ORG_MARK.search(name) or re.search(r"(’s|'s)$", name):
            out.append(name)
    seen, uniq = set(), []
    for x in out:
        if x.lower() not in seen:
            seen.add(x.lower())
            uniq.append(x)
    return uniq


def adverse_reading(claim: Mapping, *, parties: Iterable[str] = (), sources: Mapping[str, Mapping] | None = None) -> tuple[str, str]:
    """Whether a claim may be adverse to an identifiable person or organisation.

    Returns (``adverse`` | ``cannot-tell`` | ``not-adverse``, a plain reason). From the record
    only: the claim's text, the parties a commission names, and flip's stances (a position held
    by someone other than the notebook that the notebook rejects is a dispute with a party).
    ``cannot-tell`` means the claim names a possible party in an unfavourable predicate and
    nothing in the record shows it is not adverse; it is routed to a person like ``adverse``.
    A claim that reports a document's own words about its own issuer is not read as adverse to
    that issuer on weak words alone (a district's budget projecting its own balance falling).
    """
    text = str(claim.get("text") or "")
    parties = [p for p in parties if p]
    strong = _STRONG.findall(text)
    weak = [w if isinstance(w, str) else w[0] for w in _WEAK.findall(text)]
    if any(s.get("stance") == "rejecting" and s.get("holder") not in (None, "notebook") for s in claim.get("stances") or []):
        return "cannot-tell", "the notebook rejects a position someone else holds, which is a dispute with a party"
    listed = [p for p in parties if re.search(rf"\b{re.escape(p)}\b", text, re.IGNORECASE)]
    if strong:
        names = _party_candidates(text, parties)
        if names:
            return "adverse", f"names {', '.join(names[:3])} alongside “{strong[0]}”"
        return "cannot-tell", f"uses “{strong[0]}” and the record cannot show who it is about"
    if listed and weak:
        return "adverse", f"names {', '.join(listed)}, a party the commission lists, in an unfavourable predicate (“{weak[0]}”)"
    if not weak:
        return "not-adverse", "no unfavourable predicate in the claim's words"
    scope = text
    m = _reporting_verb(text)
    if m:
        issuer = _first_clause(text)[: m.start()]
        scope = text[len(issuer):]
        names = [n for n in _party_candidates(scope, parties) if n.lower() not in issuer.lower()]
    else:
        names = _party_candidates(scope, parties)
    if names:
        return "cannot-tell", f"names {', '.join(names[:3])} near “{weak[0]}”, and nothing on record shows it is not adverse"
    return "not-adverse", f"“{weak[0]}” is not said of an identifiable person or organisation"


def classify(claim: Mapping, *, sources: Mapping[str, Mapping], derivations: Mapping | None = None,
             page: Mapping | None = None, quotation_min_words: int = 4) -> dict[str, Any]:
    """What kind of claim this is, read from the record, not from a model.

    Returns {kinds: [...], why: {kind: reason}}. Kinds may combine: ``document`` (cites its
    subject, or is phrased about a document), ``number`` (a computed number: it has a recorded
    derivation, or a value computed from datasets or by the notebook), ``quotation`` (quotes at
    least four words), ``absence`` (recorded by flip, or phrased as one), ``background``
    (none of the first three)."""
    text = str(claim.get("text") or "")
    notes = str(claim.get("notes") or "")
    kinds: dict[str, str] = {}
    about = list(claim.get("about") or [])
    if about:
        kinds["document"] = f"cites {', '.join(about)} as its subject"
    elif _document_phrased(text):
        kinds["document"] = "is phrased as what a document says, but cites it as evidence, not as its subject"
    evidence_ids = [i for i in claim.get("sources") or [] if i not in about]
    datasets = [i for i in evidence_ids if (sources.get(i) or {}).get("kind") == "dataset"]
    derived = bool((derivations or {}).get(claim.get("id")))
    figures = figures_in(text)
    if derived:
        kinds["number"] = "has a recorded derivation"
    elif figures and datasets:
        kinds["number"] = f"states figures computed from datasets {', '.join(datasets)}"
    elif figures and _COMPUTED_NOTE.search(notes):
        kinds["number"] = "states figures its notes describe as computed"
    elif figures and _STAT.search(text) and "document" not in kinds:
        kinds["number"] = "states statistics the notebook computed"
    if quotations_in(text, quotation_min_words):
        kinds["quotation"] = "quotes a passage"
    a, detail = _absence_reading(text, page)
    if a:
        kinds["absence"] = detail
    if not ({"document", "number", "quotation"} & kinds.keys()):
        kinds["background"] = "a claim about the world, witnessed by its sources"
    order = ("absence", "quotation", "document", "number", "background")
    return {"kinds": [k for k in order if k in kinds], "why": kinds, "absence": a}


# ---------------------------------------------------------------------------------------------
# Sources: grade derivation, origins
# ---------------------------------------------------------------------------------------------

def _record_authority(src: Mapping) -> Mapping | None:
    sup = src.get("support") or {}
    v = sup.get("record_authority")
    if sup.get("basis") != "official-record" or not sup.get("method") or not isinstance(v, Mapping):
        return None
    if v.get("role") not in ("issuer", "custodian"):
        return None
    if not all(isinstance(v.get(k), str) and v[k].strip() for k in ("scope", "limit", "sha256")):
        return None
    return v


_INDEPENDENCE = ("independent", "corroborated", "self-reported", "derivative")


def derive_grade(src: Mapping) -> str:
    """flip's letter, recomputed from the support tuple (flip SPEC §5.4) so drift is visible."""
    sup = src.get("support") or {}
    ind = str(src.get("independence") or "")
    if src.get("status") == "recorded":
        return "?"
    if not (ind in _INDEPENDENCE or (not ind and sup.get("seeded") == "legacy-grade")):
        return "?"
    if sup.get("seeded") == "legacy-grade":
        g = str(src.get("grade") or "?")
        return g if g in GRADES else "?"
    if ind == "derivative":
        return "D"
    if sup.get("base_defined") is False:
        return "C"
    basis = str(sup.get("basis") or "")
    if ind == "independent" and basis in STRONG_BASES:
        return "A"
    if ind == "self-reported" and _record_authority(src):
        return "B"
    if ind in ("independent", "corroborated") and basis and sup.get("method"):
        return "B"
    return "C"


#: Hosts that publish many unrelated parties' documents: the origin is the owner path or the
#: document, not the host.
_PLATFORM_OWNER = {"github.com", "huggingface.co", "gitlab.com", "medium.com", "substack.com",
                   "youtube.com", "x.com", "twitter.com", "linkedin.com", "facebook.com", "app.smore.com"}
_PLATFORM_DOC = {"arxiv.org", "doi.org", "dx.doi.org", "ssrn.com", "papers.ssrn.com", "osti.gov", "www.osti.gov",
                 "pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "europepmc.org", "www.ebi.ac.uk", "jstor.org",
                 "sciencedirect.com", "link.springer.com", "nature.com", "pnas.org", "plos.org", "wiley.com",
                 "tandfonline.com", "mdpi.com", "frontiersin.org", "sagepub.com", "nber.org", "zenodo.org",
                 "osf.io", "researchgate.net", "semanticscholar.org", "drive.google.com", "docs.google.com",
                 "dropbox.com", "scribd.com", "archive.org", "wikipedia.org", "en.wikipedia.org",
                 "researchsquare.com", "www.arcgis.com", "arcgis.com"}
_SECOND_LEVEL = {"co.uk", "org.uk", "gov.uk", "ac.uk", "com.au", "gov.au", "co.nz", "co.jp", "k12.nj.us", "nj.us", "ny.us"}


def canonical_url(url: str | None) -> str | None:
    """A URL reduced to what identifies the document: no scheme, www, tracking parameters,
    fragment or trailing slash, and a web-archive replay unwrapped to the page it archived."""
    if not url or not isinstance(url, str) or not re.match(r"https?://", url):
        return None
    m = re.match(r"https?://(web\.)?archive\.org/web/\d+[a-z_]*/(.+)$", url)
    if m:
        url = m.group(2) if re.match(r"https?://", m.group(2)) else "http://" + m.group(2)
    p = urlsplit(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
         if not k.lower().startswith(("utm_", "fbclid", "gclid", "mc_", "ref", "usp"))]
    path = p.path.rstrip("/") or ""
    return host + path + ("?" + urlencode(q) if q else "")


def _issuer(url: str | None) -> str | None:
    c = canonical_url(url)
    if not c:
        return None
    host = c.split("/", 1)[0].split("?")[0]
    path = c[len(host):]
    if host in _PLATFORM_DOC or any(host.endswith("." + h) for h in _PLATFORM_DOC):
        return c.split("?")[0] if "drive.google" not in host else c
    if host in _PLATFORM_OWNER:
        seg = [s for s in path.split("/") if s][:1]
        return host + ("/" + seg[0].lower() if seg else "")
    labels = host.split(".")
    tail2 = ".".join(labels[-2:])
    tail3 = ".".join(labels[-3:])
    if tail2 in _SECOND_LEVEL or tail3 in _SECOND_LEVEL:
        n = 4 if tail3 in _SECOND_LEVEL else 3
        return ".".join(labels[-n:])
    return tail2


_LINK = re.compile(r"\b(?:copy|mirror|republish\w*|syndicat\w*|reprint\w*|duplicate|twin|same (?:document|text|release|report|file) as|wire copy)\s+(?:of\s+|as\s+)?([A-Z]{1,2}\d+)\b", re.IGNORECASE)


def origins(sources: Iterable[Mapping]) -> dict[str, dict[str, Any]]:
    """Group sources by where their content originated, conservatively (merging when in doubt,
    so independent origins are never over-counted).

    Two sources share an origin when they hold identical bytes (custody sha256), point at the
    same canonical URL, come from the same issuer (registrable domain, or the owner on a hosting
    platform), or one's notes name the other as its copy, mirror, twin or republication.
    Returns {source id: {origin: <group key>, members: [...], basis: [...]}}."""
    srcs = [s for s in sources if s.get("id")]
    parent = {s["id"]: s["id"] for s in srcs}
    basis: dict[str, set[str]] = {s["id"]: set() for s in srcs}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str, why: str) -> None:
        ra, rb = find(a), find(b)
        basis[a].add(why)
        basis[b].add(why)
        if ra != rb:
            parent[max(ra, rb, key=_idkey)] = min(ra, rb, key=_idkey)

    by: dict[tuple[str, str], str] = {}
    for s in srcs:
        keys = []
        sha = (s.get("custody") or {}).get("sha256")
        if sha:
            keys.append(("same bytes", sha))
        cu = canonical_url(s.get("url"))
        if cu:
            keys.append(("same address", cu))
        iss = _issuer(s.get("url"))
        if iss:
            keys.append(("same issuer", iss))
        for k in keys:
            if k in by:
                union(s["id"], by[k], f"{k[0]} as {by[k]}")
            else:
                by[k] = s["id"]
        for m in _LINK.finditer(" ".join(str(s.get(f) or "") for f in ("notes", "description"))):
            other = m.group(1)
            if other in parent and other != s["id"]:
                union(s["id"], other, f"its record names {other} as the same content")
    groups: dict[str, list[str]] = {}
    for s in srcs:
        groups.setdefault(find(s["id"]), []).append(s["id"])
    return {s["id"]: {"origin": find(s["id"]), "members": sorted(groups[find(s["id"])], key=_idkey),
                      "basis": sorted(basis[s["id"]])} for s in srcs}


def _idkey(x: str) -> tuple:
    m = re.match(r"([A-Za-z]+)(\d+)", str(x))
    return (m.group(1), int(m.group(2))) if m else (str(x), 0)


# ---------------------------------------------------------------------------------------------
# Load-bearing and reach
# ---------------------------------------------------------------------------------------------

_CLAIM_REF = re.compile(r"\bC\d+\b")


def load_bearing(snap: Mapping, story: Mapping, standards: Mapping) -> dict[str, list[str]]:
    """{claim id: [bases]} for every load-bearing claim.

    The accepted default is "any claim the recorded answer cites, plus the first beat of any
    piece". flip has its own ``load_bearing`` flag, set by whoever added the claim; it is honoured
    too (the union is the conservative reading), and the basis is reported so a person can see
    when the flag alone is what makes a claim a person's."""
    lb = standards.get("load_bearing", {})
    out: dict[str, list[str]] = {}
    ids = {c["id"] for c in snap.get("claims") or []}
    if lb.get("flip_flag", True):
        for c in snap.get("claims") or []:
            if c.get("load_bearing"):
                out.setdefault(c["id"], []).append("flip records it as load-bearing")
    if lb.get("answer_cites", True):
        for q in snap.get("questions") or []:
            ans = q.get("answer")
            text = ans if isinstance(ans, str) else json.dumps(ans) if ans else ""
            for cid in dict.fromkeys(_CLAIM_REF.findall(text or "")):
                if cid in ids:
                    out.setdefault(cid, []).append(f"the recorded answer to {q['id']} cites it")
    if lb.get("first_beat", True):
        for p in (story.get("outline") or {}).get("projections") or []:
            beats = p.get("beats") or []
            if beats:
                for cid in beats[0].get("claims") or []:
                    if cid in ids:
                        out.setdefault(cid, []).append(f"{p.get('id')} leads with it ({beats[0].get('id')})")
    return out


def _reach(snap: Mapping, story: Mapping) -> dict[str, dict[str, int]]:
    claims = {c["id"]: c for c in snap.get("claims") or []}
    reach = {cid: {"reader_questions": 0, "beats": 0, "claims": 0, "answers": 0} for cid in claims}
    for rq in (story.get("reader_questions") or {}).get("questions") or []:
        if rq.get("withdrawn"):
            continue
        for cid in rq.get("claims") or []:
            if cid in reach:
                reach[cid]["reader_questions"] += 1
    for p in (story.get("outline") or {}).get("projections") or []:
        for b in p.get("beats") or []:
            for cid in b.get("claims") or []:
                if cid in reach:
                    reach[cid]["beats"] += 1
    for q in snap.get("questions") or []:
        text = q.get("answer") if isinstance(q.get("answer"), str) else ""
        for cid in set(_CLAIM_REF.findall(text or "")):
            if cid in reach:
                reach[cid]["answers"] += 1
    # claims that rest on this one, transitively
    children: dict[str, set[str]] = {cid: set() for cid in claims}
    for c in claims.values():
        for parent in c.get("derives_from") or []:
            if parent in children:
                children[parent].add(c["id"])
    for cid in claims:
        seen: set[str] = set()
        stack = list(children[cid])
        while stack:
            x = stack.pop()
            if x not in seen:
                seen.add(x)
                stack.extend(children.get(x, ()))
        reach[cid]["claims"] = len(seen)
    return reach


def _reach_total(r: Mapping[str, int]) -> int:
    return sum(r.values())


# ---------------------------------------------------------------------------------------------
# Assessing
# ---------------------------------------------------------------------------------------------

def _passages(story: Mapping, claim_id: str) -> list[dict]:
    """Passages recorded for a claim. Stringer-side record ``story/passages.json``
    ({passages: [{claim, source, text, by, at}]}) until flip can pin passages in any source."""
    return [p for p in (story.get("passages") or {}).get("passages") or []
            if p.get("claim") == claim_id and p.get("text") and not p.get("withdrawn")]


def _derivation_specs(story: Mapping, claim_id: str) -> list[dict]:
    d = ((story.get("derivations") or {}).get("derivations") or {}).get(claim_id)
    if not d:
        return []
    return list(d) if isinstance(d, list) else [d]


def _stated_number(v: Any) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[−–]", "-", str(v or "")).replace(",", "").replace("$", "").replace("%", "").strip()
    s = re.sub(r"[^0-9.eE+-]", "", s)
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _digits(v: Any) -> int:
    s = re.sub(r"[^0-9.]", "", str(v or ""))
    return len(s.split(".")[1]) if "." in s else 0


def _agrees(recomputed: Any, published: Any) -> bool:
    r, p = _stated_number(recomputed), _stated_number(published)
    if r is None or p is None:
        return False
    return abs(r - p) <= 0.5 * 10 ** -_digits(published) + 1e-9


def _contrary(claim: Mapping) -> list[str]:
    out = []
    exp = claim.get("exposure")
    if exp in ("misattributed", "refuted"):
        out.append(f"flip derives exposure “{exp}” from a severe test that found an error")
    for t in claim.get("tests") or []:
        if t.get("result") == "failed":
            out.append(f"a recorded {t.get('probe')} test failed ({t.get('by') or 'unattributed'}, {str(t.get('at') or '')[:10]})")
    for s in claim.get("stances") or []:
        if s.get("stance") == "rejecting" and s.get("holder") in (None, "notebook"):
            out.append("the notebook's own stance on it is “rejecting”")
    for r in claim.get("rivals") or []:
        out.append(f"a rival claim is declared: {r.get('claim')}")
    if claim.get("status") in ("false-positive", "retracted"):
        out.append(f"flip status is {claim.get('status')}")
    return out


_STATUS_STANDING = {"verified": "established", "needs-2nd": "not established", "unconfirmed": "not established",
                    "asserted": None, "false-positive": "not established", "retracted": "not established"}


def _person_rulings(claim: Mapping, journal: Iterable[Mapping], events: Iterable[Mapping] = ()) -> list[dict]:
    """What people have recorded about a claim: flip status changes and verification records
    whose actor is a person (``human:``), and stringer's person rows in the settlements journal.
    The snapshot does not say who set a status; flip's write events do, when they reach back
    that far, so they are read when the caller supplies them."""
    out = []
    for e in events:
        if e.get("op") == "claim.status" and e.get("id") == claim.get("id") and str(e.get("actor") or "").startswith("human:"):
            st = _STATUS_STANDING.get(str(e.get("to")))
            if st:
                out.append({"by": e["actor"], "at": e.get("ts"), "standing": st,
                            "reason": f"set flip status {e.get('to')}" + (f": {e['because']}" if e.get("because") else ""), "source": "flip"})
    for v in claim.get("verified") or []:
        if str(v.get("by") or "").startswith("human:"):
            out.append({"by": v["by"], "at": v.get("at"), "standing": "established" if claim.get("status") == "verified" else None,
                        "reason": v.get("note") or f"verification ({v.get('method')})", "source": "flip"})
    for row in journal:
        if row.get("item") == claim.get("id") and row.get("act") == "person":
            out.append({"by": row.get("by"), "at": row.get("at"), "standing": row.get("standing"),
                        "reason": row.get("reason"), "source": "journal"})
    return sorted(out, key=lambda r: str(r.get("at") or ""))


def _audit_for(item: str, rule: str | None, std: Mapping, audits: Iterable[Mapping]) -> dict | None:
    """The latest audit of this item's settlement under this rule and standard digest."""
    rows = [a for a in audits if a.get("item") == item and a.get("rule") == rule
            and (a.get("standards") or {}).get("digest") == std.get("digest")]
    return sorted(rows, key=lambda r: str(r.get("at") or ""))[-1] if rows else None


class _Ctx:
    def __init__(self, snap: Mapping, story: Mapping, standards: Mapping, reader: Reader,
                 routing: Mapping | None, profile: Mapping | None):
        self.snap, self.story, self.std, self.reader = snap, story, standards, reader
        self.routing = routing or {}
        kind = (snap.get("notebook") or {}).get("kind")
        self.profile = dict(profile or FLIP_PROFILES.get(kind, FLIP_DEFAULT_PROFILE))
        self.sources = {s["id"]: s for s in snap.get("sources") or []}
        self.claims = {c["id"]: c for c in snap.get("claims") or []}
        self.origins = origins(self.sources.values())
        self.lb = load_bearing(snap, story, standards)
        self.reach = _reach(snap, story)
        self.events = list(story.get("flip_events") or [])
        journal = list(story.get("settlements") or [])
        self.journal = journal
        self.audits = [r for r in journal if r.get("act") == "audit"] + list(story.get("audits") or [])
        self.parties = self._parties()
        self.ref = _std_ref(standards)
        self._texts: dict[str, str | None] = {}
        self.coverage: dict[str, float | None] = {}

    def _parties(self) -> list[str]:
        com = self.story.get("commission") or {}
        names = list(com.get("parties") or com.get("adverse_parties") or [])
        harm = com.get("harm") or ((self.story.get("signal") or {}).get("triage") or {}).get("harm", {}).get("note")
        if harm:
            names += _party_candidates(str(harm))
        return names

    def text(self, sid: str) -> str | None:
        if sid not in self._texts:
            self._texts[sid] = self.reader.text(sid)
        return self._texts[sid]


def _figures_check(name: str, figures: list[str], held: dict[str, str | None], ids: list[str], param: str | None = None) -> Check:
    readable = {i: t for i, t in held.items() if t}
    if not figures:
        return Check(name, True, "the claim states no figures", tuple(ids), param)
    if not readable:
        return Check(name, None, f"no held text to look in ({', '.join(ids) or 'nothing cited'})", tuple(ids), param)
    have: set[str] = set()
    for t in readable.values():
        have |= _figure_set(t)
    missing = [f for f in dict.fromkeys(figures) if f not in have]
    if missing:
        return Check(name, False, f"not found in {', '.join(readable)}: {', '.join(missing[:6])}", tuple(readable), param)
    return Check(name, True, f"all {len(set(figures))} figures appear in {', '.join(readable)}", tuple(readable), param)


def _assess_document(c: Mapping, ctx: _Ctx, checks: list[Check], reasons: list[str]) -> str:
    """'pass' | 'fail' (a recorded passage does not match: contrary) | 'unmet' (work remains)."""
    rule = ctx.std["rules"]["document"]
    about = list(c.get("about") or [])
    targets = about or list(c.get("sources") or [])
    held = {i: ctx.text(i) for i in targets}
    thin = [i for i in targets if (ctx.sources.get(i) or {}).get("capture_fidelity") == "thin"]
    unread = [i for i, t in held.items() if not t]
    if thin:
        checks.append(Check("held-copy", False, f"{', '.join(thin)}: a thin capture, almost nothing came back", tuple(thin)))
    elif unread:
        checks.append(Check("held-copy", False, f"no readable held copy of {', '.join(unread)}", tuple(unread)))
    else:
        checks.append(Check("held-copy", True, f"held text of {', '.join(targets)}", tuple(targets)))
    figures = figures_in(c.get("text"))
    checks.append(_figures_check("figures-in-held-copy", figures, held, targets))
    if not about:
        checks.append(Check("subject-citation", False, "the document is cited as evidence, not as what the claim is about",
                            tuple(targets), "rules.document.require_subject_citation"))
    else:
        checks.append(Check("subject-citation", True, f"cites {', '.join(about)} as its subject", tuple(about)))
    if thin or unread or (not about and rule.get("require_subject_citation", True)):
        return "unmet"
    passages = [p for p in _passages(ctx.story, c["id"]) if p.get("source") in targets]
    passages = [p for p in passages if len(words(p["text"])) >= rule.get("min_passage_words", 6)]
    if not passages:
        checks.append(Check("passage-recorded", False, "no passage of the document is recorded for this claim",
                            tuple(targets), "rules.document.min_passage_words"))
        return "unmet"
    matched, unmatched = [], []
    for p in passages:
        t = held.get(p["source"])
        (matched if t and quote_matches(p["text"], t) else unmatched).append(p)
    if unmatched:
        checks.append(Check("passage-matches", False,
                            f"the recorded passage is not word for word in the held copy of {', '.join(p['source'] for p in unmatched)}",
                            tuple(p["source"] for p in unmatched)))
        return "fail"
    checks.append(Check("passage-matches", True, f"{len(matched)} recorded passage(s) match word for word in {', '.join(sorted({p['source'] for p in matched}))}",
                        tuple(sorted({p["source"] for p in matched}))))
    claim_words = content_words(_main_text(c.get("text")))
    must, years = _split_figures(c.get("text"))
    irrelevant = [p for p in matched if not (set(must) & _figure_set(p["text"])) and len(claim_words & content_words(p["text"])) < 3]
    if irrelevant:
        checks.append(Check("passage-relevant", False, f"{len(irrelevant)} recorded passage(s) carry none of the claim's figures and "
                            f"fewer than three of its words, e.g. \u201c{irrelevant[0]['text'][:60]}\u201d", tuple(p["source"] for p in irrelevant)))
        return "unmet"
    checks.append(Check("passage-relevant", True, "every recorded passage carries a figure or at least three words of the claim", ()))
    carried = _carriage_check(c, [p["text"] for p in matched], float(rule.get("min_coverage", 0.6)), "rules.document.min_coverage")
    ctx.coverage[c["id"]] = carriage(c.get("text"), [p["text"] for p in matched])["coverage"]
    if rule.get("figures_in_passage", True):
        fc = _figures_check("figures-in-passage", must,
                            {f"{p['source']} passage {n + 1}": p["text"] for n, p in enumerate(matched)},
                            [p["source"] for p in matched], "rules.document.figures_in_passage")
        if fc.passed and years:
            yc = _figures_check("dates-in-held-copy", years, {i: held.get(i) for i in targets}, targets)
            checks.append(yc)
            if yc.passed is not True:
                fc = yc
        checks.append(fc)
        if fc.passed is not True:
            return "unmet"
    subjects = about or targets
    missing = [i for i in subjects if i not in {p["source"] for p in matched}]
    if missing:
        checks.append(Check("every-subject", False, f"no matched passage for {', '.join(missing)}", tuple(missing)))
        return "unmet"
    checks.append(carried)
    if not carried.passed:
        return "short"
    reasons.append(f"A recorded passage of {', '.join(sorted({p['source'] for p in matched}))} matches the held copy word for word"
                   + (" and carries every figure the claim states." if figures else "."))
    return "pass"


def _assess_background(c: Mapping, ctx: _Ctx, checks: list[Check], reasons: list[str]) -> tuple[str, dict]:
    rule = ctx.std["rules"]["background"]
    ev = [i for i in c.get("sources") or [] if i not in (c.get("about") or [])]
    counted, origins_seen = [], {}
    for i in ev:
        s = ctx.sources.get(i)
        if not s:
            continue
        g = s.get("grade") or "?"
        if s.get("independence") == "independent" and _GRADE_RANK.get(g, 0) >= _GRADE_RANK[rule.get("origin_min_grade", "B")]:
            counted.append(i)
            o = ctx.origins[i]["origin"]
            origins_seen.setdefault(o, []).append(i)
    quality = {
        "cited": ev,
        "grades": {i: (ctx.sources.get(i) or {}).get("grade", "?") for i in ev},
        "independent_origins": len(origins_seen),
        "origins": dict(origins_seen.items()),
        "flip_corroboration": c.get("corroboration"),
    }
    need = int(rule.get("min_independent_origins", 2))
    merged = [m for m in origins_seen.values() if len(m) > 1]
    detail = f"{len(origins_seen)} independent origin(s) graded {rule.get('origin_min_grade', 'B')} or better among {', '.join(ev) or 'no sources'}"
    if merged:
        detail += "; counted once: " + "; ".join(f"{'+'.join(m)} ({', '.join(ctx.origins[m[0]]['basis'][:1]) or 'same origin'})" for m in merged)
    path_b = len(origins_seen) >= need
    checks.append(Check("independent-origins", path_b, detail, tuple(counted), "rules.background.min_independent_origins"))
    path_a = False
    if rule.get("allow_passage_path", True):
        primaries = [i for i in ev if (ctx.sources.get(i) or {}).get("grade") and
                     _GRADE_RANK.get(ctx.sources[i].get("grade"), 0) >= _GRADE_RANK[rule.get("passage_min_grade", "A")] and
                     ((ctx.sources[i].get("support") or {}).get("basis") in rule.get("passage_bases", STRONG_BASES))]
        passages = [p for p in _passages(ctx.story, c["id"]) if p.get("source") in primaries]
        hits = [p for p in passages if ctx.text(p["source"]) and quote_matches(p["text"], ctx.text(p["source"]))]
        if primaries:
            if hits:
                carried = _carriage_check(c, [p["text"] for p in hits], float(rule.get("passage_min_coverage", 0.6)),
                                          "rules.background.passage_min_coverage")
                ctx.coverage[c["id"]] = carriage(c.get("text"), [p["text"] for p in hits])["coverage"]
                checks.append(Check("primary-passage", True, f"a passage of grade-{rule.get('passage_min_grade', 'A')} primary {hits[0]['source']} matches its held copy word for word", (hits[0]["source"],)))
                checks.append(carried)
                path_a = bool(carried.passed)
                if not path_a and not path_b:
                    return "short", quality
            elif passages:
                checks.append(Check("primary-passage", False, f"the recorded passage is not word for word in {', '.join(p['source'] for p in passages)}", tuple(p["source"] for p in passages)))
                return "fail", quality
            else:
                checks.append(Check("primary-passage", False, f"no passage recorded from primary {', '.join(primaries)}", tuple(primaries), "rules.background.allow_passage_path"))
        else:
            checks.append(Check("primary-passage", False, f"no cited source is a grade-{rule.get('passage_min_grade', 'A')} primary document", tuple(ev), "rules.background.passage_min_grade"))
    if not (path_a or path_b):
        return "unmet", quality
    if rule.get("figures_must_appear", True):
        basis_ids = [hits[0]["source"]] if path_a and not path_b else counted
        fc = _figures_check("figures-in-sources", figures_in(c.get("text")), {i: ctx.text(i) for i in basis_ids}, basis_ids,
                            "rules.background.figures_must_appear")
        checks.append(fc)
        if fc.passed is not True:
            return "unmet", quality
    # flip must accept the settlement through its own gate
    bar = ctx.profile
    has_a = any((ctx.sources.get(i) or {}).get("grade") == "A" for i in ev)
    flip_ok = (c.get("corroboration") or 0) >= bar["claim_min_independent"] or (bar["claim_grade_a_suffices"] and has_a)
    checks.append(Check("flip-gate", flip_ok, f"flip's bar for this notebook: {bar['claim_min_independent']} independent source(s)"
                        + (" or one grade-A source" if bar["claim_grade_a_suffices"] else "") + f"; recorded corroboration {c.get('corroboration')}", tuple(ev)))
    if not flip_ok:
        return "unmet", quality
    reasons.append((f"A passage of primary {hits[0]['source']} matches word for word" if path_a else
                    f"{len(origins_seen)} sources of independent origin ({', '.join('+'.join(m) for m in origins_seen.values())}) graded {rule.get('origin_min_grade', 'B')} or better")
                   + " and nothing contrary is recorded.")
    return "pass", quality


def _assess_number(c: Mapping, ctx: _Ctx, checks: list[Check], reasons: list[str]) -> str:
    rule = ctx.std["rules"]["number"]
    specs = _derivation_specs(ctx.story, c["id"])
    if not specs:
        checks.append(Check("derivation-recorded", False, "no derivation is recorded for this number", ()))
        return "unmet"
    checks.append(Check("derivation-recorded", True, f"{len(specs)} derivation(s) recorded", ()))
    for spec in specs:
        frm = str(spec.get("from") or "")
        pinned = bool(spec.get("pin")) or (frm.startswith("figure:") and rule.get("accept_figure_sources", True))
        if rule.get("require_pin", True) and not pinned:
            checks.append(Check("pinned-data", False, f"{frm or 'its data'} is not pinned", (frm,), "rules.number.require_pin"))
            return "unmet"
        stated = spec.get("number", c.get("value"))
        if stated is None:
            checks.append(Check("reproduces", None, "the claim states no number to compare", (frm,)))
            return "unmet"
        if not _agrees(spec.get("recomputed"), stated):
            checks.append(Check("reproduces", False, f"recomputed {spec.get('recomputed')} from {frm}, the claim states {stated}", (frm,)))
            return "fail"
        if not spec.get("used", spec.get("rows")):
            checks.append(Check("rows-used", False, f"the derivation used no rows of {frm}", (frm,)))
            return "unmet"
        checks.append(Check("reproduces", True, f"recomputed {spec.get('recomputed')} from {frm}"
                            + (f" (pin {str(spec.get('pin'))[:12]})" if spec.get("pin") else "") + f" agrees with {stated} at its stated precision", (frm,)))
    reasons.append(f"Its derivation{'s' if len(specs) > 1 else ''} reproduce{'' if len(specs) > 1 else 's'} the stated number from pinned data.")
    return "pass"


def _assess_quotation(c: Mapping, ctx: _Ctx, checks: list[Check], reasons: list[str]) -> str:
    rule = ctx.std["rules"]["quotation"]
    quotes = quotations_in(c.get("text"), rule.get("min_words", 4))
    cited = list(dict.fromkeys([*(c.get("about") or []), *(c.get("sources") or [])]))
    spoken = [i for i in cited if (ctx.sources.get(i) or {}).get("kind") in ("interview", "transcript") or
              ((ctx.sources.get(i) or {}).get("support") or {}).get("basis") == "spoken-management-remarks"]
    if spoken and not any(ctx.text(i) for i in cited if i not in spoken):
        checks.append(Check("quote-held", None, f"the quotation comes from speech ({', '.join(spoken)}): the reporter who heard it certifies it", tuple(spoken)))
        return "interview"
    held = {i: ctx.text(i) for i in cited}
    if not any(held.values()):
        checks.append(Check("quote-held", None, "no held text of a cited source to match the quotation against", tuple(cited)))
        return "unmet"
    bad = [q for q in quotes if not any(t and quote_matches(q, t) for t in held.values())]
    if bad:
        checks.append(Check("quote-matches", False, f"not word for word in {', '.join(i for i, t in held.items() if t)}: “{bad[0][:80]}”", tuple(cited)))
        return "fail"
    checks.append(Check("quote-matches", True, f"{len(quotes)} quotation(s) match the held copy word for word", tuple(cited)))
    reasons.append("Every quotation in it matches the held copy word for word.")
    return "pass"


def _assess_lineage(link: Mapping, rule: Mapping, checks: list[Check], assumes: list[str]) -> str:
    """"pass", "fail", or the lesser standing the recorded grade supports."""
    grade, ids = str(link.get("grade") or ""), tuple(link.get("sources") or ())
    assumes.append(f"the grade of {link.get('id')} follows from its citations (the genealogy pack's own check tests this)")
    if link.get("conflicts") == "unresolved":
        checks.append(Check("conflict-resolved", False, f"the evidence for {link.get('id')} conflicts and nobody has resolved it", ids))
        return "fail"
    standing = (rule.get("standings") or {}).get(grade, "not established")
    checks.append(Check("lineage-grade", True if standing == "established" else None,
                        f"graded {grade or 'nothing'} from {', '.join(ids) or 'no source'}", ids, "rules.lineage.standings"))
    return "pass" if standing == "established" else standing


def _cap(standing: str, ceiling: str) -> str:
    return standing if _STANDING_ORDER[standing] <= _STANDING_ORDER[ceiling] else ceiling


def _tier(adverse: str, lb: bool) -> int:
    return 0 if adverse == "adverse" else 1 if adverse == "cannot-tell" else 2 if lb else 3


def _assess_claim(c: Mapping, ctx: _Ctx) -> Assessment:
    std = ctx.std
    cid = c["id"]
    page = ctx.reader.claim_page(cid)
    kinds = classify(c, sources=ctx.sources, derivations=(ctx.story.get("derivations") or {}).get("derivations"),
                     page=page, quotation_min_words=std["rules"]["quotation"].get("min_words", 4))
    adverse, adverse_why = adverse_reading(c, parties=ctx.parties, sources=ctx.sources)
    lb = ctx.lb.get(cid, [])
    reach = ctx.reach.get(cid, {})
    rank = (_tier(adverse, bool(lb)), -_reach_total(reach))
    checks: list[Check] = []
    reasons: list[str] = []
    assumes = [f"the claim limits itself: {x}" for x in _caveats(c.get("text"))]
    graders = set(c.get("sources") or [])
    if graders:
        assumes.append(f"the grades of {', '.join(sorted(graders, key=_idkey))} are the agent's reading against the rubric, checked only by sample")
    for parent in c.get("derives_from") or []:
        assumes.append(f"rests on {parent}")
    a = Assessment(item=cid, item_type="claim", way="default", standing="not established", rule=None,
                   reasons=reasons, checks=checks, standards=ctx.ref, rank=rank, kinds=tuple(kinds["kinds"]),
                   load_bearing=tuple(lb), adverse=adverse, assumes=assumes, reach=reach, flip_status=c.get("status"))
    if c.get("status") in SET_ASIDE:
        a.set_aside = True
        reasons.append(f"{cid} is set aside in flip ({c.get('status')}); it supports nothing.")
        a.next = None
        return a
    contrary = _contrary(c)
    checks.append(Check("no-contrary-evidence", not contrary, "; ".join(contrary) or "nothing contrary recorded (tests, exposure, stances, rivals)", ()))
    # deterministic rules, every one that applies
    results: dict[str, str] = {}
    quality: dict[str, Any] = {}
    applicable = [k for k in ("quotation", "document", "number", "background") if k in kinds["kinds"]]
    link = (ctx.story.get("lineage") or {}).get(cid) if (std["rules"].get("lineage") or {}).get("enabled") else None
    if link:
        applicable = ["lineage"]
        a.kinds = ("lineage",)
    for k in applicable:
        if not std["rules"][k].get("enabled", True):
            results[k] = "disabled"
            checks.append(Check(f"{k}-rule", None, f"the {k} rule is switched off for this pursuit", (), f"rules.{k}.enabled"))
            continue
        if k == "lineage":
            results[k] = _assess_lineage(link, std["rules"]["lineage"], checks, assumes)
        elif k == "document":
            results[k] = _assess_document(c, ctx, checks, reasons)
        elif k == "number":
            results[k] = _assess_number(c, ctx, checks, reasons)
        elif k == "quotation":
            results[k] = _assess_quotation(c, ctx, checks, reasons)
        else:
            results[k], quality = _assess_background(c, ctx, checks, reasons)
    if not quality:
        ev = [i for i in c.get("sources") or [] if i not in (c.get("about") or [])]
        quality = {"cited": ev, "subjects": list(c.get("about") or []),
                   "grades": {i: (ctx.sources.get(i) or {}).get("grade", "?") for i in [*ev, *(c.get("about") or [])]},
                   "flip_corroboration": c.get("corroboration")}
    quality["exposure"] = c.get("exposure")
    if cid in ctx.coverage:
        quality["passage_coverage"] = ctx.coverage[cid]
    a.evidence = quality
    all_pass = bool(applicable) and all(results.get(k) == "pass" for k in applicable)
    failed = [k for k in applicable if results.get(k) == "fail"]
    short = [k for k in applicable if results.get(k) == "short"]
    caveats = [p for p in _passages(ctx.story, cid) if str(p.get("caveat") or "").strip()]
    rule_names = [_rule_ref(std, k) for k in applicable if results.get(k) == "pass"]
    # the standing the record supports, before anyone's ruling
    if contrary or failed:
        standing = "contested"
    elif all_pass:
        standing = "established"
    elif link:
        standing = results["lineage"]
    elif "number" in applicable and results.get("number") != "pass":
        # the inputs of a computed number do not witness the result
        standing = "not established"
    elif any(ch.passed for ch in checks if ch.name in ("independent-origins", "primary-passage")) or \
            any(ch.passed and ch.name in ("figures-in-held-copy", "figures-in-sources") and _distinctive(figures_in(c.get("text"))) for ch in checks) or \
            any(_GRADE_RANK.get((ctx.sources.get(i) or {}).get("grade", "?"), 0) >= 3 and (ctx.sources.get(i) or {}).get("independence") == "independent"
                for i in c.get("sources") or []):
        standing = "probable"
    else:
        standing = "not established"
    # what must go to a person
    ap = std.get("always_person", {})
    person_why: list[tuple[str, str]] = []
    if adverse == "adverse" and ap.get("adverse", True):
        person_why.append(("adverse", f"May be adverse to an identifiable party: {adverse_why}."))
    if adverse == "cannot-tell" and ap.get("adverse_cannot_tell", True):
        person_why.append(("adverse-cannot-tell", f"The record cannot show it is not adverse: {adverse_why}."))
    if kinds["absence"] and ap.get("absence", True):
        person_why.append(("absence", f"A claim of absence: {kinds['why']['absence']}; no search can witness that by rule."))
    if lb and ap.get("load_bearing", True):
        person_why.append(("load-bearing", f"Load-bearing: {'; '.join(lb)}."))
    if results.get("quotation") == "interview" and ap.get("interview_quotation", True):
        person_why.append(("interview-quotation", "A quotation from speech: the reporter who heard it certifies it."))
    rulings = _person_rulings(c, ctx.journal, ctx.events)
    last = rulings[-1] if rulings else None
    # 1. a person has ruled
    if last and last.get("standing"):
        a.way, a.rule = "person", None
        a.standing = last["standing"]
        reasons.insert(0, f"{last['by']} ruled it {last['standing']} ({str(last.get('at') or '')[:10]}): {last.get('reason') or 'no reason given'}.")
        later = [t for t in c.get("tests") or [] if t.get("result") == "failed" and str(t.get("at") or "") > str(last.get("at") or "")]
        if later and a.standing == "established":
            a.way, a.why_code = "exception", "contrary-since-ruling"
            a.standing = "contested"
            a.why = "A test recorded after the person's ruling found an error."
            a.next = "A person re-reads it against the failed test."
        return _route(a, ctx)
    # 2. it must be a person's
    if person_why:
        a.way = "person"
        a.why_code = person_why[0][0]
        a.why = " ".join(w for _, w in person_why)
        a.standing = _cap(standing, "probable")
        if all_pass:
            reasons.append(f"Meets {', '.join(rule_names)}, but a person must read it.")
        a.next = "A person reads the passage and rules on it" + (" and the subject is put the finding before publication." if a.why_code == "adverse" else ".")
        return _route(a, ctx)
    # 3a. the agent recorded a passage as supporting only part of the claim
    if caveats and not contrary and not failed:
        a.way, a.why_code = "exception", "passage-caveat"
        a.standing = _cap(standing, "probable")
        a.why = "The agent recorded the passage as partial: " + "; ".join(
            f"{p.get('source')}: {str(p.get('caveat')).strip()}" for p in caveats) + "."
        a.next = "A person reads the passage against the claim; split the claim if only part of it is carried."
        if all_pass:
            reasons.append(f"Meets {', '.join(rule_names)}, but the agent said its passage is partial.")
        return _route(a, ctx)
    # 3. settled by standard (and perhaps audited)
    if all_pass and not contrary:
        rule = "+".join(rule_names)
        audit = _audit_for(cid, rule, ctx.ref, ctx.audits)
        a.rule, a.standing = rule, "established"
        if audit and audit.get("result") == "disagree":
            a.way, a.standing, a.why_code = "exception", "not established", "audit-disagreed"
            a.why = f"An audit by {audit.get('by')} disagreed with {rule}: {audit.get('note') or 'no note'}."
            a.next = "A person rules on it; the disagreement counts against the rule."
        elif audit and audit.get("result") == "agree":
            a.way = "sample"
            reasons.append(f"Audited by {audit.get('by')} on {str(audit.get('at') or '')[:10]}: agreed.")
        else:
            a.way = "standard"
        return _route(a, ctx)
    # 4. a check found something wrong, or the record contradicts itself
    if contrary or failed:
        a.way, a.standing = "exception", "contested"
        a.why_code = "contrary-evidence" if contrary else f"{failed[0]}-check-failed"
        a.why = "; ".join(contrary) + ("; " if contrary and failed else "") + \
                "; ".join(ch.detail for ch in checks if ch.passed is False and ch.name in ("passage-matches", "primary-passage", "reproduces", "quote-matches", "conflict-resolved"))
        a.next = "A person decides whether the claim, the passage or the source is wrong."
        return _route(a, ctx)
    # 4b. the passage is genuine but does not carry the claim
    if short:
        a.way, a.why_code = "exception", "passage-short"
        a.standing = _cap(standing, "probable")
        why = "; ".join(ch.detail for ch in checks if ch.name == "passage-carries-claim" and ch.passed is False)
        a.why = why[:1].upper() + why[1:] + "."
        a.next = "A person reads the passage against the claim; or the agent records a passage that carries the rest, or splits the claim."
        return _route(a, ctx)
    if c.get("status") == "verified":
        a.way, a.why_code = "exception", "verified-without-basis"
        a.standing = _cap(standing, "probable")
        who = sorted({v.get("by") for v in c.get("verified") or []} - {None})
        a.why = ("flip records it verified" + (f" (verification by {', '.join(who)})" if who else "") +
                 ", but no standard settles it and no person has ruled.")
        a.next = "A person confirms the ruling, or it goes back to asserted."
        return _route(a, ctx)
    # 5. unsettled: the agent's next move, unless the desk wants these in the queue
    a.standing = standing
    a.next = _next_move(c, kinds["kinds"], checks, results)
    if std.get("thin_evidence", "default") == "exception":
        a.way, a.why_code = "exception", "thin-evidence"
        a.why = "No standard settles it yet: " + (a.next or "evidence is thin") + "."
    else:
        a.way = "default"
    reasons.append("Not settled yet: " + (a.next or "nothing settles it") + ".")
    return _route(a, ctx)


def _next_move(c: Mapping, kinds: list[str], checks: list[Check], results: Mapping[str, str]) -> str:
    failed = {ch.name: ch for ch in checks if ch.passed is not True}
    if "lineage-grade" in failed:
        return f"agent: find a record that names the parent of {c['id']} directly, or show that two records are about the same person"
    if "number" in kinds and "derivation-recorded" in failed and ("held-copy" in failed or "document" not in kinds):
        return f"agent: record a derivation that reproduces {c['id']}'s numbers from pinned data"
    if "held-copy" in failed:
        return f"agent: extract readable text of {', '.join(failed['held-copy'].ids)} (flip extract), or recapture it"
    if "subject-citation" in failed:
        ids = ", ".join(failed["subject-citation"].ids)
        return f"agent: cite {ids} as what {c['id']} is about (flip claim source add {c['id']} --about …) and record the passage it rests on"
    if "passage-recorded" in failed:
        return f"agent: record the passage of {', '.join(failed['passage-recorded'].ids)} that {c['id']} rests on"
    if "figures-in-passage" in failed:
        return f"agent: widen the recorded passage to include every figure {c['id']} states"
    if "derivation-recorded" in failed:
        return f"agent: record a derivation that reproduces {c['id']}'s numbers from pinned data"
    if "pinned-data" in failed:
        return "agent: pin the dataset the derivation reads"
    if "figures-in-sources" in failed or "figures-in-held-copy" in failed:
        ch = failed.get("figures-in-sources") or failed.get("figures-in-held-copy")
        if ch.passed is None:
            return f"agent: extract readable text of {', '.join(ch.ids)} so its figures can be checked"
        return f"agent: find where {c['id']}'s figures come from ({ch.detail}); if computed, record a derivation"
    if "independent-origins" in failed:
        return f"agent: find a second source of independent origin for {c['id']}, or record a passage from a grade-A primary"
    if "flip-gate" in failed:
        return "agent: flip's own bar is not met yet; grade or add the sources flip counts"
    return "agent: gather what the standard asks for"


def _route(a: Assessment, ctx: _Ctx) -> Assessment:
    """Apply machine opinions. They may send an item to the exception queue and lower its
    standing to at most "probable"; they never raise a standing or settle anything."""
    a = _route_ops(a, ctx)
    a.awaiting = a.way == "exception" or (a.way == "person" and a.why is not None)
    return a


def _route_ops(a: Assessment, ctx: _Ctx) -> Assessment:
    ops = ctx.routing.get(a.item)
    if not ops:
        return a
    for op in ops if isinstance(ops, list) else [ops]:
        if not isinstance(op, Mapping):
            continue
        a.routed_by.append({k: op.get(k) for k in ("by", "route", "why", "score", "supports", "missing", "reading") if k in op})
        if op.get("route") == "hold" and a.way in ("standard", "sample") and a.why_code != "routed":
            # no machine reading could be taken: not settled until one is, and not a person's yet
            a.way, a.why_code = "default", "awaiting-reading"
            a.why = None
            a.next = f"stringer: take the machine reading before {a.item} is settled ({op.get('why') or 'none taken yet'})"
            if a.standing:
                a.standing = _cap(a.standing, "probable")
            continue
        if op.get("route") in ("exception", "person") and a.way in ("standard", "default", "sample"):
            a.way = "exception"
            a.why_code = "routed"
            a.why = f"A machine check ({op.get('by') or 'unnamed'}) asks a person to look: {op.get('why') or 'no reason given'}."
            a.next = "A person reads it; the machine opinion alone settles nothing."
            if a.standing:
                a.standing = _cap(a.standing, "probable")
            a.rule = a.rule  # the rule that would have settled it stays named
    return a


def _assess_source(s: Mapping, ctx: _Ctx, claim_out: Mapping[str, Assessment]) -> Assessment:
    std = ctx.std
    sid = s["id"]
    rule = std["rules"]["grade"]
    g = s.get("grade") or "?"
    checks: list[Check] = []
    reasons: list[str] = []
    cited_by = [cid for cid in ctx.claims if sid in (ctx.claims[cid].get("sources") or []) or sid in (ctx.claims[cid].get("about") or [])]
    reach_total = sum(1 + _reach_total(ctx.reach.get(cid, {})) for cid in cited_by)
    lb_claims = [cid for cid in cited_by if cid in ctx.lb]
    adverse_claims = [cid for cid in cited_by if claim_out.get(cid) and claim_out[cid].adverse in ("adverse", "cannot-tell")]
    a = Assessment(item=sid, item_type="source", way="default", standing=None, rule=None, reasons=reasons, checks=checks,
                   standards=ctx.ref, grade=g, reach={"claims": len(cited_by), "total": reach_total},
                   rank=(0 if adverse_claims else 2 if lb_claims else 3, -reach_total))
    judged = derive_grade(s) != "?"
    checks.append(Check("judged", judged, "flip can read the recorded judgment" if judged else "no judgment flip can read: it corroborates nothing", (sid,)))
    derived = derive_grade(s)
    checks.append(Check("letter-follows", derived == g, f"the tuple derives {derived}; flip shows {g}", (sid,)))
    sha = (s.get("custody") or {}).get("sha256")
    if rule.get("require_custody", True):
        checks.append(Check("custody", bool(sha) and s.get("status") != "recorded",
                            "bytes held, sha256 " + str(sha)[:12] if sha else "no bytes in custody", (sid,), "rules.grade.require_custody"))
    thin = s.get("capture_fidelity") == "thin"
    if rule.get("block_thin_capture", True):
        checks.append(Check("not-thin", not (thin and _GRADE_RANK.get(g, 0) >= 3),
                            "a thin capture graded above C" if thin and _GRADE_RANK.get(g, 0) >= 3 else
                            ("thin capture, graded C or below" if thin else f"capture fidelity {s.get('capture_fidelity')}"), (sid,),
                            "rules.grade.block_thin_capture"))
    ra = (s.get("support") or {}).get("record_authority")
    if isinstance(ra, Mapping):
        checks.append(Check("authority-names-held-copy", bool(sha) and ra.get("sha256") == sha,
                            "the record-authority assessment names the held copy" if ra.get("sha256") == sha else
                            "the record-authority assessment names a different copy than the one held", (sid,)))
    a.evidence = {"independence": s.get("independence"), "basis": (s.get("support") or {}).get("basis"),
                  "origin": ctx.origins[sid]["origin"], "same_origin_as": [m for m in ctx.origins[sid]["members"] if m != sid],
                  "fidelity": s.get("capture_fidelity"), "freshness": s.get("freshness")}
    if s.get("freshness") == "dated":
        a.assumes.append("dated: the evidence is older than the profile's freshness threshold")
    if (s.get("custody") or {}).get("strategy") == "archive-replay":
        a.assumes.append("an archived copy: it shows the page as it was when archived")
    a.assumes.append("graded by the agent against the rubric; reading checked only by sample")
    # a person's ruling on the grade as it stands now (a regrade after it no longer applies)
    rulings = [r for r in ctx.journal if r.get("act") == "person" and r.get("item") == sid and r.get("grade") == g
               and isinstance(r.get("stands"), bool)]
    ruling = sorted(rulings, key=lambda r: str(r.get("at") or ""))[-1] if rulings else None
    if ruling is not None and ruling["stands"] and judged:
        a.way, a.rule = "person", None
        reasons.append(f"{ruling.get('by')} ruled that grade {g} stands ({str(ruling.get('at') or '')[:10]}): "
                       f"{ruling.get('reason') or 'no reason given'}.")
        a.assumes = [x for x in a.assumes if not x.startswith("graded by the agent")]
        return _route(a, ctx)
    graders = [e for e in ctx.events if e.get("op") == "source.grade" and e.get("id") == sid]
    if graders and str(graders[-1].get("actor") or "").startswith("human:") and judged:
        a.way, a.rule = "person", None
        reasons.append(f"Graded {g} by {graders[-1]['actor']} ({str(graders[-1].get('ts') or '')[:10]}).")
        a.assumes = [x for x in a.assumes if not x.startswith("graded by the agent")]
        return _route(a, ctx)
    if g == "?" or not judged:
        a.next = f"agent: grade {sid} against the rubric (flip grade {sid} …)"
        reasons.append(f"{sid} is not graded yet; it supports nothing until it is.")
        if lb_claims and all(_sole_support(ctx.claims[cid], sid, ctx) for cid in lb_claims):
            a.way, a.why_code = "exception", "sole-support-ungraded"
            a.why = f"The only support for load-bearing {', '.join(lb_claims)}, and not graded."
        return _route(a, ctx)
    failed = [ch for ch in checks if ch.passed is False and ch.name != "judged"]
    if failed:
        a.way, a.why_code = "exception", "rubric-check-failed"
        a.why = "; ".join(ch.detail for ch in failed) + "."
        a.next = "A person looks at the grade and the capture."
        return _route(a, ctx)
    sole_lb = [cid for cid in lb_claims if _sole_support(ctx.claims[cid], sid, ctx)]
    if adverse_claims:
        a.way, a.why_code = "exception", "decides-adverse"
        a.why = f"Its grade decides {', '.join(adverse_claims)}, which may be adverse to a named party."
        a.next = "A person checks the grade before the adverse claim is ruled on."
        a.rule = _rule_ref(std, "grade")
        return _route(a, ctx)
    if sole_lb:
        a.way, a.why_code = "exception", "sole-support-load-bearing"
        mates = [m for m in ctx.origins[sid]["members"] if m != sid and any(m in (ctx.claims[x].get("sources") or []) for x in sole_lb)]
        a.why = (f"The only support for load-bearing {', '.join(sole_lb)}" +
                 (f" (with {', '.join(mates)}, one origin: {ctx.origins[sid]['basis'][0] if ctx.origins[sid]['basis'] else 'same origin'})" if mates else "") + ".")
        a.next = "A person checks the grade, since a load-bearing claim rests on it alone."
        a.rule = _rule_ref(std, "grade")
        return _route(a, ctx)
    if not rule.get("enabled", True):
        a.why_code = "rule-disabled"
        reasons.append("The grade rule is switched off for this pursuit; the grade stands as the agent's.")
        return _route(a, ctx)
    a.rule = _rule_ref(std, "grade")
    reasons.append(f"Grade {g} follows from the recorded tuple ({s.get('independence')}, {(s.get('support') or {}).get('basis')}), the bytes are held"
                   + (", and the capture is not thin." if not thin else ", and a thin capture is held at C or below."))
    audit = _audit_for(sid, a.rule, ctx.ref, ctx.audits)
    if audit and audit.get("result") == "disagree":
        a.way, a.why_code = "exception", "audit-disagreed"
        a.why = f"An audit by {audit.get('by')} disagreed with the grade: {audit.get('note') or 'no note'}."
        a.next = "A person regrades it; the disagreement counts against the rubric."
    elif audit and audit.get("result") == "agree":
        a.way = "sample"
        reasons.append(f"Audited by {audit.get('by')} on {str(audit.get('at') or '')[:10]}: agreed.")
    else:
        a.way = "standard"
    return _route(a, ctx)


def _sole_support(claim: Mapping, sid: str, ctx: _Ctx) -> bool:
    """True when this source is the claim's only support: the only cited source, or the only
    origin among its judged, non-derivative citations."""
    cited = list(dict.fromkeys([*(claim.get("sources") or []), *(claim.get("about") or [])]))
    if cited == [sid]:
        return True
    live = [i for i in cited if (ctx.sources.get(i) or {}).get("grade") not in (None, "?", "D")]
    groups = {ctx.origins[i]["origin"] for i in live if i in ctx.origins}
    return sid in live and len(groups) == 1


def _regrade(a: Assessment, ctx: _Ctx) -> Assessment:
    """A person ruled that a source's grade does not stand: it waits on a regrade."""
    rows = [r for r in ctx.journal if r.get("act") == "person" and r.get("item") == a.item and r.get("stands") is False
            and r.get("grade") == a.grade]
    if rows and a.way != "person":
        r = sorted(rows, key=lambda r: str(r.get("at") or ""))[-1]
        a.reasons.append(f"{r.get('by')} ruled that grade {a.grade} does not stand ({str(r.get('at') or '')[:10]}): {r.get('reason')}.")
        a.next = f"regrade {a.item} (flip grade {a.item} …): {r.get('reason')}"
    return a


def assess(snap: Mapping, story: Mapping | None = None, standards: Mapping | None = None, *,
           reader: Reader | None = None, routing: Mapping | None = None,
           profile: Mapping | None = None) -> list[Assessment]:
    """Decide, for every claim and every source, which of the five ways settles it.

    ``snap`` is a flip-snapshot/1 document. ``story`` holds stringer's records, keyed by file
    stem with dashes as underscores (``commission``, ``derivations``, ``reader_questions``,
    ``outline``, ``passages``) plus ``settlements`` (the journal rows) and ``audits``.
    ``standards`` is a standard set (``effective(desk, commission)``; the desk default when
    omitted). ``reader`` supplies held texts and claim frontmatter the snapshot omits.
    ``routing`` maps item ids to machine opinions ({route, why, by, score}); they can send an
    item to a person and never settle one. ``profile`` overrides flip's verification bar when
    the notebook has a local profile.
    """
    story = story or {}
    if standards is None:
        standards = effective(DEFAULT_STANDARDS, story.get("commission"))
    elif "digest" not in standards:
        standards = {**standards, "digest": digest_of(standards)}
    ctx = _Ctx(snap, story, standards, reader or _NO_READER, routing, profile)
    claims = [_assess_claim(c, ctx) for c in sorted(ctx.claims.values(), key=lambda c: _idkey(c["id"]))]
    by_id = {a.item: a for a in claims}
    sources = [_regrade(_assess_source(s, ctx, by_id), ctx) for s in sorted(ctx.sources.values(), key=lambda s: _idkey(s["id"]))]
    return claims + sources


# ---------------------------------------------------------------------------------------------
# Settlements: what would be written to flip, as data
# ---------------------------------------------------------------------------------------------

def _flip(*args: str) -> list[str]:
    return ["flip", "--actor", ACTOR, *args]


def _tag(a: Assessment) -> str:
    s = a.standards
    return f"standard {s['id']} v{s['version']} rule {a.rule} (digest {str(s['digest'])[:12]})"


def settlements(assessments: Iterable[Assessment], already: Mapping, journal: Iterable[Mapping] = ()) -> list[Action]:
    """The flip commands that would record what the standards settled, idempotent against what
    ``already`` (the current flip snapshot) and the settlements ``journal`` hold.

    Each action carries its argv, the undo argv, the journal row to append to
    ``story/settlements.jsonl``, and a note. Settled claims are recorded through flip's own gate:
    a document or quotation claim by a severe surviving attribution test per subject (flip
    accepts that in place of corroboration for subject-only claims), a number by a
    ``recomputation`` verification pointing at its derivation, a background claim by an
    ``independent-sources`` verification documenting the count (flip's bar is checked first);
    then ``claim status verified``. A claim the standards settled earlier that no longer meets
    them gets a ``reopen`` action. Sources settled by the grade rule need no flip write (the
    grade is already recorded); they get a journal row only. Nothing is executed here.
    """
    claims = {c["id"]: c for c in already.get("claims") or []}
    rows = list(journal)
    active = _active_settlements(rows)
    out: list[Action] = []
    for a in assessments:
        if a.item_type == "source":
            if a.way in ("standard", "sample") and a.rule and active.get(a.item, {}).get("rule") != a.rule:
                out.append(Action(item=a.item, act="settle", rule=a.rule, argv=[], undo=[],
                                  journal=_row(a, "settle", [], []),
                                  note=f"{a.item} grade {a.grade} stands by {_tag(a)}; nothing to write to flip."))
            continue
        c = claims.get(a.item)
        if c is None:
            continue
        settled_now = a.way in ("standard", "sample") and a.standing == "established" and a.rule
        prev = active.get(a.item)
        if settled_now and set(a.kinds) == {"lineage"}:
            if not prev or prev.get("rule") != a.rule or prev.get("standards", {}).get("digest") != a.standards.get("digest"):
                out.append(Action(item=a.item, act="settle", rule=a.rule, argv=[], undo=[],
                                  journal=_row(a, "settle", [], []),
                                  note=f"{a.item} stands by {_tag(a)}; the grade is already in the genealogy record."))
        elif settled_now:
            if prev and prev.get("rule") == a.rule and prev.get("standards", {}).get("digest") == a.standards.get("digest") \
                    and c.get("status") == "verified":
                continue
            argv: list[list[str]] = []
            kinds = set(a.kinds)
            tag = _tag(a)
            if kinds & {"document", "quotation"}:
                subjects = list(c.get("about") or [])
                for sid in subjects:
                    if _has_test(c, sid, tag):
                        continue
                    argv.append(_flip("claim", "test", a.item, "--probe", "attribution",
                                      "--error", f"{sid} does not say what {a.item} attributes to it",
                                      "--would-detect", f"the recorded passage would not be found word for word in the held text of {sid}",
                                      "--if-absent", f"the passage is found word for word, in order, in the held text of {sid}",
                                      "--against", sid, "--result", "survived",
                                      "--note", f"Settled by {tag}: exact match against the held copy."))
            if "number" in kinds and not _has_verify(c, "recomputation", tag):
                argv.append(_flip("claim", "verify", a.item, "--method", "recomputation",
                                  "--against", f"story/derivations.json#{a.item}",
                                  "--note", f"Settled by {tag}: the recorded derivation reproduces the number from pinned data."))
            if "background" in kinds and not _has_verify(c, "independent-sources", tag):
                cited = a.evidence.get("cited") or []
                argv.append(_flip("claim", "verify", a.item, "--method", "independent-sources",
                                  *[x for i in cited for x in ("--against", i)],
                                  "--note", f"Settled by {tag}: {a.reasons[-1] if a.reasons else ''}".strip()))
            previous = c.get("status") or "asserted"
            if previous != "verified":
                argv.append(_flip("claim", "status", a.item, "verified", "--because", f"Settled by {tag}."))
            undo = [_flip("claim", "status", a.item, previous if previous != "verified" else "asserted",
                          "--because", f"Reopened: undoing the settlement by {tag}.")]
            for cmd in argv:
                out.append(Action(item=a.item, act="settle", rule=a.rule, argv=cmd, undo=undo if cmd is argv[-1] else [],
                                  journal=_row(a, "settle", argv, undo) if cmd is argv[-1] else {},
                                  note=f"{a.item}: {cmd[3]} {cmd[4] if len(cmd) > 4 else ''} by {tag}"))
            if not argv:
                out.append(Action(item=a.item, act="settle", rule=a.rule, argv=[], undo=undo,
                                  journal=_row(a, "settle", [], undo), note=f"{a.item}: already recorded in flip; journal row only."))
        elif prev and prev.get("act") == "settle":
            if c.get("status") == "verified":
                cmd = _flip("claim", "status", a.item, "asserted", "--because",
                            f"Reopened: {a.item} no longer meets {prev.get('rule')} ({a.why or (a.reasons[-1] if a.reasons else 'the standards changed')}).")
                redo = prev.get("flip") or []
                out.append(Action(item=a.item, act="reopen", rule=prev.get("rule"), argv=cmd, undo=[r for r in redo if r],
                                  journal=_row(a, "reopen", [cmd], [r for r in redo if r], rule=prev.get("rule")),
                                  note=f"{a.item}: the settlement by {prev.get('rule')} no longer holds."))
            else:
                out.append(Action(item=a.item, act="reopen", rule=prev.get("rule"), argv=[], undo=[],
                                  journal=_row(a, "reopen", [], [], rule=prev.get("rule")),
                                  note=f"{a.item}: the settlement by {prev.get('rule')} no longer holds; flip already shows {c.get('status')}."))
    return out


def _has_test(c: Mapping, sid: str, tag: str) -> bool:
    return any(t.get("probe") == "attribution" and t.get("result") == "survived" and sid in (t.get("against") or [])
               and tag in str(t.get("note") or "") for t in c.get("tests") or [])


def _has_verify(c: Mapping, method: str, tag: str) -> bool:
    return any(v.get("method") == method and tag in str(v.get("note") or "") for v in c.get("verified") or [])


def _active_settlements(rows: Iterable[Mapping]) -> dict[str, dict]:
    """The settlement standing for each item: its last settle row, unless a reopen came after."""
    out: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: str(r.get("at") or "")):
        if r.get("act") == "settle":
            out[r["item"]] = dict(r)
        elif r.get("act") in ("reopen", "person") and r.get("item") in out:
            out.pop(r["item"])
    return out


def settlement_id(row: Mapping) -> str:
    body = {k: row.get(k) for k in ("item", "act", "rule", "standards", "flip")}
    return "ST" + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:10]


def _row(a: Assessment, act: str, argv: list[list[str]], undo: list[list[str]], rule: str | None = None) -> dict[str, Any]:
    """One row of ``story/settlements.jsonl``. ``at`` is left for the writer to stamp: this
    module does not read the clock."""
    row = {
        "schema": "stringer-settlement/1",
        "act": act,
        "item": a.item,
        "item_type": a.item_type,
        "way": a.way,
        "standing": a.standing,
        "grade": a.grade,
        "rule": rule or a.rule,
        "standards": dict(a.standards),
        "by": ACTOR,
        "at": None,
        "reasons": list(a.reasons),
        "checks": [asdict(c) for c in a.checks],
        "evidence": a.evidence,
        "flip": argv,
        "undo": undo,
        "machine": list(a.routed_by),
    }
    row["id"] = settlement_id(row)
    return row


# Public names for what the server reads (kept under their old private names too).
NUM = _NUM
canon = _canon
split_figures = _split_figures
active_settlements = _active_settlements
