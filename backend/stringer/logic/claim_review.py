"""How a claim stands for review, and how sources are used by claims.

flip derives exposure from its recorded tests. Status remains the operator's ruling.

JavaScript export -> Python name
    adverseFinding       adverse_finding
    canEstablish         can_establish
    sourceClaimRoles     source_claim_roles
    corroborationLabel   corroboration_label
    answerSourceLinks    answer_source_links
"""

from __future__ import annotations

from typing import Any

from ._jscompat import UNDEFINED, arr, coalesce, get, is_number, js_str, num_str, obj


def adverse_finding(claim: Any) -> str | None:
    """The recorded test that contradicts a claim, in words, or None."""
    exposure = get(claim, "exposure")
    if exposure == "misattributed":
        return "A recorded attribution test contradicts this claim."
    if exposure == "refuted":
        return "A recorded test refutes this claim."
    return None


def can_establish(claim: Any) -> bool:
    return get(claim, "status") == "verified" and not adverse_finding(claim)


def _includes(xs: Any, x: Any) -> bool:
    """``xs.includes(x)`` for an array or a string."""
    if isinstance(xs, str):
        return js_str(x) in xs
    if isinstance(xs, list):
        return x in xs
    return False


def source_claim_roles(source: dict[str, Any], claims: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Preserve both roles when a source is used in two ways; leave opaque older backlinks unspecified."""
    roles: dict[str, list[Any]] = {"evidence": [], "subject": [], "other": []}
    known: list[Any] = []
    sid = get(source, "id")
    for claim in claims:
        for role in ("evidence", "subject"):
            citations = get(claim, "citations")
            recorded = isinstance(citations, list) and any(
                get(c, "role") == role and isinstance(get(c, "ref"), str) and get(c, "ref").split("§")[0] == sid
                for c in citations
            )
            if role == "subject":
                ids = get(claim, "about")
            else:
                ids = get(claim, "sources") if isinstance(get(claim, "about"), list) else []
            if recorded or _includes(ids, sid):
                roles[role].append(get(claim, "id"))
                known.append(get(claim, "id"))
    roles["evidence"] = arr(roles["evidence"])
    roles["subject"] = arr(roles["subject"])
    cited_by = coalesce(get(source, "cited_by"), [])
    roles["other"] = arr(i for i in cited_by if i not in known)
    return roles


def corroboration_label(count: Any, subjects: list[Any] | None = None, evidence: list[Any] | None = None) -> str:
    subjects = [] if subjects is None else subjects
    evidence = [] if evidence is None else evidence
    if is_number(count):
        return num_str(count) + " independent " + ("source" if count == 1 else "sources")
    if count is None and len(subjects) and not len(evidence):
        return "Subject-only attribution · independent count inapplicable"
    return "Independent count unavailable"


def answer_source_links(ids: Any, claims: list[dict[str, Any]], sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Follow the cited claims one step. A subject source may also be evidence on a different claim."""
    by_id: dict[Any, Any] = {}
    for s in sources:
        by_id[get(s, "id")] = s
    direct = [s for s in sources if _includes(ids, get(s, "id"))]
    linked: dict[Any, dict[str, Any]] = {}

    def record(sid: Any, role: str, claim: dict[str, Any]) -> None:
        if sid not in linked:
            linked[sid] = {"id": sid, "source": by_id.get(sid, UNDEFINED), "evidence": [], "subject": []}
        linked[sid][role].append(get(claim, "id"))

    for claim in claims:
        for sid in dict.fromkeys(coalesce(get(claim, "sources"), [])):
            record(sid, "evidence", claim)
        for sid in dict.fromkeys(coalesce(get(claim, "about"), [])):
            record(sid, "subject", claim)
    every = {get(s, "id") for s in direct} | set(linked)
    return {
        "direct": direct,
        "linked": [obj({**v, "evidence": arr(v["evidence"]), "subject": arr(v["subject"])}) for v in linked.values()],
        "sources": [s for s in sources if get(s, "id") in every],
        "missing": [sid for sid in linked if sid not in by_id],
    }


__all__ = ["adverse_finding", "can_establish", "source_claim_roles", "corroboration_label", "answer_source_links"]
