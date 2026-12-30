"""How each fact was settled, and the standards' part of the release gate. Pure and standard
library only, so both the workbench's package feature and ``stringer package`` use it.

``how_settled`` reads ``story/settlements.jsonl`` rows, flip's verification records and the
standards' assessments; the result goes on the plan as ``plan["settled"]``, which the builder
turns into the method page's "How each fact was settled" section (only when the key is present). ``standards_blocks`` adds the standards to the gate, and
``restate_blocks`` rewords the package gate's flip-status blocks in the desk's vocabulary.
"""
from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Any

from ..logic.package import is_claim_id

__all__ = ["brief", "how_settled", "read_settlements", "restate_blocks", "standards_blocks"]


def brief(a: Any) -> dict[str, Any] | None:
    """An assessment as the plain fields this module reads (an ``Assessment`` or a dict)."""
    if a is None:
        return None
    if isinstance(a, Mapping):
        return dict(a)
    return {k: getattr(a, k, None) for k in ("item", "way", "standing", "rule", "why", "why_code", "awaiting", "adverse", "load_bearing", "reasons", "standards", "next")}


def read_settlements(root: str) -> list[dict[str, Any]] | None:
    """The rows of ``story/settlements.jsonl``, or None when the notebook has no such file."""
    import json

    path = os.path.join(root, "story", "settlements.jsonl")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return None
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a torn last line is not a settlement
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _active(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each item's settlement in force: its last settle or person row, unless a reopen came after."""
    out: dict[str, dict[str, Any]] = {}
    for r in sorted((r for r in rows if isinstance(r, Mapping)), key=lambda r: str(r.get("at") or "")):
        item, act = r.get("item"), r.get("act")
        if act in ("settle", "person"):
            out[item] = dict(r)
        elif act == "reopen":
            out.pop(item, None)
    return out


def _reason(a: Mapping[str, Any] | None) -> str | None:
    a = a or {}
    return a.get("why") or a.get("next") or next(iter(reversed(a.get("reasons") or [])), None)


def how_settled(claims: Iterable[Mapping[str, Any]], *, cited: Iterable[str] = (), assessments: Mapping[str, Any] | None = None,
                settlements: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """For each claim the piece relies on: its standing and who or what settled it.

    Reads ``story/settlements.jsonl`` rows (what a standard or a person settled, and the standard's
    id and version), flip's verification records on the claim (method, who, when), and the
    standards' assessment when there is one (the way and the standing). Pure: the caller reads the
    files. Each row is ``{id, text, cited, standing, way, by, rule, standards, at, checks, how}``,
    ``way`` one of standard, sample, person, default, exception, or None when nothing says."""
    cited = set(cited)
    assessments = assessments or {}
    active = _active(settlements)
    out = []
    for c in claims:
        cid = c.get("id")
        a = brief(assessments.get(cid))
        row = active.get(cid)
        checks = [{"method": v.get("method"), "by": v.get("by") or v.get("actor"), "at": v.get("at")} for v in c.get("verified") or [] if isinstance(v, Mapping)]
        humans = [v for v in checks if str(v.get("by") or "").startswith("human:")]
        way = (a or {}).get("way")
        standing = (a or {}).get("standing")
        by = rule = at = None
        standards = None
        if row and row.get("act") == "settle" and (a is None or way in ("standard", "sample")):
            way = way or row.get("way") or "standard"
            by, rule, at = row.get("by"), row.get("rule"), row.get("at")
            standards = {k: (row.get("standards") or {}).get(k) for k in ("id", "version")}
            standing = standing or row.get("standing")
        elif row and row.get("act") == "person":
            way, by, at = "person", row.get("by"), row.get("at")
            standing = standing or row.get("standing")
        elif way in ("standard", "sample"):
            rule = (a or {}).get("rule")
            std = (a or {}).get("standards") or {}
            standards = {"id": std.get("id"), "version": std.get("version")}
            by = "tool:stringer-standard"
        elif humans and (a is None or way == "person"):
            last = humans[-1]
            way, by, at = "person", last["by"], last["at"]
            if a is None and c.get("status") == "verified":
                standing = "established"
        if way in ("standard", "sample") and standing == "established":
            how = f"Established by standard {(standards or {}).get('id')} v{(standards or {}).get('version')}, rule {rule}"
            how += ", and confirmed by a sampled audit." if way == "sample" else "."
        elif way == "person" and standing == "established":
            how = f"Established by a person: {by}." if by else "Established by a person's ruling."
        elif a is None and not row and not humans:
            how = "Not settled: nothing records how it was settled."
        else:
            reason = _reason(a)
            how = f"Not settled ({standing or 'not assessed'}){': ' + reason if reason else '.'}"
            if way == "person":
                how = f"Waits on a person ({standing or 'not assessed'}){': ' + reason if reason else '.'}"
        out.append({"id": cid, "text": c.get("text"), "cited": cid in cited, "standing": standing, "way": way, "by": by, "rule": rule,
                    "standards": standards, "at": at, "checks": checks, "how": how})
    return out


def standards_blocks(cited: Iterable[str], claims: Mapping[str, Mapping[str, Any]], assessments: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """What the standards add to the release gate: every cited claim established, and every claim
    the standards send to a person settled by one. Pure; one block per claim."""
    blocks = []
    for cid in dict.fromkeys(cited):
        if not is_claim_id(cid) or cid not in claims:
            continue  # the package's own gate reports a missing claim
        if claims[cid].get("status") in ("false-positive", "retracted", "superseded"):
            continue  # set aside: the package's own gate reports it
        a = brief((assessments or {}).get(cid))
        if a is None:
            blocks.append({"code": "standards", "ref": cid, "text": f"The piece cites {cid}, which the desk's standards could not assess, so it is not established."})
            continue
        why = _reason(a) or ""
        if a.get("way") == "person" and (a.get("awaiting") or a.get("standing") != "established"):
            bases = ", ".join(a.get("load_bearing") or [])
            kind = "it may be adverse" if a.get("adverse") in ("adverse", "cannot-tell") and a.get("why_code") in ("adverse", "cannot-tell") else \
                f"it is load-bearing ({bases})" if bases else "the standards send it to a person"
            blocks.append({"code": "person", "ref": cid, "text": f"The piece cites {cid}, which needs a person because {kind}, and nobody has ruled on it yet.{' ' + why if why else ''}"})
        elif a.get("standing") != "established":
            blocks.append({"code": "standards", "ref": cid, "text": f"The piece cites {cid}, which the desk's standards do not establish (they read it as {a.get('standing') or 'not assessed'}).{' ' + why if why else ''}"})
    return blocks


def restate_blocks(blocks: Iterable[Mapping[str, Any]], assessments: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The package gate's blocks with its flip-status wording ("which is asserted, not
    established", grouped in a preview as "not been verified by a person") restated in the desk's
    terms. A cited claim the standards already block on keeps only the standards' block; one they
    establish, but whose settlement the notebook does not yet record, says so. Other blocks pass
    through unchanged. The code becomes ``standards``, so the builder's banner lists each one in
    these words instead of grouping them under the old sentence."""
    blocks = [dict(b) for b in blocks]
    held = {b.get("ref") for b in blocks if b.get("code") in ("standards", "person")}
    out = []
    for b in blocks:
        if b.get("code") != "not-established":
            out.append(b)
            continue
        cid = b.get("ref")
        if cid in held:
            continue  # the standards' own block says what is needed
        a = brief((assessments or {}).get(cid))
        if a is None:
            text = f"The piece cites {cid}, which the notebook does not record as established."
        elif a.get("standing") == "established":
            how = f"by standard, rule {a.get('rule')}" if a.get("way") in ("standard", "sample") and a.get("rule") else "by the desk's standards"
            text = (f"The piece cites {cid}, which is established {how}, but the notebook does not record the settlement yet: "
                    "turn applying on for this notebook, or a person rules on it.")
        else:
            why = _reason(a)
            text = f"The piece cites {cid}, which is {a.get('standing') or 'not established'}.{' ' + why if why else ''}"
        out.append({**b, "code": "standards", "text": text})
    return out
