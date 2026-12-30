"""The cast, derived: the people and organisations the sources name, and what the record says
about them that a person should see. Pure: no file, network or clock access.

The record (``story/cast.json``, owned by the cast feature) holds entries:

    {id: "PE1" | "OG1", kind: "person"|"organisation", name, also_known_as: [], role: "<one line>",
     sources: [{source, passage}], relationships: [{id: "RL1", to, how, sources: [{source, passage}], by, at}],
     sensitivity?: "public figure"|"official"|"private individual"|"minor"|"victim",
     status: "proposed"|"kept"|"set aside", by, at, held?: [{code, says}],
     merged_into?: id, merged_from?: [ids], merges?: [{from, added, by, at}], ruled?: {...}}

Ids: ``PE`` plus a number for a person, ``OG`` plus a number for an organisation, ``RL`` for a
relationship. flip uses A F T C Q D K R; stringer uses S AU RQ P B AS ST and ``E`` for events.
``P`` alone is a projection, so a person is ``PE``.

What is derived here, never typed:

- ``merge_candidates``: entries that look like one (the same name, a listed alias, initials
  and a full name, an organisation and its abbreviation). Proposed, never merged on their own,
  and never across the line between a person and an organisation (``kind_clashes`` lists a
  name used for both).
- ``appears_with``: who is in the same events and the same passages, as the basis for a
  relationship; each count carries its events and sources.
- ``name_residue``: names in claims that are in no entry.
- ``holds`` and ``exceptions``: what about an entry is a person's to look at. A private
  individual, a minor or a victim is always a person's; one in an unfavourable context first.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from . import standards as S

KINDS = ("person", "organisation")
PREFIX = {"person": "PE", "organisation": "OG"}
ENTRY_ID = re.compile(r"^(PE|OG)\d+$")
RELATIONSHIP_PREFIX = "RL"
SENSITIVITIES = ("public figure", "official", "private individual", "minor", "victim")
#: The flags that make an entry a person's always: whether and how they are named is not routine.
PROTECTED = ("private individual", "minor", "victim")
ROLE_MAX = 200
#: Surnames this long or longer that differ by one letter are proposed as a possible spelling variant.
SPELLING_MIN = 6
NAME_MAX = 160

_HONORIFICS = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "professor", "sir", "dame", "rev", "reverend", "sen", "senator", "rep", "representative", "gov", "governor", "mayor", "superintendent", "chief", "president", "ceo", "director", "commissioner", "judge", "officer", "hon", "honorable", "councilman", "councilwoman", "councilmember", "assemblyman", "assemblywoman"}
_ORG_STOP = {"of", "the", "and", "for", "in", "on", "at", "to", "&", "a", "an"}
_ORG_SUFFIX = {"inc", "incorporated", "corp", "corporation", "co", "company", "llc", "ltd", "limited", "plc"}


def kind_of_id(i: Any) -> str | None:
    s = str(i or "")
    return "person" if s.startswith("PE") else "organisation" if s.startswith("OG") else None


def live(entries: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [e for e in entries if e.get("status") != "set aside" and not e.get("merged_into")]


def resolve(entries: Sequence[Mapping[str, Any]], i: Any) -> str | None:
    """An id followed through merges to the entry that now holds it."""
    by_id = {e.get("id"): e for e in entries}
    seen = set()
    while i in by_id and by_id[i].get("merged_into") and i not in seen:
        seen.add(i)
        i = by_id[i]["merged_into"]
    return i if i in by_id else None


def name_key(name: Any) -> str:
    """A name with case, punctuation, honorifics and a leading "the" taken off."""
    w = S.words(str(name or "").replace("-", " "))
    while w and w[0] in _HONORIFICS:
        w = w[1:]
    if w and w[0] == "the":
        w = w[1:]
    return " ".join(w)


def names_of(e: Mapping[str, Any]) -> list[str]:
    return [n for n in [e.get("name"), *(e.get("also_known_as") or [])] if isinstance(n, str) and n.strip()]


def find(entries: Sequence[Mapping[str, Any]], name: str, kind: str | None = None) -> str | None:
    """The standing entry this name already means (its name or a listed alias), if exactly one."""
    key = name_key(name)
    if not key:
        return None
    hits = [e["id"] for e in live(entries) if (kind is None or e.get("kind") == kind)
            and any(name_key(n) == key for n in names_of(e))]
    return hits[0] if len(hits) == 1 else None


def initials(name: str, keep_stop: bool) -> str:
    toks = [t for t in re.split(r"[\s\-–/]+", str(name or "")) if t]
    out = []
    for t in toks:
        w = re.sub(r"[^A-Za-z0-9]", "", t)
        if not w or w.lower() in _ORG_SUFFIX:
            continue
        if w.lower() in _ORG_STOP and not keep_stop:
            continue
        out.append(w[0].upper())
    return "".join(out)


def _acronym(name: str) -> str | None:
    t = re.sub(r"[.\s&]", "", str(name or ""))
    return t.upper() if re.fullmatch(r"[A-Z][A-Za-z]{1,9}", t) and sum(c.isupper() for c in t) >= max(2, len(t) - 1) else None


def _person_parts(name: str) -> tuple[list[str], str] | None:
    w = S.words(str(name or "").replace("-", " "))
    while w and w[0] in _HONORIFICS:
        w = w[1:]
    w = [x for x in w if x not in ("jr", "sr", "ii", "iii", "iv")]
    if not w:
        return None
    return w[:-1], w[-1]


def _one_edit(a: str, b: str) -> bool:
    """Whether two words differ by one letter changed, added or dropped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long = (a, b) if len(a) < len(b) else (b, a)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def _same_person(a: str, b: str) -> str | None:
    pa, pb = _person_parts(a), _person_parts(b)
    if pa and pb and len(pa[1]) >= SPELLING_MIN and len(pb[1]) >= SPELLING_MIN and _one_edit(pa[1], pb[1]):
        fa, fb = pa[0], pb[0]
        if not fa or not fb or fa[0][0] == fb[0][0]:
            return f"the surnames differ by one letter, which may be a spelling variant ({a} and {b})"
    if not pa or not pb or pa[1] != pb[1] or len(pa[1]) < 2:
        return None
    fa, fb = pa[0], pb[0]
    if not fa or not fb:
        return f"the same surname, and one gives no first name ({a} and {b})"
    x, y = fa[0], fb[0]
    if x == y:
        return f"the same first name and surname ({a} and {b})"
    if (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y)):
        return f"the same surname, and an initial that matches the first name ({a} and {b})"
    return None


