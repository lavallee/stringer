""""Where things stand": a short synopsis of an inquiry for the person running it. The agent
writes the sentences; the notebook decides what they are allowed to say. A sentence may be
filed under "established" only if every claim it rests on is banked, so the synopsis cannot
promote a lead to a finding however confident the prose is.

``basis`` hashes the same JSON the first version hashed, so a
synopsis written by either is recognised as current by the other.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Awaitable, Callable
from typing import Any

from .flip import describe
from .logic.claim_review import adverse_finding, can_establish
from .logic.standing_evidence import standing_evidence
from .store import dumps_js, js_string, now_iso

ASIDE = ["false-positive", "retracted", "superseded"]

Ask = Callable[[str, dict[str, Any]], Awaitable[str]]

# --- JavaScript's string rules, for the prompt text -------------------------------------------

_WS = "\t\n\v\f\r    -     　﻿"
_TRIM = re.compile(f"^[{_WS}]+|[{_WS}]+$")
_MISSING = object()


def _trim(s: str) -> str:
    return _TRIM.sub("", s)


def _s(v: Any) -> str:
    """``String(v)`` for a parsed JSON value (``_MISSING`` is ``undefined``)."""
    return "undefined" if v is _MISSING else js_string(v)


def _g(d: Any, key: str) -> Any:
    """``d.key`` / ``d?.key``: ``_MISSING`` for a key that is not there."""
    return d.get(key, _MISSING) if isinstance(d, dict) else _MISSING


def _nn(v: Any, default: Any) -> Any:
    """``v ?? default``."""
    return default if v is None or v is _MISSING else v


def _truthy(v: Any) -> bool:
    if v is None or v is _MISSING or v is False:
        return False
    if isinstance(v, (int, float)):
        return v != 0 and not (isinstance(v, float) and math.isnan(v))
    if isinstance(v, str):
        return v != ""
    return True  # every array and object is truthy, empty or not


def _clip(s: Any, n: int) -> str:
    text = _s(_nn(s, ""))
    return text[:n] + "…" if len(text) > n else text


def _join(xs: Any, sep: str) -> str:
    return sep.join("" if x is None or x is _MISSING else _s(x) for x in (xs if isinstance(xs, list) else []))


def _js(v: Any) -> Any:
    """A value about to be hashed: ``undefined`` becomes ``null`` (it only ever sits in arrays)."""
    return None if v is _MISSING else v


# --- the synopsis's basis and what waits on the reporter ------------------------------------------

def basis(snap: dict[str, Any], legacy: bool = False) -> str:
    """What the synopsis depends on. Unchanged basis, unchanged synopsis."""
    answers = snap.get("answers") or {}

    def answer(q: dict[str, Any]) -> Any:
        return answers.get(q.get("id"), _MISSING) if isinstance(answers, dict) else _MISSING

    def row(d: dict[str, Any], keys: list[str]) -> list[Any]:
        return [_js(_g(d, k)) for k in keys]

    parts = [
        [row(q, ["id", "status", "text", "evidence", "reopen_when"])
         + ([_js(answer(q))] if legacy else [_js(_g(q, "reporting")), _js(_nn(_g(q, "answer"), answer(q)))])
         for q in snap["questions"]],
        [row(c, ["id", "status", "text", "sources", "about", "citations", "notes", "load_bearing", "rivals", "tests",
                 "stances", "verified", "exposure"]) + ([] if legacy else row(c, ["corroboration", "derives_from"]))
         for c in snap["claims"]],
        [row(s, ["id", "grade", "title", "independence", "support"]) + ([] if legacy else row(s, ["notes"]))
         + [_js(_g(_g(s, "custody"), "sha256"))]
         for s in snap["sources"]],
        [row(p, ["text", "reason"]) for p in snap["passed"]],
        [row(g, ["id", "text"]) for g in snap["guidance"]],
        _js(_g(snap["notebook"], "title")), _js(_g(snap["notebook"], "kind")),
    ]
    return hashlib.sha256(dumps_js(parts).encode()).hexdigest()[:16]


def needs_you(snap: dict[str, Any]) -> list[dict[str, Any]]:
    """What is waiting on the reporter. Counted, never composed.

    ``snap`` carries ``opened``: the sources this person has opened. The standards replace this
    list; it is computed here and nowhere else."""
    opened = snap.get("opened") or {}
    claims, sources, leads = snap["claims"], snap["sources"], snap.get("leads") or []
    in_play = [c for c in claims if c.get("status") != "verified" and c.get("status") not in ASIDE]
    ungraded = [s for s in sources if s.get("grade") == "?"]
    challenged = [c for c in claims if c.get("status") == "verified" and adverse_finding(c)]
    banked_unread = [c for c in claims if can_establish(c) and any(not _truthy(opened.get(i)) for i in (c.get("sources") or []))]
    out: list[dict[str, Any]] = []
    if challenged:
        n = len(challenged)
        out.append({"text": f"{n} verified {'claim has' if n == 1 else 'claims have'} a contrary test result",
                    "refs": [c["id"] for c in challenged], "go": "claims"})
    if in_play:
        n = len(in_play)
        out.append({"text": f"{n} claim{'s' if n > 1 else ''} waiting for your ruling", "refs": [c["id"] for c in in_play], "go": "claims"})
    if ungraded:
        n = len(ungraded)
        out.append({"text": f"{n} captured source{'s' if n > 1 else ''} nobody has graded", "refs": [s["id"] for s in ungraded[:8]],
                    "go": "ungraded"})
    if leads:
        n = len(leads)
        out.append({"text": f"{n} lead{'s' if n > 1 else ''} to capture or rule out", "refs": [], "go": "leads"})
    if banked_unread:
        n = len(banked_unread)
        out.append({"text": f"{n} banked claim{'s rest' if n > 1 else ' rests'} on sources you have not opened",
                    "refs": [c["id"] for c in banked_unread], "go": "claims"})
    return out


# --- the agent's material and instructions --------------------------------------------------------

def _claim_state(c: dict[str, Any]) -> str:
    if adverse_finding(c):
        return f"CHALLENGED ({_s(_g(c, 'exposure'))}, recorded status {_s(_g(c, 'status'))})"
    if c.get("status") == "verified":
        return "BANKED"
    if c.get("status") in ASIDE:
        return f"SET ASIDE ({_s(_g(c, 'status'))})"
    return f"IN PLAY ({_s(_g(c, 'status'))})"


def facts(snap: dict[str, Any]) -> str:
    """The notebook, compactly, as the agent's only material."""
    src = {s.get("id"): s for s in snap["sources"]}
    nb = snap["notebook"]
    answers = snap.get("answers") or {}
    lines = [f"Inquiry: {_s(_g(nb, 'title'))} ({_s(_g(nb, 'kind'))})", "", "Questions:"]
    for q in snap["questions"]:
        lines.append(f"  [{_s(_g(q, 'id'))}] {_s(_g(q, 'status'))}: {_s(_g(q, 'text'))}")
        recorded = answers.get(q.get("id")) if isinstance(answers, dict) else None
        if _truthy(recorded):
            lines.append(f"      recorded answer: {_clip(recorded, 900)}")
        for note in (_nn(_g(q, "evidence"), []))[-4:]:
            zero = _g(note, "zero_yield")
            scope = f"empty probe ({_s(zero)})" if _truthy(zero) else _s(_nn(_g(note, "answers"), "scope unspecified"))
            cited = _join(_g(note, "sources"), ", ") or "no sources cited"
            lines.append(f"      {_s(_g(note, 'date'))} · {scope}: {_clip(_g(note, 'text'), 260)} ({cited})")
        for trigger in (_nn(_g(q, "reopen_when"), []))[:3]:
            lines.append(f"      reopen when: {_clip(trigger, 200)}")
    if not snap["questions"]:
        lines.append("  (none)")
    lines += ["", "Claims (BANKED is the recorded verification ruling; anything else is not established):"]
    for c in snap["claims"]:
        witnesses = ", ".join(f"{_s(i)} grade {_s(_nn(_g(src.get(i), 'grade'), '?'))}" for i in (c.get("sources") or []))
        subjects = _join(_nn(_g(c, "about"), []), ", ")
        cites = "; ".join(x for x in [witnesses and f"support: {witnesses}", subjects and f"subject of claim: {subjects}"] if x) or "no citation"
        caveat = f"\n      caveat: {_clip(c.get('notes'), 240)}" if _truthy(_g(c, "notes")) else ""
        bearing = ", load-bearing" if _truthy(_g(c, "load_bearing")) else ""
        lines.append(f"  [{_s(_g(c, 'id'))}] {_claim_state(c)}{bearing}: {_clip(_g(c, 'text'), 400)} ({cites}){caveat}")
    if not snap["claims"]:
        lines.append("  (none yet)")
    sources = snap["sources"]
    held = len([s for s in sources if isinstance(s.get("custody"), dict) and _truthy(s["custody"].get("sha256"))])
    ungraded = len([s for s in sources if s.get("grade") == "?"])
    lines += ["", f"Sources: {len(sources)} recorded; {held} with held copies, {ungraded} not graded."]
    for s in sources[-25:]:
        lines.append(f"  [{_s(_g(s, 'id'))}] grade {_s(_g(s, 'grade'))}: {_clip(_g(s, 'title'), 110)} "
                     f"({_s(_nn(_g(s, 'independence'), 'independence unrecorded'))})")
        authority = _g(_g(s, "support"), "record_authority")
        if _truthy(authority):
            lines.append(f"      Authority for: {_clip(_g(authority, 'scope'), 250)}. Limit: {_clip(_g(authority, 'limit'), 250)}")
        if _truthy(_g(s, "notes")):
            lines.append("      Source caveat: " + _clip(s["notes"], 240))
    if snap["passed"]:
        lines += ["", "Ruled out:", *(f"  {_clip(_g(p, 'text'), 120)}: {_clip(_g(p, 'reason'), 160)}" for p in snap["passed"][-8:])]
    if snap["guidance"]:
        lines += ["", "The reporter's directives:", *(f"  [{_s(_g(g, 'id'))}] {_s(_g(g, 'text'))}" for g in snap["guidance"])]
    recent = []
    for e in (snap.get("events") or [])[-25:]:
        d = describe(e)
        who = re.sub(r"^(human|agent):", "", _s(_g(e, "actor")))
        recent.append(f"  {_s(_g(e, 'ts'))[:16]} {who}: {d['verb']} {_s(_nn(_g(e, 'id'), ''))} {_clip(d.get('text'), 140)}")
    if recent:
        lines += ["", "Most recent activity:", *recent]
    return "\n".join(lines)


