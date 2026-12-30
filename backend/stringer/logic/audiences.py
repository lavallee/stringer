"""Who the reporting is for.

Whether the questions each audience needs answered have been answered. Pure functions; the
records are in story/audiences.json and story/reader-questions.json.

JavaScript export -> Python name
    COVERAGE                        COVERAGE
    cleanAudience(input, {partial}) clean_audience(input, options=None)   options = {"partial": True}
    coverage                        coverage
    standing                        standing
    headline                        headline
    summarize                       summarize
    cleanLinks                      clean_links

Errors: the plain ``new Error(message)`` becomes ``AudienceError`` (no status).
"""

from __future__ import annotations

from typing import Any

from .signals import UNDEFINED, clean, coalesce, get, js_join, js_str, map_key, strict_equal, truthy
from .signals import to_json as _to_json
from .story import ESTABLISHED, FORMS, SET_ASIDE

COVERAGE = ["answered", "in play", "set aside", "unlinked"]


class AudienceError(Exception):
    """A plain-words refusal (the JS threw a bare Error, so there is no status)."""


def _list(v: Any) -> list[str]:
    items = v if isinstance(v, list) else v.split("\n") if isinstance(v, str) else []
    return [t for t in (clean(x) for x in items) if t]


def clean_audience(input: Any, options: Any = None) -> dict[str, Any]:
    """The brief's fields as the person wrote them, tidied. Raises AudienceError when unusable."""
    partial = isinstance(options, dict) and truthy(options.get("partial", UNDEFINED))
    out: dict[str, Any] = {}
    for k in ("name", "who", "wants", "loses_them", "register", "outcome"):
        if not partial or k in input:
            out[k] = clean(get(input, k))
    for k in ("knows", "lacks", "believes_wrongly"):
        if not partial or k in input:
            out[k] = _list(get(input, k))
    if not partial or "form" in input:
        form = clean(get(input, "form"))
        if form and not any(f["id"] == form for f in FORMS):
            raise AudienceError(f'"{form}" is not a form. Choose one of: {", ".join(f["id"] for f in FORMS)}.')
        out["form"] = form
    if (not partial or "name" in input) and not out["name"]:
        raise AudienceError("Name the audience.")
    return out


def coverage(question: Any, claims: Any = None) -> dict[str, Any]:
    """How well the evidence answers one reader question.

    answered   every linked claim that still stands is verified
    in play    linked claims exist and at least one is not verified yet (or is not in the notebook)
    set aside  every linked claim was retracted, found false, or superseded
    unlinked   no claim is linked, so nothing answers it yet
    Claims set aside do not hold back an answer the remaining claims give.
    """
    by_id = {map_key(get(c, "id")): c for c in coalesce(claims, [])}
    linked = [(i, by_id.get(map_key(i), UNDEFINED)) for i in coalesce(get(question, "claims"), [])]
    if not linked:
        return {"state": "unlinked", "verified": [], "open": [], "aside": [], "missing": []}
    missing = [i for i, c in linked if not truthy(c)]
    present = [(i, c) for i, c in linked if truthy(c)]
    aside = [i for i, c in present if get(c, "status") in SET_ASIDE]
    live = [(i, c) for i, c in present if get(c, "status") not in SET_ASIDE]
    verified = [i for i, c in live if get(c, "status") in ESTABLISHED]
    open_ = [i for i, c in live if get(c, "status") not in ESTABLISHED]
    if open_ or missing:
        state = "in play"
    elif verified:
        state = "answered"
    else:
        state = "set aside"
    return _to_json({"state": state, "verified": verified, "open": open_, "aside": aside, "missing": missing})


def standing(q: Any) -> bool:
    """Questions a person withdrew are kept on the record but are not counted."""
    return not truthy(get(q, "withdrawn"))


def headline(answered: Any = UNDEFINED, total: Any = UNDEFINED) -> str:
    if not truthy(total):
        return "No questions yet"
    return f"{js_str(answered)} of {js_str(total)} {'question' if strict_equal(total, 1) else 'questions'} answered"


def summarize(audiences: Any, questions: Any, snap: Any = None) -> dict[str, Any]:
    """The picture: every audience with its questions, each question's coverage, and counts.
    Questions whose audience no longer exists are returned under `orphans` rather than dropped."""
    claims = coalesce(get(snap, "claims"), [])
    known = {map_key(get(a, "id")) for a in audiences}

    def rich(q: Any) -> dict[str, Any]:
        return {**q, "coverage": coverage(q, claims)}

    out = []
    for a in audiences:
        qs = [rich(q) for q in questions if strict_equal(get(q, "audience"), get(a, "id"))]
        live = [q for q in qs if standing(q)]
        counts = {c: sum(1 for q in live if q["coverage"]["state"] == c) for c in COVERAGE}
        out.append(
            {
                **a,
                "questions": qs,
                "counts": {
                    **counts,
                    "total": len(live),
                    "locked": sum(1 for q in live if truthy(get(q, "locked_at"))),
                    "withdrawn": len(qs) - len(live),
                },
                "line": headline(counts["answered"], len(live)),
            }
        )
    return _to_json({"audiences": out, "orphans": [rich(q) for q in questions if map_key(get(q, "audience")) not in known]})


def clean_links(input: Any, snap: Any = None) -> dict[str, Any]:
    """Check a flip question id and claim ids against the notebook. Returns the cleaned links."""
    out: dict[str, Any] = {}
    if "question" in input:
        q = clean(get(input, "question"))
        if q and not any(get(x, "id") == q for x in coalesce(get(snap, "questions"), [])):
            raise AudienceError(f"The notebook has no question {q}.")
        out["question"] = q or None
    if "claims" in input:
        ids = list(dict.fromkeys(_list(get(input, "claims"))))
        have = {map_key(get(c, "id")) for c in coalesce(get(snap, "claims"), [])}
        bad = [i for i in ids if map_key(i) not in have]
        if bad:
            raise AudienceError(f"The notebook has no claim {js_join(bad, ', ')}.")
        out["claims"] = ids
    return out
