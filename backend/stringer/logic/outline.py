"""The outline: how a pursuit becomes one finished piece for one audience.

A projection is planned from what each passage must do for the reader (its function), not from
topics; each beat rests on claims; a beat is ready to write only when every claim under it is
established. Drafting draws on a closed packet, and the gate below holds a draft to that packet
before a person can sign it off. Everything here is deterministic: the same notebook and the same
text always give the same answer, and nothing here calls a model.

JavaScript export -> Python name
    OUTLINE_STATES          OUTLINE_STATES
    CLOSED_STATES           CLOSED_STATES
    LAYERS                  LAYERS
    formOf                  form_of
    digest                  digest
    newProjection           new_projection(spec)            spec is the JS argument object
    blankBeat               blank_beat
    beatReadiness           beat_readiness
    needsFor                needs_for(projection, to, opts)  opts = {gate, manuscriptCurrent}
    track                   track
    settle                  settle
    editBeats               edit_beats
    packetFor               packet_for(projection, snap, story, opts)  opts = {passages}
    assemble                assemble
    splitBeats              split_beats
    sentences               sentences
    refsIn                  refs_in
    quotationsIn            quotations_in
    quoteMatches            quote_matches
    numbersIn               numbers_in
    sentencesOf             sentences_of
    checkDraft              check_draft(text, packet, snap, opts)  opts = {beat}
    critique                critique(projection, snap, story, opts)  opts = {text, passages, harm, model}
    publishability          publishability
    evidence                evidence
    completeness            completeness
    structure               structure
    copy                    copy
    MODEL_CRITIQUE_SCHEMA   MODEL_CRITIQUE_SCHEMA
    modelCritiquePrompt     model_critique_prompt
    keepQuoted              keep_quoted
    readProposal            read_proposal
    beatPrompt              beat_prompt

Errors the JS throws with ``new Error(message)`` are ``ValueError(message)`` here.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

from ._jscompat import (
    DOT, UNDEFINED, WS, arr, base36, ci_literal, coalesce, entries, escape_regex, get, is_number,
    join, js_round, js_str, nullish, num_str, obj, same, to_float, trim, truthy, uniq, utf16_len,
)
from .claim_review import adverse_finding, can_establish
from .story import FORMS, PROJECTION_STATES, SET_ASIDE

_t = js_str  # a value as a JS template literal prints it

#: The states this feature moves a projection through. `released` and later belong to the package.
OUTLINE_STATES: list[str] = PROJECTION_STATES[: PROJECTION_STATES.index("accepted") + 1]
#: A projection in one of these is no longer edited here.
CLOSED_STATES: list[str] = ["released", "superseded"]

#: The review layers, lowest first. A layer with open findings holds the ones above it.
LAYERS: list[dict[str, str]] = [
    {"id": "truth", "label": "Truth", "ask": "Does every assertion rest on an established claim in the packet?"},
    {"id": "publishability", "label": "Publishability", "ask": "Has everyone the piece is adverse to had a chance to respond? Are recorded harms handled?"},
    {"id": "evidence", "label": "Evidence", "ask": "Is each beat carried by more than one source, and has a person opened them?"},
    {"id": "completeness", "label": "Completeness", "ask": "Does the piece answer what this audience asked and correct what it gets wrong?"},
    {"id": "structure", "label": "Structure", "ask": "Do the beats follow the form and say what they are for?"},
    {"id": "copy", "label": "Copy", "ask": "Is it readable: sentence length, terms explained before use, no repeated phrasing?"},
]

_WS_RUN = re.compile(rf"[{WS}]+")


def form_of(id: Any) -> dict[str, Any] | None:
    return next((f for f in FORMS if same(f["id"], id)), None)


def _norm(s: Any) -> str:
    return _WS_RUN.sub(" ", trim(js_str(coalesce(s, ""))).lower())


def _clean(s: Any) -> str:
    return trim(js_str(coalesce(s, "")))


def _list(v: Any) -> list[Any]:
    """``v ?? []`` for a value used as an array."""
    return coalesce(v, [])


def _includes(xs: Any, x: Any) -> bool:
    if isinstance(xs, str):
        return js_str(x) in xs
    return any(same(y, x) for y in xs) if isinstance(xs, list) else False


def digest(text: Any) -> str:
    """A short stable hash, the same in the browser and on the server, for finding keys."""
    h = 5381
    for ch in js_str(text):
        h = ((h * 33) ^ ord(ch)) & 0xFFFFFFFF
    return base36(h)


# ---- the projection -------------------------------------------------------------------------


def blank_beat(id: Any, fn: Any = "") -> dict[str, Any]:
    return {"id": id, "function": fn, "says": "", "reader_questions": [], "claims": [], "connective": False, "corrects": [], "draft": ""}


def new_projection(spec: dict[str, Any]) -> dict[str, Any]:
    """A new projection starts with one beat per function in its form's order."""
    audience = get(spec, "audience")
    audience = None if audience is UNDEFINED else audience
    form = get(spec, "form")
    f = form_of(form)
    if not f:
        raise ValueError(f'Unknown form "{_t(form)}".')
    return obj({
        "id": get(spec, "id"),
        "audience": audience if truthy(audience) else None,
        "form": f["id"],
        "title": _clean(get(spec, "title")) or f["label"],
        "state": "planned",
        "beats": [blank_beat(f"B{i + 1}", fn) for i, fn in enumerate(f["order"])],
        "definitions": [],
        "unknowns": [],
        "findings": [],
    })


def beat_readiness(beat: dict[str, Any], snap: Any) -> dict[str, Any]:
    """Whether one beat may be drafted, and if not, exactly which claims hold it back and why."""
    claims = _list(get(beat, "claims"))
    if truthy(get(beat, "connective")):
        if len(claims):
            return {"state": "waiting", "ready": False, "held": [], "note": "Marked connective but rests on claims. A connective beat carries no facts: remove its claims or unmark it."}
        return {"state": "connective", "ready": True, "held": [], "note": "Connective: it links beats and carries no factual assertion."}
    if not len(claims):
        return {"state": "empty", "ready": False, "held": [], "note": "Rests on no claim yet. Add the claims it rests on, or mark it connective if it only links beats."}
    by_id = {get(c, "id"): c for c in _list(get(snap, "claims"))}
    held = []
    for id in claims:
        c = by_id.get(id)
        if c is None:
            held.append({"id": id, "why": "not in the notebook"})
        elif get(c, "status") in SET_ASIDE:
            held.append({"id": id, "why": f"set aside ({_t(get(c, 'status'))})"})
        elif adverse_finding(c):
            held.append({"id": id, "why": adverse_finding(c)})
        elif not can_establish(c):
            held.append({"id": id, "why": f"{_t(get(c, 'status'))}, not verified"})
    if held:
        note = ", ".join(f"{_t(h['id'])} ({h['why']})" for h in held)
        return {"state": "waiting", "ready": False, "held": held, "note": f"Held back by {note}."}
    return {"state": "ready", "ready": True, "held": [], "note": "Every claim it rests on is established."}