def prompt(snap: dict[str, Any]) -> str:
    return f"""You are writing the "where things stand" note at the top of a reporter's research workbench. The reporter is the editor of this inquiry and reads this note to know, in half a minute, what has been established, what is still only claimed, what is unknown, and what should happen next. Write for a busy, sceptical journalist: plain sentences, concrete numbers and names, no hedging filler, no jargon about the tooling.

Use only what is in the notebook below. Do not add facts, and do not run commands.

Rules:
- "established" items rest only on claims marked BANKED. Give the claim ids each one rests on.
- "in_play" items are things asserted but not banked: say what is still needed (a second source, a primary document, a ruling).
- "unknown" items are what the inquiry has not found or cannot yet say, including open questions nobody has worked.
- "headline" is one sentence saying where the inquiry stands as a whole, as you would tell an editor in a corridor. If nothing is banked, say so plainly rather than describing activity.
- "next" is the single most useful next move, one sentence.
- Keep every item to one or two sentences. Fewer, better items: at most four per list. Empty lists are fine.

Notebook:
{facts(snap)}"""


_ITEMS = {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "refs": {"type": "array", "items": {"type": "string"}}},
                                      "required": ["text", "refs"], "additionalProperties": False}}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"headline": {"type": "string"}, "established": _ITEMS, "in_play": _ITEMS, "unknown": _ITEMS, "next": {"type": "string"}},
    "required": ["headline", "established", "in_play", "unknown", "next"],
    "additionalProperties": False,
}
schema = SCHEMA


