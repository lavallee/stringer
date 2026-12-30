"""The claim rulings and source assessments a synopsis item rested on.

JavaScript export -> Python name
    standingEvidence     standing_evidence   (returns a function of the refs, as in JS)

Where JS puts ``undefined`` in an array, the Python list holds ``None``: JSON carries both as null.
"""

from __future__ import annotations

from typing import Any, Callable

from ._jscompat import arr, coalesce, get


def standing_evidence(snapshot: dict[str, Any]) -> Callable[[list[Any]], list[Any]]:
    sources = {get(s, "id"): s for s in snapshot["sources"]}
    claims = {get(c, "id"): c for c in snapshot["claims"]}
    questions = {get(q, "id"): q for q in snapshot["questions"]}
    decisions = {get(d, "id"): d for d in coalesce(get(snapshot, "decisions"), [])}

    def source_record(sid: Any) -> list[Any] | None:
        s = sources.get(sid)
        if s is None:
            return None
        key = coalesce(get(s, "assessment_key"), arr([get(s, "independence"), get(s, "support"), get(s, "notes"), get(s, "freshness")]))
        custody = get(s, "custody")
        return arr([sid, get(s, "title"), get(s, "grade"), key, None if custody is None else get(custody, "sha256")])

    def resolve(refs: list[Any]) -> list[Any]:
        out: list[Any] = []
        for rid in refs:
            c = claims.get(rid)
            if c is not None:
                evidence = coalesce(get(c, "sources"), [])
                subjects = coalesce(get(c, "about"), [])
                out.append(arr([
                    rid, get(c, "text"), get(c, "status"), get(c, "exposure"), get(c, "corroboration"), get(c, "notes"),
                    get(c, "citations"), get(c, "verified"), get(c, "tests"), get(c, "rivals"), get(c, "derives_from"),
                    [source_record(x) for x in evidence], [source_record(x) for x in subjects],
                ]))
                continue
            if rid in sources:
                out.append(source_record(rid))
                continue
            q = questions.get(rid)
            if q is not None:
                revisions = get(q, "answer_revisions")
                last = revisions[-1] if isinstance(revisions, list) and revisions else None
                out.append(arr([rid, get(q, "text"), get(q, "status"), get(q, "answer"), None if last is None else get(last, "sha256")]))
                continue
            d = decisions.get(rid)
            out.append(arr([rid, get(d, "decision"), get(d, "why"), get(d, "rejected")]) if d is not None else None)
        return out

    return resolve
