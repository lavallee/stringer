"""cast: the people and organisations the sources name, built by the agent as it reads, kept by
default when the passage names them word for word, and put to a person by exception: a
candidate merge, a name used for both a person and an organisation, and anyone the sources show
to be a private individual, a minor or a victim (first when they appear in something
unfavourable). The pure rules are ``logic/cast.py``; the shared file-drop and passage checks
are in ``features/chronology.py``, whose step takes this feature's drop file too.

Owns ``story/cast.json``:

    {entries: [entry], apart: [{ids: [a, b], by, at, reason?}], taken: {offset}}

and the drop file ``story/proposals/cast.jsonl``. The entry shape is in ``logic/cast.py``. Ids:
``PE1``… for a person, ``OG1``… for an organisation, ``RL1``… for a relationship (``P`` alone is
a projection; flip has A F T C Q D K R; events are ``E``). Ids are never reused. Every change
appends a row to ``story/journal.jsonl``.

A drop line is an entry:

    {"kind": "person"|"organisation", "name", "also_known_as"?: [], "role", "source", "passage",
     "sensitivity"?: one of SENSITIVITIES, "id"?: an existing entry this is more about}

or a relationship:

    {"type": "relationship", "from": id or name, "to": id or name, "how", "source", "passage"}

Reads
  GET /api/nb/{slug}/cast          entries (with counts of events and claims, aliases, who they
                                   appear with), candidate merges, name clashes, the exceptions,
                                   names the claims use that no entry holds. ?kind= ?q=
  GET /api/nb/{slug}/cast/{id}     one entry (an ``RL`` id opens the entry it is recorded on): its own chronology, relationships with their
                                   sources, every passage in the held copies that names it, the
                                   claims about it with whether each may be adverse, who it
                                   appears with

Commands (POST /api/commands/<name>)
  cast-build           {slug, mode?}  start ONE agent run (CAST1, CAST2…) that reads every held source
  cast-add             {slug, kind, name, role, source, passage, also_known_as?, sensitivity?}
  cast-edit            {slug, id, name?, role?, also_known_as?, sensitivity?, sources?, keep?}
                       (sensitivity, and keeping a protected entry, are a reporter's)
  cast-set-aside       {slug, id, reason}
  cast-merge           {slug, ids: [a, b], into?}  never across a person and an organisation
  cast-split           {slug, id, from?}  undo a merge; or keep two apart for good
  relationship-add     {slug, from, to, how, source, passage}
  relationship-remove  {slug, id, relationship, reason}
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from .. import standards_io as io
from ..authz import need
from ..flip import snapshot
from ..logic import cast as K
from ..logic import chronology as C
from ..store import next_id, now_iso
from ..story import story_journal
from . import chronology as F
from .chronology import Refused

name = "cast"

#: A proposed entry whose passage names it word for word and that the sources do not show to be
#: a private individual, a minor or a victim is kept by default, shown as the agent's.
KEEP_MATCHED_BY_DEFAULT = True
EXCEPTIONS_CAP = 10
HOW_MAX = 120


def _protected_actor(services: Any, ctx: Any) -> None:
    need(services.person(ctx), "reporter")


# --- checking and recording -------------------------------------------------------------------

def _names(v: Any, what: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise Refused(f"{what} is a list of names.")
    out = []
    for x in v:
        x = " ".join(x.split())
        if x and len(x) <= K.NAME_MAX and x not in out:
            out.append(x)
    return out


def _sensitivity(v: Any) -> str | None:
    if v in (None, ""):
        return None
    if v not in K.SENSITIVITIES:
        raise Refused(f"sensitivity is one of: {', '.join(K.SENSITIVITIES)}.")
    return v


def check_entry(line: Any, snap: Mapping[str, Any], reader: io.HeldTexts, entries: list[dict[str, Any]],
                base: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The entry a line (or an edit over ``base``) describes, checked; or ``Refused``."""
    if not isinstance(line, Mapping):
        raise Refused("A line is one JSON object.")
    base = base or {}
    kind = line.get("kind", base.get("kind"))
    if kind not in K.KINDS:
        raise Refused("kind is person or organisation.")
    if base and kind != base.get("kind"):
        raise Refused("A person cannot become an organisation, or the other way round; add the other kind as its own entry.")
    nm = F._one_line(line.get("name", base.get("name")), "the name as the source writes it", K.NAME_MAX)
    aka = _names(line["also_known_as"], "also_known_as") if "also_known_as" in line else list(base.get("also_known_as") or [])
    aka = [a for a in aka if K.name_key(a) != K.name_key(nm)]
    role_v = line["role"] if "role" in line else base.get("role")
    role = F._one_line(role_v, "the role in this story, in one line", K.ROLE_MAX, required=not base.get("role") and not base)
    sens = _sensitivity(line["sensitivity"]) if "sensitivity" in line else base.get("sensitivity")
    items = F.sources_of(line) if ("sources" in line or "source" in line or "passage" in line) else list(base.get("sources") or [])
    sources = F.check_passages(snap, reader, items)
    probe = {"name": nm, "also_known_as": aka}
    for s in sources:
        if not K.mentions(s["passage"], probe):
            raise Refused(f"The passage from {s['source']} does not name {nm} (or a name it is listed as). Quote the passage that does.")
    out = {"kind": kind, "name": nm, "also_known_as": aka, "role": role, "sources": sources}
    if sens:
        out["sensitivity"] = sens
    return out