def validate(raw: Any, snap: dict[str, Any]) -> dict[str, Any]:
    """Hold the agent's draft to the notebook. Unknown ids are dropped; an "established" item
    that cites nothing banked, or anything not banked, is moved to "in play" and marked."""
    if not isinstance(raw, dict):
        raise TypeError("The agent's synopsis is not an object.")
    known = {x.get("id") for x in [*snap["claims"], *snap["sources"], *snap["questions"], *(snap.get("decisions") or [])]}
    banked = {c.get("id") for c in snap["claims"] if can_establish(c)}
    is_claim = {c.get("id") for c in snap["claims"]}

    def tidy(items: Any) -> list[dict[str, Any]]:
        kept = [item for item in (items if isinstance(items, list) else []) if _trim(_s(_nn(_g(item, "text"), "")))][:4]
        out = []
        for item in kept:
            refs = item.get("refs") if isinstance(item.get("refs"), list) else []
            out.append({"text": _trim(_s(item["text"])), "refs": list(dict.fromkeys(re.sub(r"[\[\]]", "", _s(r)) for r in refs))})
        return out

    def resolved(item: dict[str, Any]) -> dict[str, Any]:
        return {**item, "refs": [r for r in item["refs"] if r in known]}

    established: list[dict[str, Any]] = []
    demoted: list[dict[str, Any]] = []
    for item in tidy(raw.get("established")):
        claims = [r for r in item["refs"] if r in is_claim]
        if all(r in known for r in item["refs"]) and claims and all(r in banked for r in claims):
            established.append(item)
        else:
            demoted.append({**resolved(item), "demoted": True})
    return {
        "headline": _trim(_s(_nn(raw.get("headline", _MISSING), ""))),
        "established": established,
        "in_play": [*demoted, *(resolved(i) for i in tidy(raw.get("in_play")))][:5],
        "unknown": [resolved(i) for i in tidy(raw.get("unknown"))],
        "next": _trim(_s(_nn(raw.get("next", _MISSING), ""))),
    }


async def compose(snap: dict[str, Any], ask: Ask) -> dict[str, Any]:
    """``ask(prompt, schema)`` is the agent's one-shot answer, as text."""
    out = validate(json.loads(await ask(prompt(snap), SCHEMA)), snap)
    if not out["headline"]:
        raise ValueError("The agent returned no synopsis.")
    evidence = standing_evidence(snap)
    return {**out, "established": [{**item, "evidence": evidence(item["refs"])} for item in out["established"]],
            "basis": basis(snap), "legacyBasis": basis(snap, True), "at": now_iso()}