def _same_org(a: str, b: str) -> str | None:
    ka, kb = name_key(a), name_key(b)
    for short, long in ((a, b), (b, a)):
        ac = _acronym(short)
        if ac and len(name_key(long).split()) >= 2 and ac in (initials(long, False), initials(long, True)):
            return f"{short} reads as the initials of {long}"
    if ka and kb and ka != kb:
        # One name inside the other counts only when the shorter is itself an organisation's name
        # ("Board of Education" in "the North Alder-Fenwick Board of Education"), not a place
        # that many organisations are named after.
        short, long, sk, lk = (a, b, ka, kb) if len(ka) <= len(kb) else (b, a, kb, ka)
        if len(sk.split()) >= 2 and f" {sk} " in f" {lk} " and S._ORG_MARK.search(short):
            return f"one name contains the other ({short} in {long})"
    return None


def _apart(rows: Iterable[Mapping[str, Any]] | None) -> set[frozenset]:
    return {frozenset(r["ids"]) for r in rows or [] if isinstance(r, Mapping) and isinstance(r.get("ids"), list) and len(r["ids"]) == 2}


def merge_candidates(entries: Sequence[Mapping[str, Any]], apart: Iterable[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Pairs of standing entries of the same kind that look like one, each with why. A pair a
    person kept apart is not proposed again. Never across a person and an organisation."""
    kept = _apart(apart)
    ev = live(entries)
    out = []
    for i, a in enumerate(ev):
        for b in ev[i + 1:]:
            if a.get("kind") != b.get("kind") or frozenset((a["id"], b["id"])) in kept:
                continue
            why = None
            na, nb = names_of(a), names_of(b)
            if name_key(a.get("name")) and name_key(a.get("name")) == name_key(b.get("name")):
                why = f"the same name ({a.get('name')})"
            elif any(name_key(x) == name_key(y) for x in na for y in nb if name_key(x)):
                x = next(x for x in na for y in nb if name_key(x) and name_key(x) == name_key(y))
                why = f"both are called {x}"
            else:
                test = _same_person if a.get("kind") == "person" else _same_org
                why = next((w for x in na for y in nb if (w := test(x, y))), None)
            if why:
                out.append({"ids": [a["id"], b["id"]], "kind": a.get("kind"), "why": why,
                            "says": f"Looks like the same {'person' if a.get('kind') == 'person' else 'organisation'}: "
                                    f"{a.get('name')} ({a['id']}) and {b.get('name')} ({b['id']}): {why}."})
    return out


def kind_clashes(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """A name recorded both as a person and as an organisation: not merged, shown."""
    ev = live(entries)
    out = []
    for i, a in enumerate(ev):
        for b in ev[i + 1:]:
            if a.get("kind") != b.get("kind") and name_key(a.get("name")) and name_key(a.get("name")) == name_key(b.get("name")):
                out.append({"ids": [a["id"], b["id"]], "says": f"{a.get('name')} is recorded both as a person ({a['id'] if a.get('kind') == 'person' else b['id']}) "
                                                              f"and as an organisation ({b['id'] if a.get('kind') == 'person' else a['id']}). They are kept apart; a person says which is right."})
    return out


def mentions(text: str, e: Mapping[str, Any]) -> bool:
    """Whether a text names an entry by its name or one of its aliases, word for word."""
    hay = " " + " ".join(S.words(text)) + " "
    return any(" " + " ".join(S.words(n)) + " " in hay for n in names_of(e) if S.words(n))


def named_in(events: Sequence[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """For each event, the standing entries its words or its passages name (by name or alias,
    word for word). Derived, so an event read before the cast was built still has its people."""
    keys = []
    standing = live(entries)
    every = [(e["id"], " " + " ".join(S.words(n)) + " ") for e in standing for n in names_of(e)]
    for e in standing:
        for n in names_of(e):
            w = S.words(n)
            # A one-word name counts only as an acronym (NAFSD), or as a person's only name in the
            # record: a town's name alone ("Fenwick") is in every name of everything there.
            one_ok = len(w) == 1 and len(w[0]) >= 3 and (_acronym(n) is not None or (e.get("kind") == "person" and n == e.get("name")))
            key = " " + " ".join(w) + " "
            # A name inside another entry's name ("North Alder" in "North Alder Fenwick School
            # District") is ambiguous, so it does not count on its own.
            inside_other = any(i != e["id"] and key in k and key != k for i, k in every)
            if (len(w) > 1 or one_ok) and not inside_other:
                keys.append((e["id"], key))
    out: dict[str, list[str]] = {}
    for ev in events:
        hay = " " + " ".join(S.words(" ".join([str(ev.get("what") or ""), *(str(x.get("passage") or "") for x in ev.get("sources") or [])]))) + " "
        out[str(ev.get("id"))] = list(dict.fromkeys(i for i, k in keys if k in hay))
    return out


def appears_with(entry_id: str, entries: Sequence[Mapping[str, Any]], events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Who appears with an entry: in the same events (as recorded) and named in the same
    passages. Each line carries the events and the sources, so a relationship can rest on them."""
    me = next((e for e in entries if e.get("id") == entry_id), None)
    if me is None:
        return []
    others = [e for e in live(entries) if e["id"] != entry_id]
    rows: dict[str, dict[str, Any]] = {}
    for ev in events:
        if ev.get("status") == "set aside" or ev.get("merged_into"):
            continue
        cast = {resolve(entries, c) for c in ev.get("cast") or []}
        if entry_id not in cast:
            continue
        for c in cast - {entry_id, None}:
            rows.setdefault(c, {"id": c, "events": [], "sources": []})["events"].append(ev["id"])
    passages = [*((s.get("source"), s.get("passage") or "") for s in me.get("sources") or []),
                *((s.get("source"), s.get("passage") or "") for ev in events if entry_id in {resolve(entries, c) for c in ev.get("cast") or []}
                  for s in ev.get("sources") or [])]
    for o in others:
        for source, text in passages:
            if mentions(text, o):
                r = rows.setdefault(o["id"], {"id": o["id"], "events": [], "sources": []})
                if source not in r["sources"]:
                    r["sources"].append(source)
    out = [r for r in rows.values() if r["id"] in {o["id"] for o in others}]
    out.sort(key=lambda r: (-(len(r["events"]) + len(r["sources"])), r["id"]))
    return out


def claims_about(e: Mapping[str, Any], claims: Iterable[Mapping[str, Any]], events: Sequence[Mapping[str, Any]],
                 entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Claims that name the entry, or that an event the entry is in cites; each with whether it
    may be adverse to them (``S.adverse_reading``: adverse, cannot-tell, not-adverse)."""
    via = {c for ev in events if ev.get("status") != "set aside" and e["id"] in {resolve(entries, x) for x in ev.get("cast") or []}
           for c in ev.get("claims") or []}
    out = []
    for c in claims:
        named = mentions(c.get("text") or "", e)
        if not named and c.get("id") not in via:
            continue
        reading, why = S.adverse_reading(c, parties=names_of(e))
        out.append({"claim": c.get("id"), "named": named, "via_event": c.get("id") in via, "adverse": reading, "why": why,
                    "set_aside": c.get("status") in S.SET_ASIDE})
    return out


def name_residue(claims: Iterable[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]],
                 events: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Names of possible people and organisations in claims (and names events give that no entry
    holds) that no standing entry covers, each with where it is."""
    keys = {name_key(n) for e in live(entries) for n in names_of(e)}
    def covered(n: str) -> bool:
        nk = name_key(n)
        return nk in keys or any(k and len(k.split()) >= 2 and f" {k} " in f" {nk} " for k in keys) \
            or (len(nk.split()) >= 2 and any(f" {nk} " in f" {k} " for k in keys))
    out: dict[str, dict[str, Any]] = {}
    for c in claims:
        if c.get("status") in S.SET_ASIDE:
            continue
        for n in S._party_candidates(c.get("text") or ""):
            n = re.sub(r"(’s|'s)$", "", n).strip()
            if len(name_key(n)) < 2 or covered(n):
                continue
            row = out.setdefault(name_key(n), {"name": n, "claims": [], "events": []})
            if c.get("id") not in row["claims"]:
                row["claims"].append(c.get("id"))
    for ev in events:
        if ev.get("status") == "set aside" or ev.get("merged_into"):
            continue
        for n in ev.get("names") or []:
            if covered(n):
                continue
            row = out.setdefault(name_key(n), {"name": n, "claims": [], "events": []})
            if ev.get("id") not in row["events"]:
                row["events"].append(ev["id"])
    return sorted(out.values(), key=lambda r: (-(len(r["claims"]) + len(r["events"])), r["name"].lower()))


HOLD_SAYS = {
    "sensitive": "The sources show this to be a {s}: whether and how they are named is a person's call",
    "adverse-private": "A {s} who appears in something unfavourable: whether and how they are named is a person's call",
}


def adverse_contexts(e: Mapping[str, Any], claims: Iterable[Mapping[str, Any]], events: Sequence[Mapping[str, Any]],
                     entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Events and claims about the entry that may be unfavourable to them."""
    out = []
    for ev in events:
        if ev.get("status") == "set aside" or ev.get("merged_into"):
            continue
        if e["id"] in {resolve(entries, c) for c in ev.get("cast") or []} or mentions(ev.get("what") or "", e):
            reading, why = S.adverse_reading({"text": ev.get("what") or ""}, parties=names_of(e))
            if reading != "not-adverse":
                out.append({"event": ev["id"], "adverse": reading, "why": why})
    for c in claims_about(e, claims, events, entries):
        if c["adverse"] != "not-adverse" and not c["set_aside"]:
            out.append({"claim": c["claim"], "adverse": c["adverse"], "why": c["why"]})
    return out


def holds(e: Mapping[str, Any], *, adverse: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, str]]:
    s = e.get("sensitivity")
    if s not in PROTECTED:
        return []
    code = "adverse-private" if adverse else "sensitive"
    return [{"code": code, "says": HOLD_SAYS[code].format(s=s) + "."}]


RANK = {"adverse-private": 0, "sensitive": 1, "kind-clash": 2, "merge": 3}


def exceptions(entries: Sequence[Mapping[str, Any]], merges: Sequence[Mapping[str, Any]], clashes: Sequence[Mapping[str, Any]],
               adverse: Mapping[str, Sequence[Mapping[str, Any]]], cap: int = 10) -> dict[str, Any]:
    """What waits on a person: a protected entry (first if it is in something unfavourable),
    a name recorded as both kinds, and candidate merges. Ranked and capped."""
    items = []
    for e in live(entries):
        h = holds(e, adverse=adverse.get(e["id"]) or [])
        if h and not (e.get("ruled") and e.get("status") == "kept" and not adverse.get(e["id"])):
            items.append({"code": h[0]["code"], "ids": [e["id"]], "says": f"{e.get('name')} ({e['id']}): {h[0]['says']}"})
    items += [{"code": "kind-clash", "ids": c["ids"], "says": c["says"]} for c in clashes]
    items += [{"code": "merge", "ids": m["ids"], "says": m["says"]} for m in merges]
    items.sort(key=lambda i: (RANK.get(i["code"], 9), i["ids"][0]))
    return {"open": min(len(items), cap), "cap": cap, "overflow": max(0, len(items) - cap), "items": items[:cap]}