def needs_for(projection: dict[str, Any], to: Any, opts: dict[str, Any] | None = None) -> list[str]:
    """What a projection still needs before it may move to `to`. An empty list means it may."""
    gate = get(opts, "gate")
    manuscript_current = get(opts, "manuscriptCurrent")
    target = next((i for i, s in enumerate(OUTLINE_STATES) if same(s, to)), -1)
    if target < 0:
        return [f'"{_t(to)}" is not set from the outline.']
    out: list[str] = []
    beats = _list(get(projection, "beats"))
    if target >= 1:
        if not len(beats):
            out.append("Add at least one beat.")
        for b in beats:
            if not _clean(get(b, "function")):
                out.append(f"{_t(get(b, 'id'))} needs a function: what it must do for the reader.")
            if not _clean(get(b, "says")):
                out.append(f"{_t(get(b, 'id'))} needs one sentence saying what it tells the reader.")
    if target >= 3:
        for b in beats:
            if not _clean(get(b, "draft")):
                out.append(f"{_t(get(b, 'id'))} has no text yet.")
    if target >= 4:
        if not truthy(gate):
            out.append("The draft has not been checked against the packet.")
        elif not truthy(get(gate, "pass")):
            n = len(gate["findings"])
            out.append(f"The truth check found {n} problem{'' if n == 1 else 's'} in the draft.")
        if not truthy(manuscript_current):
            out.append("Assemble the beats and save them as a manuscript version.")
    if target >= 5:
        out.append("An editor signs it off.")
    return out