def adverse_map(entries: list[dict[str, Any]], snap: Mapping[str, Any], events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for e in K.live(entries):
        if e.get("sensitivity") in K.PROTECTED:
            seen = set(((e.get("ruled") or {}).get("seen")) or [])
            ctxs = [c for c in K.adverse_contexts(e, snap.get("claims") or [], events, entries) if (c.get("event") or c.get("claim")) not in seen]
            if ctxs:
                out[e["id"]] = ctxs
    return out


def entry_holds(e: Mapping[str, Any], entries: list[dict[str, Any]], snap: Mapping[str, Any], events: list[dict[str, Any]]) -> list[dict[str, str]]:
    adverse = K.adverse_contexts(e, snap.get("claims") or [], events, entries) if e.get("sensitivity") in K.PROTECTED else []
    return K.holds(e, adverse=adverse)


def _merge_in(target: dict[str, Any], fields: Mapping[str, Any]) -> list[str]:
    """Add to an existing entry what a new line says about it: sources, aliases, a role if it had
    none, and a protected flag (never a less careful one). Returns what changed."""
    changed = []
    for s in fields.get("sources") or []:
        if not any(x.get("source") == s["source"] and C.contiguous(s["passage"], x.get("passage") or "") and
                   C.contiguous(x.get("passage") or "", s["passage"]) for x in target.get("sources") or []):
            target["sources"] = [*(target.get("sources") or []), s]
            changed.append("sources")
    for a in [fields.get("name"), *(fields.get("also_known_as") or [])]:
        if a and all(K.name_key(a) != K.name_key(n) for n in K.names_of(target)):
            target["also_known_as"] = [*(target.get("also_known_as") or []), a]
            changed.append("also_known_as")
    if fields.get("role") and not target.get("role"):
        target["role"] = fields["role"]
        changed.append("role")
    s = fields.get("sensitivity")
    if s and target.get("sensitivity") != s and (target.get("sensitivity") not in K.PROTECTED or s in K.PROTECTED):
        if not (target.get("sensitivity") in K.PROTECTED and s not in K.PROTECTED):
            target["sensitivity"] = s
            changed.append("sensitivity")
    return list(dict.fromkeys(changed))


def record_entry(root: str, rec: dict[str, Any], fields: dict[str, Any], *, by: str, person: bool, snap: Mapping[str, Any],
                 events: list[dict[str, Any]], into: str | None = None, via: str | None = None) -> tuple[dict[str, Any], str]:
    """Add a checked entry, or add to the one it means (``into``, or the standing entry of the same
    kind whose name or alias it is). Returns the entry and "new", "added" or "already"."""
    entries = rec["entries"]
    target_id = K.resolve(entries, into) if into else K.find(entries, fields["name"], fields["kind"])
    if target_id is None:
        target_id = next((K.find(entries, a, fields["kind"]) for a in fields.get("also_known_as") or [] if K.find(entries, a, fields["kind"])), None)
    journal = story_journal(root)
    if target_id is not None:
        target = next(e for e in entries if e["id"] == target_id)
        changed = _merge_in(target, fields)
        if changed:
            journal.append(by, "cast.add-to", {"id": target_id, "fields": changed, **({"via": via} if via else {})})
            if "sensitivity" in changed and target.get("sensitivity") in K.PROTECTED and target.get("status") == "kept":
                target["status"] = "proposed"
                target["held"] = entry_holds(target, entries, snap, events)
        return target, "added" if changed else "already"
    prefix = K.PREFIX[fields["kind"]]
    eid = next_id(prefix, [e.get("id") for e in entries if str(e.get("id") or "").startswith(prefix)])
    entry: dict[str, Any] = {"id": eid, **fields, "relationships": [], "by": by, "at": now_iso()}
    held = entry_holds(entry, entries, snap, events)
    if person:
        entry["status"] = "kept"
        if held:
            entry["ruled"] = {"by": by, "at": entry["at"], "status": "kept", "seen": []}
    elif KEEP_MATCHED_BY_DEFAULT and not held:
        entry["status"] = "kept"
    else:
        entry["status"] = "proposed"
        entry["held"] = held or [{"code": "proposed", "says": "Every proposal waits for a person on this desk (keeping by default is off)."}]
    entries.append(entry)
    journal.append(by, "cast.record" if not person else "cast.add",
                   {"id": eid, "kind": entry["kind"], "status": entry["status"], "sources": [s["source"] for s in entry["sources"]],
                    **({"held": [h["code"] for h in entry.get("held") or []]} if entry.get("held") else {}), **({"via": via} if via else {})})
    return entry, "new"


def _who(entries: list[dict[str, Any]], v: Any) -> str:
    if not isinstance(v, str) or not v.strip():
        raise Refused("Name both ends of the relationship (from, to): a cast id or a name.")
    v = " ".join(v.split())
    hit = K.resolve(entries, v) if K.ENTRY_ID.match(v) else K.find(entries, v)
    if hit is None:
        raise Refused(f"{v} is not in the cast yet; record the entry first.")
    return hit


def check_relationship(line: Mapping[str, Any], snap: Mapping[str, Any], reader: io.HeldTexts, entries: list[dict[str, Any]]) -> dict[str, Any]:
    a, b = _who(entries, line.get("from")), _who(entries, line.get("to"))
    if a == b:
        raise Refused("A relationship joins two different entries.")
    how = F._one_line(line.get("how"), "how they are related, in a few words", HOW_MAX)
    sources = F.check_passages(snap, reader, F.sources_of(line))
    ea, eb = (next(e for e in entries if e["id"] == i) for i in (a, b))
    for s in sources:
        if not (K.mentions(s["passage"], ea) or K.mentions(s["passage"], eb)):
            raise Refused(f"The passage from {s['source']} names neither {ea.get('name')} nor {eb.get('name')}.")
    return {"from": a, "to": b, "how": how, "sources": sources}


def record_relationship(root: str, rec: dict[str, Any], fields: dict[str, Any], *, by: str, via: str | None = None) -> tuple[dict[str, Any], str]:
    entries = rec["entries"]
    owner = next(e for e in entries if e["id"] == fields["from"])
    all_ids = [r.get("id") for e in entries for r in e.get("relationships") or []]
    same = next((r for r in owner.get("relationships") or [] if r.get("to") == fields["to"] and not r.get("removed")
                 and C.S.words(r.get("how") or "") == C.S.words(fields["how"])), None)
    if same is not None:
        new_sources = [s for s in fields["sources"] if s not in same.get("sources", [])]
        if not new_sources:
            return same, "already"
        same["sources"] = [*same.get("sources", []), *new_sources]
        story_journal(root).append(by, "relationship.add-to", {"id": same["id"], "entry": owner["id"], **({"via": via} if via else {})})
        return same, "added"
    rel = {"id": next_id(K.RELATIONSHIP_PREFIX, [i for i in all_ids if i]), "to": fields["to"], "how": fields["how"],
           "sources": fields["sources"], "by": by, "at": now_iso()}
    owner["relationships"] = [*(owner.get("relationships") or []), rel]
    story_journal(root).append(by, "relationship.add", {"id": rel["id"], "from": owner["id"], "to": rel["to"], **({"via": via} if via else {})})
    return rel, "new"


def take_entries(root: str, snap: Mapping[str, Any], reader: io.HeldTexts, agent: str) -> dict[str, int]:
    """Take the new lines of the cast drop file (the caller holds the write lock)."""
    rec = F.cast_record(root)
    offset = int(((rec.get("taken") or {}).get("offset")) or 0)
    lines, new_offset = F.read_drop(root, F.CAST_DROP, offset)
    if not lines:
        return {"recorded": 0, "refused": 0, "already": 0}
    events = F.chronology_record(root)["events"]
    journal = story_journal(root)
    via = "story/proposals/cast.jsonl"
    counts = {"recorded": 0, "refused": 0, "already": 0}
    for at, line in lines:
        p = line if isinstance(line, dict) else {}
        try:
            if p.get("type") == "relationship":
                fields = check_relationship(p, snap, reader, rec["entries"])
                _, how = record_relationship(root, rec, fields, by=agent, via=via)
            else:
                into = p.get("id") if isinstance(p.get("id"), str) and p.get("id") else None
                if into is not None and (not K.ENTRY_ID.match(into) or K.resolve(rec["entries"], into) is None):
                    raise Refused(f"{into} is not in the cast; leave id out to add a new entry.")
                base = next((e for e in rec["entries"] if e["id"] == K.resolve(rec["entries"], into)), None) if into else None
                if base is not None and p.get("kind") not in (None, base.get("kind")):
                    raise Refused(f"{into} is a {base.get('kind')}; a person and an organisation are never one entry.")
                line2 = {**p, "kind": p.get("kind") or (base or {}).get("kind")}
                if base is not None and "role" not in p:
                    line2["role"] = base.get("role")
                fields = check_entry(line2, snap, reader, rec["entries"])
                _, how = record_entry(root, rec, fields, by=agent, person=False, snap=snap, events=events, into=into, via=via)
        except Refused as why:
            counts["refused"] += 1
            journal.append(agent, "cast.refused" if p.get("type") != "relationship" else "relationship.refused",
                           {"name": p.get("name") if isinstance(p.get("name"), str) else None, "source": p.get("source"),
                            "why": str(why), **why.detail, "line": at, "via": via})
            continue
        counts["recorded" if how in ("new", "added") else "already"] += 1
    rec["taken"] = {"offset": new_offset}
    F.write_record(root, F.CAST_RECORD, rec)
    return counts


# --- the derived view -------------------------------------------------------------------------

def _counts(entries: list[dict[str, Any]], events: list[dict[str, Any]], snap: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {e["id"]: {"events": [], "claims": set()} for e in entries}
    standing = C.live(events)
    mentioned = K.named_in(standing, entries)
    for ev in standing:
        ids = {K.resolve(entries, c) for c in ev.get("cast") or []} | {K.find(entries, n) for n in ev.get("names") or []} | set(mentioned.get(ev["id"], []))
        for i in ids - {None}:
            out[i]["events"].append(ev["id"])
            out[i]["claims"] |= set(ev.get("claims") or [])
    for e in K.live(entries):
        for c in snap.get("claims") or []:
            if c.get("status") not in C.S.SET_ASIDE and K.mentions(c.get("text") or "", e):
                out[e["id"]]["claims"].add(c.get("id"))
    return out


def cast_view(root: str, snap: Mapping[str, Any], query: Mapping[str, str] | None = None) -> dict[str, Any]:
    q = dict(query or {})
    rec = F.cast_record(root)
    entries = rec["entries"]
    events = F.chronology_record(root)["events"]
    counts = _counts(entries, events, snap)
    merges = K.merge_candidates(entries, rec["apart"])
    clashes = K.kind_clashes(entries)
    adverse = adverse_map(entries, snap, events)
    term = (q.get("q") or "").strip().lower()
    rows = []
    for e in K.live(entries):
        if q.get("kind") and e.get("kind") != q["kind"]:
            continue
        if term and not (term == e["id"].lower() or any(term in n.lower() for n in K.names_of(e)) or term in (e.get("role") or "").lower()):
            continue
        rows.append({"id": e["id"], "kind": e.get("kind"), "name": e.get("name"), "also_known_as": e.get("also_known_as") or [],
                     "role": e.get("role"), "sensitivity": e.get("sensitivity"), "status": e.get("status"), "by": e.get("by"),
                     "at": e.get("at"), "held": e.get("held") or [], "ruled": e.get("ruled"),
                     "events": len(counts[e["id"]]["events"]), "claims": len(counts[e["id"]]["claims"]),
                     "sources": sorted({s.get("source") for s in e.get("sources") or []}, key=C._id_number),
                     "relationships": len([r for r in e.get("relationships") or [] if not r.get("removed")]),
                     "appears_with": [a["id"] for a in K.appears_with(e["id"], entries, events)[:3]],
                     "merged_from": e.get("merged_from") or [], "adverse": len(adverse.get(e["id"]) or [])})
    rows.sort(key=lambda r: (-(r["events"] + r["claims"]), r["name"].lower()))
    ex = K.exceptions(entries, merges, clashes, adverse, EXCEPTIONS_CAP)
    standing = K.live(entries)
    builds = [j for j in story_journal(root).read() if isinstance(j, dict) and j.get("event") == "cast.build"]
    return {"entries": rows, "merges": merges, "clashes": clashes, "exceptions": ex,
            "set_aside": [{"id": e["id"], "name": e.get("name"), "kind": e.get("kind"), "ruled": e.get("ruled")}
                          for e in entries if e.get("status") == "set aside"],
            "residue": {"names": K.name_residue(snap.get("claims") or [], entries, C.live(events))},
            "built": {"entries": len(standing), "people": sum(1 for e in standing if e.get("kind") == "person"),
                      "organisations": sum(1 for e in standing if e.get("kind") == "organisation"),
                      "sources": len({s.get("source") for e in standing for s in e.get("sources") or []}),
                      "by_agent": sum(1 for e in standing if str(e.get("by") or "").startswith("agent:")),
                      "kept_by_default": sum(1 for e in standing if e.get("status") == "kept" and not e.get("ruled") and str(e.get("by") or "").startswith("agent:")),
                      "need_you": ex["open"] + ex["overflow"], "last_build": builds[-1] if builds else None},
            "lookup": {e["id"]: {"name": e.get("name"), "kind": e.get("kind")} for e in entries},
            "settings": {"keep_matched_by_default": KEEP_MATCHED_BY_DEFAULT, "exceptions_cap": EXCEPTIONS_CAP}}


def cast_detail(root: str, snap: Mapping[str, Any], entry_id: str) -> dict[str, Any] | None:
    rec = F.cast_record(root)
    entries = rec["entries"]
    target = K.resolve(entries, entry_id)
    if target is None and isinstance(entry_id, str) and entry_id.startswith("RL"):
        # a relationship opens the entry it is recorded on (its ``from``)
        target = next((x["id"] for x in entries if any(r.get("id") == entry_id for r in x.get("relationships") or [])), None)
    if target is None:
        return None
    e = next(x for x in entries if x["id"] == target)
    events = F.chronology_record(root)["events"]
    pages = F.Pages(root, snap)
    standing = C.live(events)
    mentioned = K.named_in(standing, entries)
    mine = [ev for ev in standing
            if target in {K.resolve(entries, c) for c in ev.get("cast") or []} | {K.find(entries, n) for n in ev.get("names") or []}
            | set(mentioned.get(ev["id"], []))]
    lookup = {x["id"]: {"name": x.get("name"), "kind": x.get("kind")} for x in entries}

    def src(s: Mapping[str, Any]) -> dict[str, Any]:
        return {"source": s.get("source"), "passage": s.get("passage"), "extract": pages.extract(s.get("source"), s.get("passage") or "")}

    rels = [{**r, "from": e["id"], "sources": [src(s) for s in r.get("sources") or []]} for r in e.get("relationships") or [] if not r.get("removed")]
    rels += [{**r, "from": o["id"], "sources": [src(s) for s in r.get("sources") or []]} for o in entries if o["id"] != e["id"]
             for r in o.get("relationships") or [] if not r.get("removed") and K.resolve(entries, r.get("to")) == e["id"]]
    names = K.names_of(e)
    mentions = []
    for s in sorted(snap.get("sources") or [], key=lambda s: C._id_number(s.get("id"))):
        mentions += pages.mentions(s.get("id"), names)
        if len(mentions) >= 60:
            break
    adverse = K.adverse_contexts(e, snap.get("claims") or [], events, entries)
    seen = set(((e.get("ruled") or {}).get("seen")) or [])
    return {
        "entry": {**e, "sources": [src(s) for s in e.get("sources") or []]},
        "events": own_chronology(mine, standing, F.chronology_record(root)["apart"], src),
        "relationships": rels,
        "mentions": mentions[:60],
        "claims": K.claims_about(e, snap.get("claims") or [], events, entries),
        "adverse": [{**a, "seen": (a.get("event") or a.get("claim")) in seen} for a in adverse],
        "appears_with": K.appears_with(e["id"], entries, events),
        "merges": [m for m in K.merge_candidates(entries, rec["apart"]) if e["id"] in m["ids"]],
        "lookup": lookup,
        "protected": e.get("sensitivity") in K.PROTECTED,
    }


def own_chronology(mine: list[dict[str, Any]], standing: list[dict[str, Any]], apart: list[dict[str, Any]], src: Any) -> list[dict[str, Any]]:
    """An entry's events in order, one row per happening (grouped as the chronology groups them),
    each with every source that tells it."""
    ids = {e["id"] for e in mine}
    by_id = {e["id"]: e for e in standing}
    rows = []
    for g in C.groups(standing, apart):
        if not ids & set(g):
            continue
        lead = by_id[g[0]]
        rows.append({"id": lead["id"], "what": lead.get("what"), "label": C.date_label(lead.get("when")), "when": lead.get("when"),
                     "status": lead.get("status"), "by": lead.get("by"), "members": g[1:],
                     "sources": [src(s) for m in g for s in by_id[m].get("sources") or []]})
    return C.ordered(rows)


def picture(root: str, snap: Any) -> dict[str, Any]:
    """Counts and the exceptions' count only."""
    rec = F.cast_record(root)
    entries = rec["entries"]
    standing = K.live(entries)
    merges = K.merge_candidates(entries, rec["apart"])
    clashes = K.kind_clashes(entries)
    try:
        adverse = adverse_map(entries, snap or {}, F.chronology_record(root)["events"])
    except Exception:  # noqa: BLE001 - counts still stand
        adverse = {}
    ex = K.exceptions(entries, merges, clashes, adverse, EXCEPTIONS_CAP)
    return {"entries": len(standing), "people": sum(1 for e in standing if e.get("kind") == "person"),
            "organisations": sum(1 for e in standing if e.get("kind") == "organisation"),
            "proposed": sum(1 for e in standing if e.get("status") == "proposed"),
            "merges": len(merges), "exceptions": ex["open"] + ex["overflow"],
            "protected": sum(1 for e in standing if e.get("sensitivity") in K.PROTECTED),
            "rev": f"{F.stamp(root, F.CAST_RECORD)}:{F.stamp(root, F.RECORD)}"}


# --- the build run ------------------------------------------------------------------------------

def build_kickoff(root: str, snap: Mapping[str, Any]) -> tuple[str, dict[str, int]]:
    readable, unreadable = F.held_list(root, snap)
    entries = F.cast_record(root)["entries"]
    events = C.live(F.chronology_record(root)["events"])
    named = sorted({n for ev in events for n in ev.get("names") or [] if not K.find(entries, n)})
    out = ["Read this notebook's held sources and record the people and organisations they name, so the reporter has a "
           "cast built from the sources rather than typed by hand. This run records the cast and nothing else: do not add or "
           "capture sources, add claims, change a status, grade anything, or answer or close a question. You contact nobody.", "",
           f"1. The sources to read ({len(readable)} with readable text). Read each one; for a file over about 60 kB, search it "
           "for names (capitalised words, titles such as Superintendent, Mayor, Board, Department, Inc) and read around "
           "each hit, and say in your report which ones you only searched:", *readable]
    if unreadable:
        out += ["   No readable copy (skip these and list them in your report):", *unreadable]
    out += ["", "2. For each person or organisation that matters to the story (who acts, decides, pays, is paid, reports, "
            "is affected or is quoted; not every name in a footnote), append one JSON line to story/proposals/cast.jsonl "
            "(create the file if it is missing; never rewrite lines already there):",
            '   {"kind": "person", "name": "Name as the source writes it", "also_known_as": ["other names it uses"], '
            '"role": "what they are in this story, one line", "source": "A9", "passage": "the exact words from the held copy"}',
            "   - passage: word for word from the held copy, in order, in one piece, and it must name them (by the name or "
            "one of also_known_as). Under 2,000 characters.",
            "   - kind: person or organisation. An organisation and its abbreviation are one entry: give the abbreviation in "
            "also_known_as. Never make one entry of a person and an organisation.",
            "   - The same person or organisation again, from another source: append another line with the same name (or "
            "with \"id\" set to its id below) and that source's passage. The workbench adds it to the entry.",
            "   - role: what the source shows them to be in this story, plainly (\"Superintendent of the district\", \"State "
            "agency that sets district aid\"). Not a judgment of them.",
            "   - sensitivity, only when the source itself shows it: \"public figure\", \"official\", \"private individual\", "
            "\"minor\" or \"victim\". A private individual, a minor or a victim is always a person's to rule on. Never "
            "record or guess anyone's health, religion, ethnicity, sexuality, immigration status or politics.",
            '   - A relationship the source states: {"type": "relationship", "from": "PE1 or a name", "to": "OG2 or a name", '
            '"how": "superintendent of", "source": "A9", "passage": "words naming at least one of them"}. Record both '
            "entries first.",
            "   A line that fails is refused, with why and the nearest run of words, in story/journal.jsonl (event "
            "\"cast.refused\" or \"relationship.refused\"): read those rows, correct the line and append it again. Do not edit "
            "any other file under story/."]
    out += ["", f"3. The cast so far ({len(K.live(entries))} entries; reuse these when the source means the same one):",
            *(F.cast_lines(entries) or ["   (none yet)"])]
    if named:
        out += ["", "4. Names the chronology's events use that are not in the cast yet:", *[f"   - {n}" for n in named[:60]]]
    out += ["", "Your report: how many entries you appended from each source, names you could not tell apart, which long "
            "sources you only searched, and anything that needs a person (anyone the sources show to be a private "
            "individual, a minor or a victim, and anything unfavourable said about them)."]
    return "\n".join(out), {"sources": len(readable), "unreadable": len(unreadable), "cast": len(K.live(entries)), "names": len(named)}


# --- routes -------------------------------------------------------------------------------------

def register(admin: Any, services: Any) -> None:
    def hub_of(slug: Any) -> Any:
        return services.open_hub(admin, slug)

    async def ready(slug: Any) -> Any:
        hub = hub_of(slug)
        await hub.ensure()
        if hub.snap is None:
            raise admin.AdminError(hub.error or "Couldn't read the notebook.", 502)
        return hub

    def entry_of(rec: dict[str, Any], i: Any) -> dict[str, Any]:
        e = next((x for x in rec["entries"] if x.get("id") == i), None) if isinstance(i, str) else None
        if e is None:
            raise admin.NotFound(f"{i} is not in the cast.")
        if e.get("merged_into"):
            raise admin.Conflict(f"{i} was merged into {e['merged_into']}; change that one, or split them first.")
        return e

    def invalid(why: Refused) -> Exception:
        return admin.AdminError(str(why), 422)

    @admin.read("/nb/{slug}/cast")
    async def cast_read(ctx: Any) -> dict[str, Any]:
        hub = await ready(ctx.path_params["slug"])
        if ctx.query.get("kind") and ctx.query["kind"] not in K.KINDS:
            raise admin.Invalid("kind is person or organisation.")
        return await asyncio.to_thread(cast_view, hub.root, hub.snap, dict(ctx.query))

    @admin.read("/nb/{slug}/cast/{id}")
    async def cast_one(ctx: Any) -> dict[str, Any]:
        hub = await ready(ctx.path_params["slug"])
        out = await asyncio.to_thread(cast_detail, hub.root, hub.snap, ctx.path_params["id"])
        if out is None:
            raise admin.NotFound(f"{ctx.path_params['id']} is not in the cast.")
        return out

    @admin.command("cast-build")
    async def cast_build(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = await ready(p.get("slug"))
        kickoff = await asyncio.to_thread(build_kickoff, hub.root, hub.snap)
        return await F.start_build(admin, services, ctx, p, prefix="CAST", event="cast.build", kickoff=kickoff,
                                   label="Read the sources for people and organisations",
                                   what="the people and organisations they name", drop="story/proposals/cast.jsonl")

    @admin.command("cast-add")
    async def cast_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        if p.get("sensitivity") in K.PROTECTED:
            _protected_actor(services, ctx)
        async with hub.lock:
            snap = await snapshot(services.flip, hub.root)
            rec = F.cast_record(hub.root)
            try:
                fields = check_entry(p, snap, io.HeldTexts(hub.root, snap), rec["entries"])
            except Refused as why:
                raise invalid(why) from None
            entry, how = record_entry(hub.root, rec, fields, by=ctx.actor, person=True, snap=snap,
                                      events=F.chronology_record(hub.root)["events"])
            F.write_record(hub.root, F.CAST_RECORD, rec)
        hub.poke()
        return {"entry": entry, "new": how == "new", "how": how}

    @admin.command("cast-edit")
    async def cast_edit(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        fields_named = [k for k in ("name", "role", "also_known_as", "sensitivity", "sources", "source", "passage") if k in p]
        if not fields_named and not p.get("keep"):
            raise admin.Invalid("Say what to change (name, role, also_known_as, sensitivity, sources), or keep it (keep: true).")
        async with hub.lock:
            snap = await snapshot(services.flip, hub.root)
            rec = F.cast_record(hub.root)
            e = entry_of(rec, p.get("id"))
            if "sensitivity" in p or (p.get("keep") and e.get("sensitivity") in K.PROTECTED):
                _protected_actor(services, ctx)
            events = F.chronology_record(hub.root)["events"]
            if fields_named:
                try:
                    fields = check_entry({**p, "kind": e.get("kind")}, snap, io.HeldTexts(hub.root, snap), rec["entries"], base=e)
                except Refused as why:
                    raise invalid(why) from None
                if "sensitivity" in p and not p.get("sensitivity"):
                    e.pop("sensitivity", None)
                    fields.pop("sensitivity", None)
                changed = [k for k in fields if e.get(k) != fields[k]]
                e.update(fields)
                e["edited"] = {"by": ctx.actor, "at": now_iso(), "fields": changed}
            if p.get("keep"):
                adverse = K.adverse_contexts(e, snap.get("claims") or [], events, rec["entries"])
                e["status"] = "kept"
                e.pop("held", None)
                e["ruled"] = {"by": ctx.actor, "at": now_iso(), "status": "kept",
                              "seen": [a.get("event") or a.get("claim") for a in adverse],
                              **({"reason": " ".join(str(p['reason']).split())[:500]} if isinstance(p.get("reason"), str) and p["reason"].strip() else {})}
            else:
                held = entry_holds(e, rec["entries"], snap, events)
                if held and e.get("status") == "kept" and not e.get("ruled"):
                    e["status"] = "proposed"
                    e["held"] = held
                elif not held and e.get("status") == "proposed":
                    e["status"] = "kept"
                    e.pop("held", None)
                    e["ruled"] = {"by": ctx.actor, "at": now_iso(), "status": "kept"}
            F.write_record(hub.root, F.CAST_RECORD, rec)
            story_journal(hub.root).append(ctx.actor, "cast.edit", {"id": e["id"], "fields": (e.get("edited") or {}).get("fields", []) if fields_named else [],
                                                                    "status": e.get("status"), **({"keep": True} if p.get("keep") else {})})
        hub.poke()
        return {"entry": e}

    @admin.command("cast-set-aside")
    async def cast_set_aside(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        try:
            reason = F._reason(p, "Say why the entry is set aside.")
        except Refused as why:
            raise admin.Invalid(str(why)) from None
        async with hub.lock:
            rec = F.cast_record(hub.root)
            e = entry_of(rec, p.get("id"))
            if e.get("status") == "set aside":
                raise admin.Conflict(f"{e['id']} is already set aside.")
            e["status"] = "set aside"
            e.pop("held", None)
            e["ruled"] = {"by": ctx.actor, "at": now_iso(), "status": "set aside", "reason": reason}
            F.write_record(hub.root, F.CAST_RECORD, rec)
            story_journal(hub.root).append(ctx.actor, "cast.set-aside", {"id": e["id"], "reason": reason})
        hub.poke()
        return {"entry": e}

    @admin.command("cast-merge")
    async def cast_merge(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        ids = p.get("ids")
        if not isinstance(ids, list) or len(set(ids)) < 2 or not all(isinstance(i, str) for i in ids):
            raise admin.Invalid("Name two or more entries to merge (ids).")
        ids = list(dict.fromkeys(ids))
        into = p.get("into") or ids[0]
        if into not in ids:
            raise admin.Invalid("into must be one of the entries merged.")
        async with hub.lock:
            rec = F.cast_record(hub.root)
            es = [entry_of(rec, i) for i in ids]
            if len({e.get("kind") for e in es}) > 1:
                raise admin.Conflict("A person and an organisation are never merged. If one is recorded as the wrong kind, set it aside and add it as the right one.")
            if any(e.get("status") == "set aside" for e in es):
                raise admin.Conflict("A set-aside entry cannot be merged; keep it first.")
            if any(e.get("sensitivity") in K.PROTECTED for e in es):
                _protected_actor(services, ctx)
            survivor = next(e for e in es if e["id"] == into)
            at = now_iso()
            for e in es:
                if e is survivor:
                    continue
                before = {k: list(survivor.get(k) or []) for k in ("also_known_as", "sources", "relationships")}
                _merge_in(survivor, {"name": e.get("name"), "also_known_as": e.get("also_known_as") or [], "sources": e.get("sources") or [],
                                     "sensitivity": e.get("sensitivity")})
                survivor["relationships"] = [*(survivor.get("relationships") or []), *[r for r in e.get("relationships") or [] if r.get("to") != survivor["id"]]]
                added = {k: [x for x in survivor.get(k) or [] if x not in before[k]] for k in before}
                survivor.setdefault("merges", []).append({"from": e["id"], "added": added, "by": ctx.actor, "at": at})
                survivor["merged_from"] = [*(survivor.get("merged_from") or []), e["id"]]
                e["merged_into"] = survivor["id"]
            if survivor.get("status") == "proposed" and not any(h.get("code") in ("sensitive", "adverse-private") for h in survivor.get("held") or []):
                survivor["status"] = "kept"
                survivor.pop("held", None)
            survivor["ruled"] = {**(survivor.get("ruled") or {}), "by": ctx.actor, "at": at, "status": survivor["status"], "reason": "merged"}
            F.write_record(hub.root, F.CAST_RECORD, rec)
            story_journal(hub.root).append(ctx.actor, "cast.merge", {"id": survivor["id"], "from": [i for i in ids if i != into]})
        hub.poke()
        return {"entry": survivor}

    @admin.command("cast-split")
    async def cast_split(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            rec = F.cast_record(hub.root)
            e = entry_of(rec, p.get("id"))
            frm = p.get("from")
            merges = [m for m in e.get("merges") or [] if frm in (None, m.get("from"))]
            if merges:
                for m in merges:
                    for k, v in (m.get("added") or {}).items():
                        e[k] = [x for x in e.get(k) or [] if x not in v]
                    other = next((x for x in rec["entries"] if x.get("id") == m.get("from")), None)
                    if other is not None:
                        other.pop("merged_into", None)
                split = [m.get("from") for m in merges]
                e["merges"] = [m for m in e.get("merges") or [] if m not in merges]
                e["merged_from"] = [i for i in e.get("merged_from") or [] if i not in split]
                for k in ("merges", "merged_from"):
                    if not e[k]:
                        e.pop(k)
                for i in split:
                    rec["apart"].append({"ids": sorted([e["id"], i]), "by": ctx.actor, "at": now_iso(), "reason": "split after a merge"})
                F.write_record(hub.root, F.CAST_RECORD, rec)
                story_journal(hub.root).append(ctx.actor, "cast.split", {"id": e["id"], "from": split})
                hub.poke()
                return {"entry": e, "split": split}
            if not isinstance(frm, str):
                raise admin.Conflict(f"{e['id']} holds no merge to undo; name the entry to keep apart from it (from).")
            other = entry_of(rec, frm)
            pair = sorted([e["id"], other["id"]])
            if any(sorted(a.get("ids") or []) == pair for a in rec["apart"]):
                raise admin.Conflict(f"{pair[0]} and {pair[1]} are already kept apart.")
            rec["apart"].append({"ids": pair, "by": ctx.actor, "at": now_iso(),
                                 **({"reason": " ".join(str(p['reason']).split())[:500]} if isinstance(p.get("reason"), str) and p["reason"].strip() else {})})
            F.write_record(hub.root, F.CAST_RECORD, rec)
            story_journal(hub.root).append(ctx.actor, "cast.apart", {"ids": pair})
        hub.poke()
        return {"apart": pair}

    @admin.command("relationship-add")
    async def relationship_add(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        async with hub.lock:
            snap = await snapshot(services.flip, hub.root)
            rec = F.cast_record(hub.root)
            try:
                fields = check_relationship(p, snap, io.HeldTexts(hub.root, snap), rec["entries"])
            except Refused as why:
                raise invalid(why) from None
            rel, how = record_relationship(hub.root, rec, fields, by=ctx.actor)
            F.write_record(hub.root, F.CAST_RECORD, rec)
        hub.poke()
        return {"relationship": rel, "how": how}

    @admin.command("relationship-remove")
    async def relationship_remove(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(p.get("slug"))
        try:
            reason = F._reason(p, "Say why the relationship is removed.")
        except Refused as why:
            raise admin.Invalid(str(why)) from None
        async with hub.lock:
            rec = F.cast_record(hub.root)
            e = entry_of(rec, p.get("id"))
            rel = next((r for r in e.get("relationships") or [] if r.get("id") == p.get("relationship") and not r.get("removed")), None)
            if rel is None:
                raise admin.NotFound(f"{e['id']} has no relationship {p.get('relationship')}.")
            rel["removed"] = {"by": ctx.actor, "at": now_iso(), "reason": reason}
            F.write_record(hub.root, F.CAST_RECORD, rec)
            story_journal(hub.root).append(ctx.actor, "relationship.remove", {"id": rel["id"], "entry": e["id"], "reason": reason})
        hub.poke()
        return {"relationship": rel}