def track(projection: dict[str, Any], ctx: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """For each state, what moving there needs. The app shows this as the track."""
    return [{"state": state, "needs": needs_for(projection, state, ctx)} for state in OUTLINE_STATES]


def settle(projection: dict[str, Any]) -> dict[str, Any]:
    """After an edit, return a projection to the highest state it still meets, at most `drafted`.

    Content changes after verification void the sign-off. Unchanged, the same object is returned.
    """
    state = get(projection, "state")
    current = next((i for i, s in enumerate(OUTLINE_STATES) if same(s, state)), -1)
    if current < 0:
        return projection
    cap = min(current, OUTLINE_STATES.index("drafted"))
    while cap > 0 and len(needs_for(projection, OUTLINE_STATES[cap])):
        cap -= 1
    if cap == current:
        return projection
    rest = {k: v for k, v in projection.items() if k != "signoff"}
    rest["state"] = OUTLINE_STATES[cap]
    return rest


def _is_integer(v: Any) -> bool:
    return is_number(v) and math.isfinite(v) and float(v).is_integer()


def edit_beats(projection: dict[str, Any], op: dict[str, Any]) -> dict[str, Any]:
    """Beat edits. Pure: returns a new projection or raises with what is wrong."""
    beats = list(_list(get(projection, "beats")))

    def at(id: Any) -> int:
        i = next((n for n, b in enumerate(beats) if same(get(b, "id"), id)), -1)
        if i < 0:
            raise ValueError(f"No beat {_t(id)} in {_t(get(projection, 'id'))}.")
        return i

    kind = get(op, "op")
    if same(kind, "add"):
        used = [get(b, "id") for b in beats]
        n = len(beats) + 1
        while f"B{n}" in used:
            n += 1
        beat = blank_beat(f"B{n}", _clean(get(op, "function")))
        after = at(get(op, "after")) + 1 if truthy(get(op, "after")) else len(beats)
        beats.insert(after, beat)
    elif same(kind, "remove"):
        beats.pop(at(get(op, "beat")))
    elif same(kind, "move"):
        i = at(get(op, "beat"))
        to = get(op, "to")
        j = int(to) if _is_integer(to) else i + (-1 if same(get(op, "by"), -1) else 1)
        if j < 0 or j >= len(beats):
            return projection
        b = beats.pop(i)
        beats.insert(j, b)
    elif same(kind, "update"):
        i = at(get(op, "beat"))
        f = coalesce(get(op, "fields"), {})
        b = dict(beats[i])
        if "function" in f:
            b["function"] = _clean(f["function"])
        if "says" in f:
            b["says"] = _clean(f["says"])
        for key in ("reader_questions", "claims", "corrects"):
            if key in f:
                b[key] = uniq(x for x in (_clean(v) for v in _list(f[key])) if x)
        if "connective" in f:
            b["connective"] = truthy(f["connective"])
        if "figure" in f:
            if truthy(f["figure"]):
                b["figure"] = _clean(f["figure"])
            else:
                b.pop("figure", None)
        if "draft" in f:
            b["draft"] = trim(js_str(coalesce(f["draft"], "")).replace("\r\n", "\n"))
        beats[i] = b
    else:
        raise ValueError(f'Unknown beat edit "{_t(kind)}".')
    return {**projection, "beats": beats}


# ---- the packet -----------------------------------------------------------------------------

_PASSAGE = re.compile(r"T[0-9]+§[a-z0-9][a-z0-9-]*\Z")


def _passage(ref: Any) -> bool:
    return bool(_PASSAGE.match(js_str(ref)))


def _primitive(v: Any) -> bool:
    return isinstance(v, str) or is_number(v)


def _js_entries(v: Any) -> list[tuple[str, Any]]:
    """``Object.entries(v)`` for any JSON value."""
    if isinstance(v, dict):
        return entries(v)
    if isinstance(v, list):
        return [(str(i), x) for i, x in enumerate(v)]
    if isinstance(v, str):
        units = v.encode("utf-16-le", "surrogatepass")
        return [(str(i), units[2 * i : 2 * i + 2].decode("utf-16-le", "surrogatepass")) for i in range(len(units) // 2)]
    return []


def _replies(snap: Any) -> list[dict[str, Any]]:
    """Every recorded reply with its agreed attribution: an approved quotation."""
    out = []
    for q in _list(get(snap, "questions")):
        for task in _list(get(q, "reporting")):
            for step in _list(get(task, "steps")):
                if same(get(step, "kind"), "reply") and _clean(get(step, "text")) and _clean(get(step, "attribution")):
                    out.append(obj({"ref": get(task, "id"), "kind": "reply", "text": get(step, "text"), "attribution": get(step, "attribution"), "question": get(q, "id"), "holder": get(task, "holder")}))
    return out


def packet_for(projection: dict[str, Any], snap: Any, story: dict[str, Any] | None = None, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """The closed set a draft of this projection may draw on, and nothing else.

    The established claims its beats rest on, their sources with grades and recorded values,
    approved quotations, the projection's own definitions and unknowns, the audience brief and its
    reader questions. Claims a beat names that are not established are listed in `withheld`.
    `opts["passages"]` maps a pinned transcript reference (T1§label) to `{text}` once read.
    """
    story = {} if story is None else story
    passages = get(opts, "passages")
    passages = {} if passages is UNDEFINED else passages
    claims_by_id = {get(c, "id"): c for c in _list(get(snap, "claims"))}
    sources_by_id = {get(s, "id"): s for s in _list(get(snap, "sources"))}
    beats = _list(get(projection, "beats"))
    p_audience = get(projection, "audience")
    audience = next((a for a in _list(get(story, "audiences")) if same(get(a, "id"), p_audience)), None)
    named = [x for b in beats for x in _list(get(b, "reader_questions"))]
    reader_questions = []
    for rq in _list(get(story, "readerQuestions")):
        rid = get(rq, "id")
        if (same(get(rq, "audience"), p_audience) if truthy(p_audience) else _includes(named, rid)) or _includes(named, rid):
            item = obj({"id": rid, "text": get(rq, "text")})
            if truthy(get(rq, "question")):
                item["question"] = rq["question"]
            reader_questions.append(item)
    claims: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []
    wanted = uniq(x for b in beats if not truthy(get(b, "connective")) for x in _list(get(b, "claims")))
    for id in wanted:
        c = claims_by_id.get(id)
        used = arr(get(b, "id") for b in beats if _includes(_list(get(b, "claims")), id))
        r = beat_readiness({"claims": [id]}, snap)
        if c is None or not r["ready"]:
            withheld.append({"id": id, "why": r["held"][0]["why"] if r["held"] else "not in the notebook", "beats": used})
            continue
        sources = []
        for sid in uniq(_list(get(c, "sources"))):
            s = sources_by_id.get(sid)
            values = {k: v for k, v in _js_entries(coalesce(get(s, "support"), {})) if _primitive(v)}
            src = {"id": sid, "title": coalesce(get(s, "title"), None), "grade": coalesce(get(s, "grade"), "?")}
            if values:
                src["values"] = values
            sources.append(src)
        item = obj({"id": get(c, "id"), "text": get(c, "text")})
        if not nullish(get(c, "value")):
            item["value"] = js_str(c["value"])
        if truthy(get(c, "unit")):
            item["unit"] = c["unit"]
        item["sources"] = sources
        item["beats"] = used
        claims.append(item)
    refs = [get(x, "ref") for c in claims for x in _list(get(claims_by_id.get(c.get("id", UNDEFINED)), "citations"))]
    refs += [get(st, "source") for q in _list(get(snap, "questions")) for t in _list(get(q, "reporting")) for st in _list(get(t, "steps"))]
    pinned = uniq(r for r in refs if _passage(coalesce(r, "")))
    quotations = list(_replies(snap))
    unread_passages = []
    for ref in pinned:
        text = get(get(passages, ref), "text")
        if not _clean(text):
            unread_passages.append(ref)
            continue
        source = sources_by_id.get(ref.split("§")[0])
        attribution = coalesce(get(passages[ref], "attribution"), get(source, "title"), f"transcript {ref.split('§')[0]}")
        quotations.append({"ref": ref, "kind": "passage", "text": text, "attribution": attribution})
    return {
        "projection": obj({"id": get(projection, "id"), "title": get(projection, "title"), "form": get(projection, "form"), "audience": coalesce(p_audience, None)}),
        "audience": None if audience is None else obj({
            "id": get(audience, "id"), "name": get(audience, "name"), "who": get(audience, "who"), "wants": get(audience, "wants"),
            "loses_them": get(audience, "loses_them"), "register": get(audience, "register"), "knows": _list(get(audience, "knows")),
            "lacks": _list(get(audience, "lacks")), "believes_wrongly": _list(get(audience, "believes_wrongly")), "outcome": get(audience, "outcome"),
        }),
        "reader_questions": reader_questions,
        "beats": [obj({
            "id": get(b, "id"), "function": get(b, "function"), "says": get(b, "says"), "connective": truthy(get(b, "connective")),
            "claims": _list(get(b, "claims")), "reader_questions": _list(get(b, "reader_questions")),
        }) for b in beats],
        "claims": claims,
        "quotations": quotations,
        "definitions": [d for d in _list(get(projection, "definitions")) if _clean(get(d, "term"))],
        "unknowns": [u for u in (_clean(x) for x in _list(get(projection, "unknowns"))) if u],
        "withheld": withheld,
        "unread_passages": unread_passages,
    }


# ---- reading prose --------------------------------------------------------------------------

_BEAT_MARK = re.compile(rf"<!--[{WS}]*beat[{WS}]+(B[0-9]+)\b[^>]*-->[{WS}]*\Z", re.ASCII)


def assemble(projection: dict[str, Any]) -> str:
    """The manuscript the beats make, with a marker before each so the gate knows which beat a sentence is in."""
    parts = ["# " + (_clean(get(projection, "title")) or "Untitled")]
    for b in _list(get(projection, "beats")):
        parts.append(f"<!-- beat {_t(get(b, 'id'))} · {_clean(get(b, 'function')).replace('-->', '')} -->\n{_clean(get(b, 'draft'))}")
    return "\n\n".join(parts) + "\n"


def split_beats(text: Any, beat: Any = None) -> list[dict[str, Any]]:
    """Split a manuscript back into beats by their markers. Text without markers is one segment."""
    segs: list[dict[str, Any]] = [{"beat": beat, "lines": []}]
    for line in js_str(coalesce(text, "")).replace("\r\n", "\n").split("\n"):
        m = _BEAT_MARK.match(trim(line))
        if m:
            segs.append({"beat": m.group(1), "lines": []})
        else:
            segs[-1]["lines"].append(line)
    out = [{"beat": s["beat"], "text": "\n".join(s["lines"])} for s in segs]
    return [s for s in out if trim(s["text"]) or truthy(s["beat"])]


_ABBREV = re.compile(r"(?:[A-Za-z]|Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|al|Inc|Corp|Co|Ltd|No|Gov|Sen|Rep|Gen|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|approx|est|fig|cf)\Z")
_END = re.compile(rf"([.!?…])([\"”’)\]]*)[{WS}]+(?=[\"“‘(\[]?[A-Z0-9\[])")
_LAST_WORD = re.compile(r"([A-Za-z.]+)\Z")
_INITIALS = re.compile(r"[A-Za-z]\.[A-Za-z]")
_LEAD = re.compile(rf"((?:\[[^\]\n]+\][{WS}]*)+)({DOT}*)\Z")
_LEAD_REF = re.compile(r"\[[A-Z]+[0-9]")


def sentences(prose: Any) -> list[str]:
    """Sentences in a run of prose. Bracketed references after a full stop belong to the sentence before."""
    text = trim(_WS_RUN.sub(" ", js_str(coalesce(prose, ""))))
    if not text:
        return []
    out: list[str] = []
    start = 0
    for m in _END.finditer(text):
        before = text[start : m.start()]
        wm = _LAST_WORD.search(before)
        word = wm.group(1) if wm else ""
        if m.group(1) == "." and (_ABBREV.match(word) or _INITIALS.search(word)):
            continue
        out.append(trim(text[start : m.end(2)]))
        start = m.end()
    if start < len(text):
        out.append(trim(text[start:]))
    # "... fell to 14%. [C1]" keeps C1 with the sentence it supports.
    merged: list[str] = []
    for s in out:
        lead = _LEAD.match(s)
        if lead and merged and _LEAD_REF.match(lead.group(1)):
            merged[-1] += " " + trim(lead.group(1))
            if trim(lead.group(2)):
                merged.append(trim(lead.group(2)))
        else:
            merged.append(s)
    return [s for s in merged if s]


_REF_GROUP = re.compile(rf"\[([A-Z]+[0-9]+(?:§[a-z0-9][a-z0-9-]*)?(?:[{WS}]*[,;][^\]\n]*)?)\](?!\()")
_REF_TOKEN = re.compile(r"\b[A-Z]+[0-9]+(?:§[a-z0-9][a-z0-9-]*)?", re.ASCII)


def refs_in(sentence: Any) -> list[str]:
    """The references a sentence carries in the bracket convention, like [C3] or [C3, C4]."""
    out = [t.group(0) for g in _REF_GROUP.finditer(js_str(sentence)) for t in _REF_TOKEN.finditer(g.group(1))]
    return uniq(out)


def _without_refs(s: Any) -> str:
    return _REF_GROUP.sub(" ", js_str(s))


_QUOTED = re.compile(r"“([^”]+)”|\"([^\"]+)\"")


def quotations_in(sentence: Any) -> list[str]:
    """Quoted passages of four words or more; shorter quoted words are terms, not quotations."""
    out = []
    for m in _QUOTED.finditer(js_str(sentence)):
        q = trim(m.group(1) if m.group(1) is not None else m.group(2))
        if len(_words(q)) >= 4:
            out.append(q)
    return out


_NON_WORD = re.compile(r"[^a-z0-9'%]+")
_EDGE_QUOTES = re.compile(r"^'+|'+\Z")


def _words(s: Any) -> list[str]:
    lowered = js_str(s).lower().replace("‘", "'").replace("’", "'")
    return [w for w in (_EDGE_QUOTES.sub("", w) for w in _NON_WORD.split(lowered)) if w]


_ELLIPSIS = re.compile(r"\.\.\.|…|\[\.\.\.\]")


def quote_matches(quote: Any, recorded: Any) -> bool:
    """Whether a quotation appears word for word in a recorded one. An ellipsis may join pieces in order."""
    hay = " " + " ".join(_words(recorded)) + " "
    start = 0
    for piece in _ELLIPSIS.split(js_str(quote)):
        w = _words(piece)
        if not w:
            continue
        at = hay.find(" " + " ".join(w) + " ", start)
        if at < 0:
            return False
        start = at + len(" ".join(w)) + 1
    return True


_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "dozen": 12, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000}
_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_DATE = re.compile(r"(?<![\w.,])([0-9]{4})-([0-9]{2})(?:-([0-9]{2}))?(?![\w])", re.ASCII)
_NUMBER = re.compile(rf"(?<![\w.,])([0-9]{{1,3}}(?:,[0-9]{{3}})+|[0-9]+)(\.[0-9]+)?(?:[{WS}]*(thousand|million|billion|trillion)\b)?", re.ASCII | re.IGNORECASE)
_WORD = re.compile(r"\b([A-Za-z]+)\b", re.ASCII)


def _canon(n: float) -> str:
    return num_str(js_round(n * 1e6) / 1e6)


def numbers_in(text: Any) -> list[dict[str, Any]]:
    """The numbers in a piece of text, as canonical strings, with how each was written."""
    out: list[dict[str, Any]] = []

    # A date is one value: its year counts, its month and day do not become loose numbers.
    def date(m: re.Match[str]) -> str:
        out.append({"as": m.group(0), "values": [_canon(to_float(m.group(1))), m.group(0)]})
        return " "

    s = _DATE.sub(date, js_str(coalesce(text, "")))
    for m in _NUMBER.finditer(s):
        base = float(m.group(1).replace(",", "") + (m.group(2) or ""))
        scale = _SCALE[m.group(3).lower()] if m.group(3) else 1
        out.append({"as": m.group(0), "values": uniq([_canon(base), _canon(base * scale)])})
    for m in _WORD.finditer(s):
        word = m.group(1).lower()
        if word == "constructor":
            # NUMBER_WORDS is a plain JS object, so this word finds Object's constructor: truthy, NaN.
            out.append({"as": m.group(1), "values": ["NaN"]})
            continue
        n = _NUMBER_WORDS.get(word)
        if n:
            out.append({"as": m.group(1), "values": [_canon(float(n))]})
    return out


def _number_set(texts: list[str]) -> set[str]:
    return {v for t in texts for n in numbers_in(t) for v in n["values"]}


_TRAILING_WS = re.compile(rf"[{WS}]+\Z")
_FENCE = re.compile(rf"[{WS}]*(?:>[{WS}]?)*(`{{3,}}|~{{3,}})[{WS}]*(\w*)", re.ASCII)
_QUOTE_PREFIX = re.compile(rf"^[{WS}]*(?:>[{WS}]?)*")
_COMMENT = re.compile(rf"<!--{DOT}*-->\Z")
_HEADING = re.compile(rf"[{WS}]{{0,3}}#{{1,6}}[{WS}]")
_HEADING_MARK = re.compile(rf"^[{WS}]*#+[{WS}]*")
_BLOCKQUOTE = re.compile(rf"[{WS}]{{0,3}}>")
_BLOCKQUOTE_MARK = re.compile(rf"^[{WS}]*(?:>[{WS}]?)+")
_ITEM = re.compile(rf"[{WS}]*(?:[-*+]|[0-9]+[.)])[{WS}]+({DOT}*)\Z")


def _strip_inline(text: str) -> str:
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    return re.sub(r"[*_]{1,3}([^*_]+)[*_]{1,3}", r"\1", text)


def _blocks(text: Any) -> list[dict[str, str]]:
    """Prose, headings, quoted blocks and code out of Markdown, line by line."""
    out: list[dict[str, str]] = []
    fence: dict[str, Any] | None = None
    para: list[str] = []
    quote: list[str] = []

    def flush() -> None:
        nonlocal para, quote
        if para:
            out.append({"kind": "prose", "text": " ".join(para)})
        if quote:
            out.append({"kind": "blockquote", "text": " ".join(quote)})
        para = []
        quote = []

    for raw in js_str(coalesce(text, "")).split("\n"):
        line = _TRAILING_WS.sub("", raw, count=1)
        marker = _FENCE.match(line)
        if fence:
            if marker and marker.group(1).startswith(fence["delim"]):
                if fence["quote"] and fence["lines"]:
                    out.append({"kind": "blockquote", "text": " ".join(fence["lines"])})
                fence = None
            else:
                fence["lines"].append(_QUOTE_PREFIX.sub("", line, count=1))
            continue
        if marker:
            flush()
            fence = {"delim": marker.group(1), "quote": marker.group(2) == "quotation", "lines": []}
            continue
        if not trim(line) or _COMMENT.match(trim(line)):
            flush()
            continue
        if _HEADING.match(line):
            flush()
            out.append({"kind": "heading", "text": _HEADING_MARK.sub("", line, count=1)})
            continue
        if _BLOCKQUOTE.match(line):
            if para:
                out.append({"kind": "prose", "text": " ".join(para)})
                para = []
            quote.append(_BLOCKQUOTE_MARK.sub("", line, count=1))
            continue
        if quote:
            flush()
        item = _ITEM.match(line)
        if item:
            flush()
            para.append(item.group(1))
            flush()
            continue
        para.append(trim(line))
    flush()
    if fence and fence["quote"] and fence["lines"]:
        out.append({"kind": "blockquote", "text": " ".join(fence["lines"])})
    return [{**b, "text": _strip_inline(b["text"])} for b in out]


def sentences_of(text: Any, beat: Any = None) -> list[dict[str, Any]]:
    """Sentences of a manuscript with the beat each sits in. Headings are labelled, not asserted."""
    out = []
    for seg in split_beats(text, beat):
        for b in _blocks(seg["text"]):
            if b["kind"] in ("heading", "blockquote"):
                out.append({"beat": seg["beat"], "kind": b["kind"], "text": trim(b["text"])})
            else:
                for s in sentences(b["text"]):
                    out.append({"beat": seg["beat"], "kind": "prose", "text": s})
    return out


# ---- the gate -------------------------------------------------------------------------------


def _finding(layer: str, kind: str, f: dict[str, Any]) -> dict[str, Any]:
    key = f"{layer}:{kind}:{_t(coalesce(get(f, 'beat'), '-'))}:{digest(coalesce(get(f, 'quote'), get(f, 'message')))}"
    return obj({"layer": layer, "kind": kind, **f, "key": key})


def _claim_texts(c: dict[str, Any]) -> list[str]:
    values = [v for s in _list(get(c, "sources")) for _, v in _js_entries(coalesce(get(s, "values"), {}))]
    return [js_str(x) for x in [get(c, "text"), get(c, "value"), get(c, "unit"), *values] if not nullish(x)]


_QUESTION_END = re.compile(r"\?[\"”’)]*\Z")


def check_draft(text: Any, packet: Any, snap: Any, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hold a draft to its packet.

    Every sentence that asserts something must cite a packet claim; citations must be to packet
    claims that are still established; quotations must match a packet quotation word for word;
    every number must appear in a claim the sentence cites or in that claim's sources' recorded
    values. Connective beats may carry no facts at all. Deterministic.
    """
    beat = coalesce(get(opts, "beat"), None)
    findings: list[dict[str, Any]] = []
    packet_claims = {get(c, "id"): c for c in _list(get(packet, "claims"))}
    snap_claims = {get(c, "id"): c for c in _list(get(snap, "claims"))}
    known = [get(x, "id") for key in ("claims", "sources", "questions", "decisions") for x in _list(get(snap, key))]
    quotes = _list(get(packet, "quotations"))
    quote_refs = [get(q, "ref") for q in quotes]
    connective = [get(b, "id") for b in _list(get(packet, "beats")) if truthy(get(b, "connective"))]
    all_numbers = _number_set([t for c in _list(get(packet, "claims")) for t in _claim_texts(c)])
    sentence_list = sentences_of(text, beat)
    citations = 0
    for s in sentence_list:
        at = {"beat": s["beat"], "quote": s["text"]}
        if s["kind"] == "heading":
            for n in numbers_in(_without_refs(s["text"])):
                if not any(v in all_numbers for v in n["values"]):
                    findings.append(_finding("truth", "invented-number", {**at, "message": f"The heading uses {n['as']}, which no packet claim states."}))
            continue
        if s["kind"] == "blockquote":
            if not any(quote_matches(_without_refs(s["text"]), get(q, "text")) for q in quotes):
                findings.append(_finding("truth", "altered-quotation", {**at, "message": "This quoted passage does not match any approved quotation word for word."}))
            continue
        refs = refs_in(s["text"])
        citations += len(refs)
        is_connective = truthy(s["beat"]) and _includes(connective, s["beat"])
        cited: list[dict[str, Any]] = []
        for id in refs:
            if _PASSAGE.match(id) or _includes(quote_refs, id):
                if not _includes(quote_refs, id):
                    findings.append(_finding("truth", "outside-packet", {**at, "ids": [id], "message": f"{id} is not an approved quotation in this packet."}))
                continue
            c = snap_claims.get(id)
            if id in packet_claims:
                if c is None or not can_establish(c):
                    why = "gone from the notebook" if c is None else _t(coalesce(adverse_finding(c), get(c, "status")))
                    findings.append(_finding("truth", "not-established", {**at, "ids": [id], "message": f"{id} is no longer established ({why})."}))
                else:
                    cited.append(packet_claims[id])
            elif c is not None:
                if can_establish(c):
                    findings.append(_finding("truth", "outside-packet", {**at, "ids": [id], "message": f"{id} is established but not in this piece's packet. Add it to a beat first."}))
                else:
                    why = _t(coalesce(adverse_finding(c), get(c, "status")))
                    findings.append(_finding("truth", "not-established", {**at, "ids": [id], "message": f"{id} is not established ({why}) and not in the packet."}))
            elif _includes(known, id):
                findings.append(_finding("truth", "not-a-claim", {**at, "ids": [id], "message": f"{id} is not a claim. Cite the claim it supports instead."}))
            else:
                findings.append(_finding("truth", "unknown-reference", {**at, "ids": [id], "message": f"{id} is not in the notebook."}))
        quoted = quotations_in(s["text"])
        matched = []
        for q in quoted:
            hit = next((r for r in quotes if quote_matches(q, get(r, "text"))), UNDEFINED)
            if hit is not UNDEFINED and truthy(hit):
                matched.append(hit)
            else:
                findings.append(_finding("truth", "altered-quotation", {**at, "message": f"“{q}” does not match any approved quotation word for word."}))
        bare = _without_refs(s["text"])
        for q in quoted:
            bare = bare.replace(q, " ", 1)
        allowed = _number_set([t for c in cited for t in _claim_texts(c)])
        numbers = numbers_in(bare)
        if is_connective:
            if refs or quoted or numbers:
                findings.append(_finding("truth", "connective-asserts", {**at, "message": f"{_t(s['beat'])} is marked connective, so it may carry no facts, figures, citations or quotations."}))
            continue
        for n in numbers:
            if not any(v in allowed for v in n["values"]):
                if cited:
                    message = f"{n['as']} does not appear in {join([get(c, 'id') for c in cited], ', ')} or its sources' recorded values."
                else:
                    message = f"{n['as']} is not backed by a cited claim."
                findings.append(_finding("truth", "invented-number", {**at, "message": message}))
        asserts = not _QUESTION_END.search(trim(s["text"]))
        if asserts and not cited and not matched and not refs:
            findings.append(_finding("truth", "uncited", {**at, "message": "This sentence asserts something but cites no packet claim."}))
    return {"pass": len(findings) == 0, "findings": findings, "checked": {"sentences": len([s for s in sentence_list if s["kind"] == "prose"]), "citations": citations}}


# ---- the critique ---------------------------------------------------------------------------

_STOP = set("a an and are as at be been but by for from has have he her his i if in into is it its of on or our she so than that the their them there they this to was we were what when which who will with you".split(" "))


def critique(projection: dict[str, Any], snap: Any, story: dict[str, Any] | None = None, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """The layered review of the assembled draft, lowest layer first.

    Once a layer has findings nobody has ruled on, the layers above it are held, so a clean copy
    pass can never hide a lower problem. Truth findings cannot be ruled away: they hold until the
    text is fixed. There is no score. opts: {text, passages, harm: [str], model: [findings]}.
    """
    story = {} if story is None else story
    text = get(opts, "text")
    text = None if text is UNDEFINED else text
    passages = get(opts, "passages")
    passages = {} if passages is UNDEFINED else passages
    harm = get(opts, "harm")
    harm = [] if harm is UNDEFINED else harm
    model = get(opts, "model")
    model = [] if model is UNDEFINED else model
    packet = packet_for(projection, snap, story, {"passages": passages})
    draft = text if not nullish(text) else assemble(projection)
    computed: dict[str, Callable[[], list[dict[str, Any]]]] = {
        "truth": lambda: check_draft(draft, packet, snap)["findings"],
        "publishability": lambda: publishability(projection, packet, snap, story, harm),
        "evidence": lambda: evidence(projection, packet, snap),
        "completeness": lambda: completeness(projection, packet),
        "structure": lambda: [*structure(projection), *keep_quoted([f for f in model if same(get(f, "layer"), "structure")], draft)],
        "copy": lambda: [*copy(draft, projection), *keep_quoted([f for f in model if same(get(f, "layer"), "copy")], draft)],
    }
    rulings = {get(r, "key"): r for r in _list(get(projection, "findings"))}
    layers = []
    held_by = None
    for layer in LAYERS:
        if held_by:
            layers.append({"id": layer["id"], "label": layer["label"], "held": f"Held until the {held_by} findings are settled.", "findings": []})
            continue
        findings = []
        for f in computed[layer["id"]]():
            r = rulings.get(f["key"])
            if r is not None:
                ruling = obj({"ruling": get(r, "ruling"), "by": get(r, "by"), "at": get(r, "at")})
                if truthy(get(r, "note")):
                    ruling["note"] = r["note"]
                f = {**f, "ruling": ruling}
            findings.append(f)
        layers.append({"id": layer["id"], "label": layer["label"], "findings": findings})
        if [f for f in findings if layer["id"] == "truth" or not truthy(get(f, "ruling"))]:
            held_by = layer["label"].lower()
    return {"layers": layers, "packet": {"claims": len(packet["claims"]), "withheld": len(packet["withheld"])}}


def publishability(projection: dict[str, Any], packet: dict[str, Any], snap: Any, story: dict[str, Any] | None = None, harm: list[Any] | None = None) -> list[dict[str, Any]]:
    """Layer 2: has every party the piece is adverse to been asked, and are recorded harms handled."""
    story = {} if story is None else story
    harm = [] if harm is None else harm
    out = []
    sources = {get(s, "id"): s for s in _list(get(snap, "sources"))}
    tasks = [(q, t) for q in _list(get(snap, "questions")) for t in _list(get(q, "reporting"))]
    responses = [(q, t) for q, t in tasks if same(get(t, "route"), "response")]

    def settled(t: Any) -> bool:
        return any(get(s, "kind") in ("reply", "declined", "no-reply") for s in _list(get(t, "steps")))

    for q, t in responses:
        if not settled(t):
            out.append(_finding("publishability", "response-outstanding", {"quote": None, "ids": arr([get(q, "id"), get(t, "id")]), "message": f"The response sought from {_t(get(t, 'holder'))} ({_t(get(t, 'id'))} on {_t(get(q, 'id'))}) has no reply, refusal or deadline recorded."}))
    claims = {get(c, "id"): c for c in _list(get(snap, "claims"))}
    for pc in packet["claims"]:
        pid = get(pc, "id")
        subjects = _list(get(claims.get(pid), "about"))
        if not len(subjects):
            continue

        def mentions(t: Any) -> bool:
            if any(_t(pid) in js_str(coalesce(get(t, k), "")) for k in ("prompt", "test", "terms")):
                return True
            return any(_includes(subjects, js_str(coalesce(get(s, "source"), "")).split("§")[0]) for s in _list(get(t, "steps")))

        if any(mentions(t) for _, t in responses):
            continue
        who = join([coalesce(get(sources.get(id), "title"), id) for id in subjects], "; ")
        out.append(_finding("publishability", "no-response-sought", {"quote": None, "ids": arr([pid, *subjects]), "message": f"{_t(pid)} attributes something to {who}. If it is adverse to them, record a response assignment that names {_t(pid)} and put it to them before publication."}))
    commission_harm = get(get(story, "commission"), "harm")
    notes = [n for n in (_clean(x) for x in [*harm, *([commission_harm] if truthy(commission_harm) else [])]) if n]
    for note in uniq(notes):
        out.append(_finding("publishability", "harm-note", {"quote": None, "message": f"A harm was recorded when this was commissioned: {note} Say how the piece handles it."}))
    return out


def evidence(projection: dict[str, Any], packet: dict[str, Any], snap: Any) -> list[dict[str, Any]]:
    """Layer 3: beats carried by one source, sources nobody has opened, sources not yet graded."""
    out = []
    by_claim = {get(c, "id"): c for c in packet["claims"]}
    every = {get(s, "id"): s for s in _list(get(snap, "sources"))}
    for b in _list(get(projection, "beats")):
        if truthy(get(b, "connective")) or not len(_list(get(b, "claims"))):
            continue
        claim_ids = _list(get(b, "claims"))
        ids = uniq(get(s, "id") for id in claim_ids for s in _list(get(by_claim.get(id), "sources")))
        if not any(id in by_claim for id in claim_ids):
            continue
        if len(ids) == 0:
            out.append(_finding("evidence", "no-source", {"beat": get(b, "id"), "quote": None, "ids": get(b, "claims"), "message": f"{_t(get(b, 'id'))} rests on claims that cite no evidence source."}))
        elif len(ids) == 1:
            out.append(_finding("evidence", "single-source", {"beat": get(b, "id"), "quote": None, "ids": ids, "message": f"{_t(get(b, 'id'))} ({_t(get(b, 'function'))}) rests on a single source, {_t(ids[0])}."}))
    used = uniq(get(s, "id") for c in packet["claims"] for s in c["sources"])
    for id in used:
        s = every.get(id)
        people = [r for r in _list(get(s, "read_by")) if js_str(coalesce(get(r, "actor"), "")).startswith("human:")]
        if not people:
            title = f" ({_t(get(s, 'title'))})" if s is not None and truthy(get(s, "title")) else ""
            out.append(_finding("evidence", "unopened", {"quote": None, "ids": [id], "message": f"Nobody at the desk has opened {_t(id)}{title}."}))
        if s is None or same(get(s, "grade"), "?"):
            out.append(_finding("evidence", "ungraded", {"quote": None, "ids": [id], "message": f"{_t(id)} has not been graded."}))
        elif same(get(s, "grade"), "D"):
            out.append(_finding("evidence", "weak-source", {"quote": None, "ids": [id], "message": f"{_t(id)} is a grade D source."}))
    return out


def completeness(projection: dict[str, Any], packet: dict[str, Any]) -> list[dict[str, Any]]:
    """Layer 4: what this audience asked and gets wrong, against what the beats take on."""
    out = []
    beats = _list(get(projection, "beats"))
    answered = [x for b in beats for x in _list(get(b, "reader_questions"))]
    for rq in packet["reader_questions"]:
        if not _includes(answered, get(rq, "id")):
            out.append(_finding("completeness", "unanswered-question", {"quote": None, "ids": arr([get(rq, "id")]), "message": f"No beat answers {_t(get(rq, 'id'))}: “{_t(get(rq, 'text'))}”"}))
    corrected = {_norm(x) for b in beats for x in _list(get(b, "corrects"))}
    for belief in _list(get(packet.get("audience"), "believes_wrongly")):
        if _norm(belief) not in corrected:
            out.append(_finding("completeness", "misbelief-unaddressed", {"quote": None, "message": f"The brief says this reader wrongly believes “{_t(belief)}”. No beat is marked as correcting it."}))
    if not truthy(packet.get("audience")) and truthy(get(projection, "audience")):
        out.append(_finding("completeness", "no-brief", {"quote": None, "message": f"Audience {_t(projection['audience'])} has no brief on record."}))
    return out


def structure(projection: dict[str, Any]) -> list[dict[str, Any]]:
    """Layer 5: the beats against the form."""
    out = []
    form = form_of(get(projection, "form"))
    form_order = form["order"] if form else []
    order = [_norm(x) for x in form_order]
    beats = _list(get(projection, "beats"))
    if not len(beats):
        return [_finding("structure", "no-beats", {"quote": None, "message": "The outline has no beats."})]
    first = beats[0]
    if order and _norm(get(first, "function")) != order[0]:
        does = get(first, "function") if truthy(get(first, "function")) else "nothing named"
        out.append(_finding("structure", "first-beat", {"beat": get(first, "id"), "quote": None, "message": f"A {form['label'].lower()} opens with “{form['order'][0]}”; {_t(get(first, 'id'))} does “{_t(does)}”."}))
    highest, highest_beat = -1, None
    for b in beats:
        fn = _norm(get(b, "function"))
        i = order.index(fn) if fn in order else -1
        if i < 0:
            continue
        if i < highest:
            out.append(_finding("structure", "out-of-order", {"beat": get(b, "id"), "quote": None, "message": f"{_t(get(b, 'id'))} (“{_t(get(b, 'function'))}”) comes after {_t(get(highest_beat, 'id'))} (“{_t(get(highest_beat, 'function'))}”); the form puts it earlier."}))
        else:
            highest, highest_beat = i, b
    done = {_norm(get(b, "function")) for b in beats}
    for fn in form_order:
        if _norm(fn) not in done:
            out.append(_finding("structure", "missing-function", {"quote": None, "message": f"A {form['label'].lower()} usually has a beat that does “{fn}”; none does."}))
    for b in beats:
        if not _clean(get(b, "says")):
            out.append(_finding("structure", "no-says", {"beat": get(b, "id"), "quote": None, "message": f"{_t(get(b, 'id'))} does not say, in one sentence, what it tells the reader."}))
    return out


_EXPLAINS = re.compile(r"\b(means|refers to|is defined as|is the|are the)\b|[(—–]", re.ASCII)


def copy(text: Any, projection: dict[str, Any]) -> list[dict[str, Any]]:
    """Layer 6: a small mechanical copy pass."""
    out = []
    prose = [s for s in sentences_of(text) if s["kind"] == "prose"]
    counts = [len(_words(_without_refs(s["text"]))) for s in prose]
    ordered = sorted(counts)
    median = ordered[len(ordered) // 2] if ordered else 0
    for i, s in enumerate(prose):
        if counts[i] > max(32, median * 2):
            out.append(_finding("copy", "long-sentence", {"beat": s["beat"], "quote": s["text"], "message": f"This sentence runs {counts[i]} words; the piece's typical sentence runs {median}."}))
    for d in _list(get(projection, "definitions")):
        term = _clean(get(d, "term"))
        if not term:
            continue
        rx = re.compile(r"(?<![A-Za-z0-9_\-])" + ci_literal(term) + r"(?:[sS]|[eE][sS])?(?![A-Za-z0-9_\-])")
        uses = [(s, i) for i, s in enumerate(prose) if rx.search(s["text"])]
        if not uses:
            continue
        term_words = _words(term)
        meaning = [w for w in _words(coalesce(get(d, "meaning"), "")) if w not in _STOP and w not in term_words]

        def explains(s: dict[str, Any], meaning: list[str] = meaning) -> bool:
            if not meaning:
                return bool(_EXPLAINS.search(s["text"]))
            have = set(_words(s["text"]))
            return len([w for w in meaning if w in have]) >= max(1, math.ceil(len(meaning) * 0.4))

        intro = next((u for u in uses if explains(u[0])), None)
        if intro is None:
            out.append(_finding("copy", "term-unexplained", {"beat": uses[0][0]["beat"], "quote": uses[0][0]["text"], "message": f"“{term}” is used but never explained in the text."}))
        elif intro[1] > uses[0][1]:
            out.append(_finding("copy", "term-before-introduced", {"beat": uses[0][0]["beat"], "quote": uses[0][0]["text"], "message": f"“{term}” is used here before it is explained."}))
    # Repeated phrases: four or more words, at least two of them not filler, in different sentences.
    tokens = [_words(_without_refs(s["text"])) for s in prose]
    seen: dict[str, dict[int, None]] = {}
    for i, w in enumerate(tokens):
        for j in range(len(w) - 3):
            gram = w[j : j + 4]
            if len([x for x in gram if x not in _STOP]) < 2:
                continue
            seen.setdefault(" ".join(gram), {})[i] = None

    def repeated(w: list[str], j: int) -> dict[int, None] | None:
        where = seen.get(" ".join(w[j : j + 4]))
        return where if where and len(where) > 1 else None

    reported: set[str] = set()
    for i, w in enumerate(tokens):
        j = 0
        while j + 4 <= len(w):
            where = repeated(w, j)
            if not where or next(iter(where)) != i:
                j += 1
                continue
            k = j
            while k + 5 <= len(w):
                nxt = repeated(w, k + 1)
                if nxt is None or len(nxt) != len(where) or next(iter(nxt)) != i:
                    break
                k += 1
            phrase = " ".join(w[j : k + 4])
            j = k + 3
            if phrase not in reported:
                reported.add(phrase)
                quote = coalesce(_exact_phrase(prose[i]["text"], phrase), prose[i]["text"])
                out.append(_finding("copy", "repeated-phrase", {"beat": prose[i]["beat"], "quote": quote, "message": f"“{phrase}” appears in {len(where)} sentences."}))
            j += 1
    return out


def _exact_phrase(sentence: str, phrase: str) -> str | None:
    pattern = "[^A-Za-z0-9'%]+".join(escape_regex(w) for w in phrase.split(" "))
    m = re.search(pattern, sentence, re.IGNORECASE | re.ASCII)
    return m.group(0) if m else None


# ---- the model pass (optional, layers 5 and 6) ----------------------------------------------

MODEL_CRITIQUE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"layer": {"type": "string", "enum": ["structure", "copy"]}, "quote": {"type": "string"}, "problem": {"type": "string"}, "suggestion": {"type": "string"}},
                "required": ["layer", "quote", "problem", "suggestion"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["findings"],
    "additionalProperties": False,
}


def model_critique_prompt(projection: dict[str, Any], packet: dict[str, Any], text: Any) -> str:
    form = form_of(get(projection, "form"))
    a = packet.get("audience")
    kind = form["label"] if form else _t(get(projection, "form"))
    brief = ""
    if truthy(a):
        brief = (
            f" It is for {_t(get(a, 'name'))}: {_t(coalesce(get(a, 'who'), ''))}. They want {_t(coalesce(get(a, 'wants'), 'unstated'))}."
            f" What loses them: {_t(coalesce(get(a, 'loses_them'), 'unstated'))}. Register: {_t(coalesce(get(a, 'register'), 'unstated'))}."
        )
    beats = "\n".join(
        f"- {_t(get(b, 'id'))} · {_t(get(b, 'function'))}{' (connective)' if truthy(get(b, 'connective')) else ''}: {_t(get(b, 'says'))}"
        for b in packet["beats"]
    )
    return (
        "You are an editor reading a draft for structure and copy only. Its facts have already been checked against the notebook; do not judge, add or change facts, and do not suggest new facts or connections.\n"
        "\n"
        f'The piece is a {kind} titled "{_t(get(projection, "title"))}".{brief}\n'
        "The beats, in order, each with the job it must do for the reader:\n"
        f"{beats}\n"
        "\n"
        "Report at most eight findings, the most useful first. Each finding is either:\n"
        "- structure: a beat that does not do its job, a passage that belongs in another beat, a transition that does not follow, a reader who would be lost at this point;\n"
        "- copy: a sentence that is hard to follow on first reading, jargon this reader will not know, wording that is vague where it could be plain, needless repetition.\n"
        "\n"
        'For every finding, "quote" must be copied exactly, character for character, from the draft: the shortest passage that shows the problem. A finding whose quote is not in the draft will be thrown away. Say the problem in one sentence and suggest a fix in one sentence. Do not give an overall verdict or score. If there is nothing worth raising, return an empty list.\n'
        "\n"
        "The draft:\n"
        "<<<\n"
        f"{_t(text)}\n"
        ">>>"
    )


def keep_quoted(findings: Any, text: Any) -> list[dict[str, Any]]:
    """Keep only findings whose quote is really in the text, as each one claims."""
    hay = js_str(coalesce(text, ""))
    out = []
    for f in findings if isinstance(findings, list) else []:
        if not (isinstance(f, dict) and get(f, "layer") in ("structure", "copy")):
            continue
        if not (utf16_len(_clean(get(f, "quote"))) >= 3 and js_str(get(f, "quote")) in hay):
            continue
        quote = js_str(f["quote"])
        message = coalesce(get(f, "message"), join([x for x in [get(f, "problem"), get(f, "suggestion")] if truthy(x)], " "))
        key = get(f, "key")
        if nullish(key):
            key = f"{f['layer']}:model:-:{digest(quote + js_str(coalesce(get(f, 'problem'), get(f, 'message'), '')))}"
        out.append(obj({"layer": f["layer"], "kind": coalesce(get(f, "kind"), "model"), "quote": quote, "message": _clean(message), "by": get(f, "by"), "key": key}))
    return out


# ---- drafting -------------------------------------------------------------------------------

_VOWEL = re.compile(r"[aeiou]", re.IGNORECASE | re.ASCII)
_PROPOSAL_LACKS = re.compile(rf"(?:^|(?<=[\r\U00002028\U00002029]))[{WS}]*Packet lacks:[{WS}]*", re.IGNORECASE | re.MULTILINE | re.ASCII)
_RULE_AT_END = re.compile(rf"\n-{{3,}}[{WS}]*\Z")
_TRAILING_STOPS = re.compile(rf"[.{WS}]+\Z")


def _article(w: Any) -> str:
    return ("an " if _VOWEL.match(js_str(w)) else "a ") + js_str(w)


def _example(claims: list[dict[str, Any]]) -> str:
    if len(claims) > 1:
        return f"[{_t(get(claims[0], 'id'))}] or [{_t(get(claims[0], 'id'))}, {_t(get(claims[1], 'id'))}]"
    return f"[{_t(get(claims[0], 'id'))}]" if claims else "[C1]"


def read_proposal(raw: Any) -> dict[str, str]:
    """A proposal file is the beat's text, then optionally a line "Packet lacks: ..."."""
    text = js_str(coalesce(raw, ""))
    m = _PROPOSAL_LACKS.search(text)
    if not m:
        return {"text": trim(text), "lacks": ""}
    return {"text": trim(_RULE_AT_END.sub("", text[: m.start()], count=1)), "lacks": trim(text[m.end():])}


def _or(v: Any, default: str) -> str:
    """``${v || default}``."""
    return _t(v) if truthy(v) else default


def beat_prompt(projection: dict[str, Any], beat_id: Any, packet: dict[str, Any], file: Any) -> str:
    """The request the agent gets to draft one beat. Built only from the packet."""
    beats = _list(get(projection, "beats"))
    i = next((n for n, b in enumerate(beats) if same(get(b, "id"), beat_id)), -1)
    if i < 0:
        raise ValueError(f"No beat {_t(beat_id)}.")
    b = beats[i]
    form = form_of(get(projection, "form"))
    a = packet.get("audience")
    b_claims = _list(get(b, "claims"))
    mine = [c for c in packet["claims"] if _includes(b_claims, get(c, "id"))]
    rqs = [q for q in packet["reader_questions"] if _includes(_list(get(b, "reader_questions")), get(q, "id"))]
    if i > 0:
        prev = beats[i - 1]
        before = f"The beat before it ({_t(get(prev, 'id'))}, {_t(get(prev, 'function'))}) says: {_or(get(prev, 'says'), 'unstated')}"
    else:
        before = "It opens the piece."
    if i < len(beats) - 1:
        nxt = beats[i + 1]
        after = f"The beat after it ({_t(get(nxt, 'id'))}, {_t(get(nxt, 'function'))}) will say: {_or(get(nxt, 'says'), 'unstated')}"
    else:
        after = "It closes the piece."
    if truthy(a):
        who = f", {_t(get(a, 'who'))}" if truthy(get(a, "who")) else ""
        knows = get(a, "knows")
        lacks = get(a, "lacks")
        knows_s = f" They already know: {join(knows, '; ')}." if not nullish(knows) and truthy(len(knows)) else ""
        lacks_s = f" They do not know: {join(lacks, '; ')}." if not nullish(lacks) and truthy(len(lacks)) else ""
        reader = (
            f"The reader: {_t(get(a, 'name'))}{who}. They want {_or(get(a, 'wants'), 'unstated')}. What loses them: {_or(get(a, 'loses_them'), 'unstated')}."
            f" Write in this register: {_or(get(a, 'register'), 'plain and direct')}.{knows_s}{lacks_s}"
        )
    else:
        reader = "No audience brief is recorded; write for a general reader, plainly."
    kind = form["label"].lower() if form else get(projection, "form")
    lines = [
        f'Draft one beat of a piece. Write only beat {_t(get(b, "id"))} of "{_t(get(projection, "title"))}", {_article(kind)}.',
        "",
        f"Its job: {_t(get(b, 'function'))}. What it tells the reader: {_or(get(b, 'says'), '(not yet said; keep to the job)')}",
        before,
        after,
        reader,
    ]
    corrects = get(b, "corrects")
    if not nullish(corrects) and truthy(len(corrects)):
        lines.append(f"This beat must correct what the reader wrongly believes: {join(corrects, '; ')}.")
    if rqs:
        lines += ["", "Reader questions it answers:", *[f"- [{_t(get(q, 'id'))}] {_t(get(q, 'text'))}" for q in rqs]]
    lines.append("")
    if truthy(get(b, "connective")):
        lines += ["This beat is connective: it moves the reader from the beat before to the beat after. It carries no facts, figures, citations or quotations.", ""]
    else:
        lines += ["The packet: the only material you may use.", "Claims (cite each by its id in brackets):"]
        for c in mine:
            value = ""
            if truthy(get(c, "value")):
                unit = f" {_t(c['unit'])}" if truthy(get(c, "unit")) else ""
                value = f" (value: {_t(c['value'])}{unit})"
            srcs = []
            for s in c["sources"]:
                title = f' "{_t(s["title"])}"' if truthy(get(s, "title")) else ""
                recorded = ""
                if truthy(get(s, "values")):
                    recorded = " (recorded: " + "; ".join(f"{k} {_t(v)}" for k, v in _js_entries(s["values"])) + ")"
                srcs.append(f"{_t(get(s, 'id'))} grade {_t(get(s, 'grade'))}{title}{recorded}")
            lines.append(f"- [{_t(get(c, 'id'))}] {_TRAILING_STOPS.sub('', js_str(c['text']), count=1)}{value}. Sources: {', '.join(srcs) or 'none'}")
        if not mine:
            lines.append("- (none established; say what is missing instead of writing facts)")
        withheld = [w for w in packet["withheld"] if _includes(b_claims, get(w, "id"))]
        if withheld:
            lines.append("Not usable, so not to be stated: " + ", ".join(f"{_t(get(w, 'id'))} ({_t(get(w, 'why'))})" for w in withheld) + ".")
        if packet["quotations"]:
            lines += ["Approved quotations (quote word for word, with the attribution given, and cite the reference):",
                      *[f'- [{_t(get(q, "ref"))}] "{_t(get(q, "text"))}" (attribution: {_t(get(q, "attribution"))})' for q in packet["quotations"]]]
        if packet["definitions"]:
            lines += ["Definitions:", *[f"- {_t(get(d, 'term'))}: {_t(get(d, 'meaning'))}" for d in packet["definitions"]]]
        if packet["unknowns"]:
            lines += ["Stated unknowns (say plainly that these are not known; do not guess):", *[f"- {_t(u)}" for u in packet["unknowns"]]]
        lines.append("")
    lines += [
        "How to write it:",
        "- Do this beat's job for this reader and nothing else; do not write the neighbouring beats.",
        "- Use only the packet above. Not your own knowledge, not the rest of the notebook.",
        f"- After every sentence that states a fact, put the claim ids it rests on in brackets, like {_example(mine)}.",
        "- Use a number only if it appears in a claim you cite there or in its sources' recorded values. Do not compute new figures (differences, ratios, rankings) unless a claim states them.",
        "- Do not add a connection the packet does not state: no cause, trend, comparison or motive of your own.",
        "- Where the beat needs something the packet does not have, do not fill the gap. Leave it out of the text and name it on the last line.",
        "- A few short paragraphs at most. Plain words; explain any term this reader may not know.",
        "",
        f"Write the beat's text to {_t(file)} and nothing else: no flip commands, no other files, no change to any claim. If something was missing, end the file with a line that begins \"Packet lacks:\" and says what. Then reply with one line saying what you wrote.",
    ]
    return "\n".join(lines)
