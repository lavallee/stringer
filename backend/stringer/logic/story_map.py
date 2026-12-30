"""The story map: one graph computed from the notebook and the story records.

It is computed from flip's snapshot, the story records (reader questions, the outline) and the
notebook's figures, never stored, and rebuilt whenever either side changes. It answers three
working questions:

    gaps       what is missing, ranked, each with the kind of reporting that would close it
    standing   what can be built upon, and what was found that nothing uses yet
    nodes      every reader question, question, claim, source, beat and figure, with its standing

Edges point from what depends to what it rests on, so "what X rests on" is every node reachable
forward from X, and "what depends on X" is every node reachable backward.

JavaScript export -> Python name
    ROUTES          ROUTES
    KINDS           KINDS
    GAP_TYPES       GAP_TYPES
    beatId          beat_id
    figureId        figure_id
    evidenceOf      evidence_of
    buildMap        build_map(spec)     spec is the JS argument object {snap, story, figures, notes}
    walk            walk                returns a list in the order JS's Set would iterate
    gapPrompt       gap_prompt
    toTG            to_tg
    toMermaid       to_mermaid
"""

from __future__ import annotations

import re
from functools import cmp_to_key
from typing import Any

from ._jscompat import (
    DOT, UNDEFINED, WS, coalesce, get, is_number, join, js_str, natural, nullish, obj, same, trim,
    trim_end, truthy, uniq, utf16_len, utf16_slice,
)
from .claim_review import adverse_finding, can_establish
from .story import SET_ASIDE

_t = js_str

#: flip's assignment routes (`flip question assign --route`), in a reporter's words.
ROUTES: dict[str, str] = {
    "records": "Trace a record",
    "interview": "Interview a witness",
    "response": "Seek the subject's response",
    "replicate": "Reproduce the result",
    "rival": "Test a rival explanation",
}

#: Node kinds in lane order, left to right: the story's end, the audience's, then the evidence.
KINDS: list[dict[str, str]] = [
    {"kind": "beat", "label": "Outline beats"},
    {"kind": "figure", "label": "Figures"},
    {"kind": "reader", "label": "Reader questions"},
    {"kind": "question", "label": "Questions"},
    {"kind": "claim", "label": "Claims"},
    {"kind": "source", "label": "Sources"},
]

#: Gap types, most urgent first. `weight` is the base rank; specifics add to it.
GAP_TYPES: dict[str, dict[str, Any]] = {
    "beat-unestablished": {"weight": 90, "label": "Beat rests on an unestablished claim"},
    "missing-record": {"weight": 85, "label": "Points at something the notebook does not hold"},
    "rq-unanswered": {"weight": 80, "label": "Reader question nothing answers"},
    "rq-unverified": {"weight": 70, "label": "Reader question answered only by unverified claims"},
    "single-source": {"weight": 65, "label": "Load-bearing claim on a single source"},
    "unchecked-sources": {"weight": 50, "label": "Claim on sources no person has opened, or ungraded"},
    "underived-number": {"weight": 45, "label": "Number without a recorded derivation"},
    "nothing-established": {"weight": 60, "label": "Nothing is established yet"},
    "question-no-evidence": {"weight": 40, "label": "Open question with no evidence notes"},
}

_natural_key = cmp_to_key(natural)
_WS_RUN = re.compile(rf"[{WS}]+")


def _list(v: Any) -> Any:
    return coalesce(v, [])


def _len(v: Any) -> int:
    """``v?.length`` as a number, 0 when there is none."""
    return len(v) if isinstance(v, (list, str)) else 0


def _uniq(xs: Any) -> list[Any]:
    return uniq(x for x in xs if truthy(x))


def _clip(s: Any, n: int = 90) -> str:
    t = trim(_WS_RUN.sub(" ", js_str(coalesce(s, ""))))
    return trim_end(utf16_slice(t, 0, n - 1)) + "…" if utf16_len(t) > n else t


def _list_words(ids: list[Any]) -> str:
    if len(ids) <= 1:
        return join(ids, "")
    return join(ids[:-1], ", ") + " and " + _t(ids[-1])


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (one + 's' if many is None else many)}"


def beat_id(projection: Any, beat: Any) -> str:
    """A beat is only unique within its projection, so its node id carries both."""
    return f"{_t(projection)}/{_t(beat)}"


def figure_id(id: Any) -> str:
    return f"fig:{_t(id)}"


def _ref_id(c: Any) -> str:
    return js_str(get(c, "ref")).split("§")[0]


def evidence_of(claim: dict[str, Any]) -> list[Any]:
    """The sources a claim cites as evidence (not the ones it is merely about)."""
    cited = [_ref_id(c) for c in _list(get(claim, "citations")) if not same(get(c, "role"), "subject")]
    return _uniq([*_list(get(claim, "sources")), *cited])


def _subjects_of(claim: dict[str, Any]) -> list[Any]:
    cited = [_ref_id(c) for c in _list(get(claim, "citations")) if same(get(c, "role"), "subject")]
    evidence = evidence_of(claim)
    return [x for x in _uniq([*_list(get(claim, "about")), *cited]) if x not in evidence]


def _claim_standing(c: dict[str, Any]) -> dict[str, Any]:
    status = get(c, "status")
    if status in SET_ASIDE:
        return {"tone": "aside", "label": f"set aside ({_t(status)})", "state": "set aside"}
    if can_establish(c):
        return {"tone": "bank", "label": "established", "state": "established"}
    if same(status, "verified"):
        return {"tone": "play", "label": "recorded as verified, but " + re.sub(r"\.\Z", "", adverse_finding(c).lower(), count=1), "state": "in play"}
    return {"tone": "play", "label": f"in play ({_t(status)})", "state": "in play"}


def _opened_by(source: dict[str, Any], opened: Any) -> str:
    """Who has opened a source: a person, only the agent, or nobody."""
    reads = _list(get(source, "read_by"))
    if truthy(get(opened, get(source, "id"))) or any(js_str(get(r, "actor")).startswith("human:") for r in reads):
        return "person"
    if len(reads):
        return "agent"
    return "nobody"


def _source_standing(s: dict[str, Any], opened: Any) -> dict[str, Any]:
    grade = coalesce(get(s, "grade"), "?")
    who = _opened_by(s, opened)
    read = "opened by a person" if who == "person" else "read only by the agent" if who == "agent" else "nobody has opened it"
    tone = "query" if same(grade, "?") else "bank" if same(grade, "A") or same(grade, "B") else "aside" if same(grade, "D") else "plain"
    label = ("ungraded" if same(grade, "?") else "grade " + _t(grade)) + " · " + read
    return {"tone": tone, "label": label, "grade": grade, "opened": who}


_CLAIM_ID = re.compile(r"\bC[0-9]+\b", re.ASCII)


def _cited_claims(q: dict[str, Any], answers: Any, claim_ids: set[Any]) -> list[str]:
    """Claim ids a question's recorded answer or evidence notes mention, limited to ones that exist."""
    text = join([coalesce(get(q, "answer"), get(answers, get(q, "id")), ""), *[coalesce(get(n, "text"), "") for n in _list(get(q, "evidence"))]], "\n")
    return [x for x in _uniq(m.group(0) for m in _CLAIM_ID.finditer(text)) if x in claim_ids]


def build_map(spec: dict[str, Any]) -> dict[str, Any]:
    """Build the map.

    `snap` is a flip snapshot as the server holds it (with `opened`); `story` is `readStory(root)`;
    `figures` is `[{id, title, sources}]`; `notes` are things the caller could not read, passed
    through so the view can say so.
    """
    snap = get(spec, "snap")
    story = get(spec, "story")
    story = {} if story is UNDEFINED else story
    figures = get(spec, "figures")
    figures = [] if figures is UNDEFINED else figures
    notes = get(spec, "notes")
    notes = [] if notes is UNDEFINED else notes
    claims = _list(get(snap, "claims"))
    sources = _list(get(snap, "sources"))
    questions = _list(get(snap, "questions"))
    reader_questions = _list(get(story, "readerQuestions"))
    projections = _list(get(story, "projections"))
    nodes: dict[Any, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []

    def add(node: dict[str, Any]) -> None:
        nodes[node.get("id", UNDEFINED)] = node

    def edge(frm: Any, to: Any, kind: str, label: str) -> None:
        if to not in nodes:
            missing.append({"from": frm, "to": to, "kind": kind})
            return
        if not any(same(e.get("from", UNDEFINED), frm) and same(e["to"], to) and e["kind"] == kind for e in edges):
            edges.append(obj({"id": f"{_t(frm)}>{_t(to)}:{kind}", "from": frm, "to": to, "kind": kind, "label": label}))

    claim_by_id = {get(c, "id"): c for c in claims}
    claim_ids = set(claim_by_id)
    for s in sources:
        add(obj({"id": get(s, "id"), "kind": "source", "text": coalesce(get(s, "title"), get(s, "id")), "standing": _source_standing(s, get(snap, "opened"))}))
    for c in claims:
        standing = {**_claim_standing(c), "load_bearing": truthy(get(c, "load_bearing")), "value": coalesce(get(c, "value"), None), "unit": coalesce(get(c, "unit"), None)}
        add(obj({"id": get(c, "id"), "kind": "claim", "text": get(c, "text"), "standing": standing}))
    for q in questions:
        status = get(q, "status")
        tone = "bank" if same(status, "answered") else "play" if same(status, "open") else "plain"
        add(obj({"id": get(q, "id"), "kind": "question", "text": get(q, "text"), "standing": obj({"tone": tone, "label": status, "status": status, "notes": len(_list(get(q, "evidence")))})}))
    for f in figures:
        add(obj({"id": figure_id(get(f, "id")), "kind": "figure", "text": coalesce(get(f, "title"), get(f, "id")), "figure": get(f, "id"), "standing": {"tone": "plain", "label": _plural(len(_list(get(f, "sources"))), "source")}}))
    for rq in reader_questions:
        add(obj({"id": get(rq, "id"), "kind": "reader", "text": get(rq, "text"), "audience": coalesce(get(rq, "audience"), None), "standing": {"tone": "query", "label": "unanswered", "coverage": "unanswered"}}))
    for p in projections:
        for b in _list(get(p, "beats")):
            says, fn = get(b, "says"), get(b, "function")
            text = says if truthy(says) else fn if truthy(fn) else get(b, "id")
            add(obj({"id": beat_id(get(p, "id"), get(b, "id")), "kind": "beat", "text": text, "projection": get(p, "id"), "beat": get(b, "id"), "function": coalesce(fn, None), "standing": {"tone": "query", "label": "", "ready": False}}))

    # Edges, after every node exists so an edge to an unknown id is noticed rather than drawn.
    for c in claims:
        cited = {_ref_id(x): get(x, "role") for x in _list(get(c, "citations"))}
        for id in evidence_of(c):
            role = cited.get(id)
            edge(get(c, "id"), id, "rests-on", f"rests on ({_t(role)})" if truthy(role) and not same(role, "evidence") else "rests on")
        for id in _subjects_of(c):
            edge(get(c, "id"), id, "about", "is about")
        for id in _list(get(c, "derives_from")):
            edge(get(c, "id"), id, "derives-from", "derives from")
    # flip does not record which question a claim serves. A question's answer or notes may name
    # the claim; otherwise a claim that rests on a source the question's notes drew on is linked
    # as sharing its evidence, marked as inferred. Sources the notes cite that no such claim
    # rests on are linked to the question directly.
    for q in questions:
        qid = get(q, "id")
        cites = _cited_claims(q, get(snap, "answers"), claim_ids)
        for id in cites:
            edge(qid, id, "cites", "cites")
        noted = [x for x in _uniq(x for n in _list(get(q, "evidence")) for x in _list(get(n, "sources"))) if x in nodes]
        reached: dict[Any, None] = {}
        for c in claims:
            shared = [x for x in evidence_of(c) if x in noted]
            if not shared:
                continue
            for x in shared:
                reached[x] = None
            if get(c, "id") not in cites:
                edges.append(obj({"id": f"{_t(qid)}>{_t(get(c, 'id'))}:shares", "from": qid, "to": get(c, "id"), "kind": "shares", "label": "shares evidence with", "inferred": True}))
        for cid in cites:
            for x in evidence_of(claim_by_id[cid]):
                reached[x] = None
        for x in noted:
            if x not in reached:
                edge(qid, x, "noted", "evidence from")
    for f in figures:
        for id in _list(get(f, "sources")):
            edge(figure_id(get(f, "id")), id, "draws-on", "draws on")
    for rq in reader_questions:
        if truthy(get(rq, "question")):
            edge(get(rq, "id"), rq["question"], "pursued-by", "pursued by")
        for id in _list(get(rq, "claims")):
            edge(get(rq, "id"), id, "answered-by", "answered by")
    for p in projections:
        for b in _list(get(p, "beats")):
            bid = beat_id(get(p, "id"), get(b, "id"))
            for c in _list(get(b, "claims")):
                edge(bid, c, "rests-on", "rests on")
            for rq in _list(get(b, "reader_questions")):
                edge(bid, rq, "answers", "answers")
            if truthy(get(b, "figure")):
                edge(bid, figure_id(b["figure"]), "shown-by", "shown by")

    def out(id: Any) -> list[dict[str, Any]]:
        return [e for e in edges if same(e.get("from", UNDEFINED), id)]

    def into(id: Any) -> list[dict[str, Any]]:
        return [e for e in edges if same(e["to"], id)]

    def state_of(id: Any) -> Any:
        return get(get(nodes.get(id), "standing"), "state")

    def is_established(id: Any) -> bool:
        return same(state_of(id), "established")

    # Reader question coverage: the claims linked to it directly and through the beats that answer it.
    rq_claims: dict[Any, list[Any]] = {}
    for rq in reader_questions:
        rid = get(rq, "id")
        direct = [e["to"] for e in out(rid) if e["kind"] == "answered-by"]
        via_beats = [x["to"] for e in into(rid) if e["kind"] == "answers" for x in out(e.get("from", UNDEFINED)) if x["kind"] == "rests-on" and x["to"] in claim_ids]
        every = _uniq([*direct, *via_beats])
        live = [x for x in every if not same(state_of(x), "set aside")]
        rq_claims[rid] = every
        node = nodes[rid]
        established = [x for x in live if is_established(x)]
        if established:
            node["standing"] = {"tone": "bank", "label": f"answered by {_list_words(established)}", "coverage": "answered", "claims": every}
        elif live:
            node["standing"] = {"tone": "play", "label": f"only unverified claims: {_list_words(live)}", "coverage": "unverified", "claims": every}
        else:
            node["standing"] = {"tone": "query", "label": "its claims are set aside" if every else "nothing answers it yet", "coverage": "unanswered", "claims": every}
    # Beats are ready only when every claim they rest on is established.
    for n in nodes.values():
        if n.get("kind") != "beat":
            continue
        rests = [e["to"] for e in out(n.get("id", UNDEFINED)) if e["kind"] == "rests-on"]
        not_yet = [x for x in rests if not is_established(x)]
        if not rests:
            n["standing"] = {"tone": "query", "label": "rests on no claim yet", "ready": False, "claims": []}
        elif not_yet:
            n["standing"] = {"tone": "play", "label": f"waiting on {_list_words(not_yet)}", "ready": False, "claims": rests}
        else:
            n["standing"] = {"tone": "bank", "label": "ready to draft", "ready": True, "claims": rests}

    # What each claim is used by: beats, reader questions, and other claims built on it.
    def used_by(id: Any) -> list[Any]:
        return sorted(_uniq(e.get("from", UNDEFINED) for e in into(id)), key=_natural_key)

    def story_use(id: Any) -> list[Any]:
        return [x for x in walk(edges, id, "down") if get(nodes.get(x), "kind") in ("beat", "reader")]

    def in_story(id: Any) -> bool:
        return any(same(get(nodes.get(e.get("from", UNDEFINED)), "kind"), "beat") for e in into(id))

    # ---- gaps ------------------------------------------------------------------------------
    gaps: list[dict[str, Any]] = []

    def gap(type: str, ids: list[Any], text: str, route: Any, extra: dict[str, Any] | None = None) -> None:
        extra = extra or {}
        g = {
            "key": f"{type}:{_t(ids[0] if ids else UNDEFINED)}", "type": type, "label": GAP_TYPES[type]["label"], "ids": _uniq(ids),
            "text": text, "route": route, "routeLabel": ROUTES[route] if truthy(route) else None,
            "weight": GAP_TYPES[type]["weight"] + coalesce(extra.get("boost"), 0),
        }
        g.update(extra)
        g.pop("boost", None)
        g["prompt"] = gap_prompt(g)
        gaps.append(g)

    source_by_id = {get(s, "id"): s for s in sources}
    # The reporting that would settle a claim: test its rival, reproduce what was computed from
    # data, or else trace the record.
    data_kinds = ("dataset", "file")

    def check_route(c: Any) -> str:
        if c is None:
            raise TypeError("Cannot read properties of undefined (reading 'rivals')")
        if _len(get(c, "rivals")):
            return "rival"
        evidence = [source_by_id[x] for x in evidence_of(c) if source_by_id.get(x) is not None]
        computed = not nullish(get(c, "value")) and not _len(get(c, "derives_from"))
        if computed or (evidence and all(get(s, "kind") in data_kinds or js_str(get(s, "id")).startswith("F") for s in evidence)):
            return "replicate"
        return "records"

    for m in missing:
        subject = f"Beat {_t(m['from'])}" if same(get(nodes.get(m["from"]), "kind"), "beat") else m["from"]
        target = f'figure "{m["to"][4:]}"' if isinstance(m["to"], str) and m["to"].startswith("fig:") else m["to"]
        gap("missing-record", [m["from"], m["to"]], f"{_t(subject)} points at {_t(target)}, which the notebook does not hold.", None, {"key": f"missing-record:{_t(m['from'])}>{_t(m['to'])}"})
    for n in list(nodes.values()):
        if n.get("kind") != "beat":
            continue
        for id in n["standing"]["claims"]:
            if is_established(id):
                continue
            c = claim_by_id.get(id)
            aside = same(state_of(id), "set aside")
            route = "records" if aside else check_route(c)
            nb, np_ = _t(get(n, "beat")), _t(get(n, "projection"))
            if aside:
                text = f"Beat {nb} in {np_} rests on {_t(id)}, which has been set aside ({_t(get(c, 'status'))}); the beat needs another footing."
            else:
                label = re.sub(rf"^in play \(({DOT}*)\)\Z", r"still \1", js_str(get(nodes[id]["standing"], "label")), count=1)
                text = f"Beat {nb} in {np_} rests on {_t(id)}, which is not established: it is {label}."
            gap("beat-unestablished", [n.get("id", UNDEFINED), id], text, route, {"key": f"beat-unestablished:{_t(n.get('id', UNDEFINED))}>{_t(id)}", "boost": 5 if aside else 0})
    for rq in reader_questions:
        rid = get(rq, "id")
        node = nodes[rid]
        question = get(rq, "question")
        pursued = question if truthy(question) and question in nodes else None
        coverage = node["standing"]["coverage"]
        if coverage == "unanswered":
            if truthy(pursued):
                text = f'{_t(rid)} is pursued by {_t(pursued)}, but no claim answers it yet: "{_clip(get(rq, "text"), 80)}"'
            else:
                text = f'Nothing in the notebook pursues or answers {_t(rid)}: "{_clip(get(rq, "text"), 80)}"'
            gap("rq-unanswered", [rid, *([pursued] if truthy(pursued) else [])], text, "records", {"boost": 5 if any(e["kind"] == "answers" for e in into(rid)) else 0})
        elif coverage == "unverified":
            live = [x for x in rq_claims[rid] if same(state_of(x), "in play")]
            routes = [check_route(claim_by_id.get(x)) for x in live]
            route = "rival" if "rival" in routes else "replicate" if all(r == "replicate" for r in routes) else "records"
            gap("rq-unverified", [rid, *live], f"{_t(rid)} is answered only by claims that are not established: {_list_words(live)}.", route)
    for c in claims:
        cid = get(c, "id")
        st = nodes[cid]["standing"]
        if same(st.get("state"), "set aside"):
            continue
        used = story_use(cid)
        beat = in_story(cid)
        load_bearing = truthy(get(c, "load_bearing")) or beat
        evidence = [x for x in evidence_of(c) if x in nodes]
        corroboration = get(c, "corroboration")
        independent = min(corroboration, len(evidence)) if is_number(corroboration) else len(evidence)
        if load_bearing and independent <= 1:
            why = "is load-bearing" if truthy(get(c, "load_bearing")) else "carries a beat"
            if len(evidence) == 0:
                text = f"{_t(cid)} {why} and rests on no source."
            elif len(evidence) == 1:
                text = f"{_t(cid)} {why} and rests on a single source, {_t(evidence[0])}."
            else:
                text = f"{_t(cid)} {why}; it cites {_list_words(evidence)}, but flip counts {'none' if independent == 0 else 'only one'} as independent."
            # A second, independent witness: a record for what a person said, a person for what a record says.
            only = source_by_id.get(evidence[0]) if len(evidence) == 1 else None
            spoken = only is not None and (same(get(only, "kind"), "transcript") or js_str(get(only, "id")).startswith("T"))
            gap("single-source", [cid, *evidence], text, "records", {"also": [] if spoken else ["interview"], "boost": 10 if beat else 0})
        # Sources nobody has looked at. A pointer is not a check, but on an in-play claim nobody is
        # leaning on it yet, so it is only a gap once something is built on the claim.
        unopened = [x for x in evidence if not same(get(nodes[x]["standing"], "opened"), "person")]
        never_read = [x for x in evidence if same(get(nodes[x]["standing"], "opened"), "nobody")]
        ungraded = [x for x in evidence if same(get(nodes[x]["standing"], "grade"), "?")]
        established = same(st.get("state"), "established")
        built_on = established or load_bearing or len(used) > 0
        if (built_on and unopened) or never_read or ungraded:
            parts = []
            agent_only = [x for x in unopened if x not in never_read]
            if never_read:
                parts.append(f"nobody has opened {_list_words(never_read)}")
            if built_on and agent_only:
                parts.append(f"only the agent has read {_list_words(agent_only)}")
            if ungraded:
                parts.append(f"{_list_words(ungraded)} {'is' if len(ungraded) == 1 else 'are'} ungraded")
            if established:
                why = "is established"
            elif truthy(get(c, "load_bearing")):
                why = "is load-bearing"
            elif beat:
                why = "carries a beat"
            elif used:
                used.sort(key=_natural_key)
                why = f"answers {_list_words(used)}"
            else:
                why = None
            lead = f"{_t(cid)} {why}, but" if why else f"For {_t(cid)},"
            if parts:
                boost = (15 if established else 0) + (10 if (used or beat) else 0) + (5 if never_read else 0)
                gap("unchecked-sources", [cid, *_uniq([*(unopened if built_on else never_read), *ungraded])], f"{lead} {'; '.join(parts)}.", "records", {"boost": boost})
        value = get(c, "value")
        if (not nullish(value) and trim(js_str(value)) != "" and not len(_list(get(c, "derives_from"))) and not len(_list(get(c, "tests")))
                and cid not in _list(get(story, "derived"))):
            unit = get(c, "unit")
            unit_s = " " + _t(unit) if truthy(unit) else ""
            gap("underived-number", [cid], f"{_t(cid)} carries the number {_t(value)}{unit_s}, but neither the claims it is computed from nor a test reproducing it is recorded.", "replicate",
                {"boost": (10 if load_bearing else 0) + (5 if used else 0)})
    for q in questions:
        qid = get(q, "id")
        if not same(get(q, "status"), "open") or len(_list(get(q, "evidence"))) or truthy(coalesce(get(q, "answer"), get(get(snap, "answers"), qid))):
            continue
        pursues = [e.get("from", UNDEFINED) for e in into(qid) if e["kind"] == "pursued-by"]
        though = f", though {_list_words(pursues)} depends on it" if pursues else ""
        gap("question-no-evidence", [qid, *pursues], f'{_t(qid)} is open and has no evidence notes yet{though}: "{_clip(get(q, "text"), 80)}"', "records", {"boost": 10 if pursues else 0})
    # A notebook can have every record in order and still nothing to build on: claims in play and
    # none a person has ruled established. That is the first thing to say, not something to omit.
    claim_nodes = [n for n in nodes.values() if n.get("kind") == "claim"]
    in_play = [n for n in claim_nodes if same(n["standing"].get("state"), "in play")]
    if in_play and not any(same(n["standing"].get("state"), "established") for n in claim_nodes):
        open_ = [get(q, "id") for q in questions if same(get(q, "status"), "open")]
        verb = "is" if len(in_play) == 1 else "are"
        gap("nothing-established", [*open_, *[n.get("id", UNDEFINED) for n in in_play]][:12],
            f"No claim is established yet: {len(in_play)} {verb} in play. Nothing can be built on until a person rules on them; start with the ones the answer leans on.", None)

    def by_rank(a: dict[str, Any], b: dict[str, Any]) -> int:
        d = b["weight"] - a["weight"]
        if d:
            return -1 if d < 0 else 1
        first_a = a["ids"][0] if a["ids"] else UNDEFINED
        first_b = b["ids"][0] if b["ids"] else UNDEFINED
        return natural(first_a, first_b) or natural(a["key"], b["key"])

    gaps.sort(key=cmp_to_key(by_rank))
    for i, g in enumerate(gaps):
        g["rank"] = i + 1
    gap_ids = [x for g in gaps for x in g["ids"]]
    for n in nodes.values():
        n["gap"] = n.get("id", UNDEFINED) in gap_ids

    # ---- what can be built upon ------------------------------------------------------------
    has_story = len(reader_questions) > 0 or any(n.get("kind") == "beat" for n in nodes.values())
    established_list = [
        obj({"id": get(c, "id"), "text": get(c, "text"), "usedBy": used_by(get(c, "id")), "story": sorted(story_use(get(c, "id")), key=_natural_key)})
        for c in claims if is_established(get(c, "id"))
    ]
    unused = [obj({"id": e.get("id", UNDEFINED), "text": e.get("text", UNDEFINED), "usedBy": e["usedBy"]}) for e in established_list if not e["story"]] if has_story else []
    uncited = [
        {"id": get(s, "id"), "text": coalesce(get(s, "title"), get(s, "id")), "noted": any(e["kind"] == "noted" for e in into(get(s, "id")))}
        for s in sources if not any(e["kind"] in ("rests-on", "about", "draws-on") for e in into(get(s, "id")))
    ]
    say = []
    if not len(claims):
        say.append("The notebook has no claims yet, so nothing can be built on.")
    elif not established_list:
        say.append(f"None of the {_plural(len(claims), 'claim')} is established yet; nothing can be built on until a person banks one.")
    else:
        say.append(f"{_plural(len(established_list), 'claim')} {'is' if len(established_list) == 1 else 'are'} established.")
    if not has_story and established_list:
        say.append("There are no reader questions or outline yet, so it cannot be said which findings go unused.")
    if unused:
        say.append(f"{_plural(len(unused), 'established claim')} {'is' if len(unused) == 1 else 'are'} used by no reader question or beat. What the reporting found that nobody asked about is often the real story.")
    if uncited:
        say.append(f"{_plural(len(uncited), 'source')} {'is' if len(uncited) == 1 else 'are'} cited by no claim or figure.")

    kind_order = [k["kind"] for k in KINDS]

    def kind_index(n: dict[str, Any]) -> int:
        return kind_order.index(n["kind"]) if n.get("kind") in kind_order else -1

    def by_lane(a: dict[str, Any], b: dict[str, Any]) -> int:
        d = kind_index(a) - kind_index(b)
        return d if d else natural(a.get("id", UNDEFINED), b.get("id", UNDEFINED))

    every = sorted(nodes.values(), key=cmp_to_key(by_lane))

    def count(kind: str) -> int:
        return len([n for n in every if n.get("kind") == kind])

    counts = {
        "nodes": len(every),
        "edges": len(edges),
        "gaps": len(gaps),
        "readerQuestions": count("reader"),
        "answered": len([rq for rq in reader_questions if nodes[get(rq, "id")]["standing"]["coverage"] == "answered"]),
        "questions": count("question"),
        "claims": len(claims),
        "established": len(established_list),
        "inPlay": len([c for c in claims if same(state_of(get(c, "id")), "in play")]),
        "setAside": len([c for c in claims if same(state_of(get(c, "id")), "set aside")]),
        "sources": len(sources),
        "beats": count("beat"),
        "ready": len([n for n in every if n.get("kind") == "beat" and truthy(n["standing"].get("ready"))]),
        "figures": count("figure"),
    }
    return {"nodes": every, "edges": edges, "gaps": gaps, "standing": {"established": established_list, "unused": unused, "uncited": uncited, "summary": " ".join(say)}, "counts": counts, "notes": notes}


def walk(edges: list[dict[str, Any]], id: Any, way: str = "up") -> list[Any]:
    """Every node reachable from `id`: 'up' follows what it rests on, 'down' what depends on it."""
    seen: dict[Any, None] = {}
    stack = [id]
    while stack:
        at = stack.pop()
        for e in edges:
            frm, to = (get(e, "from"), get(e, "to")) if way == "up" else (get(e, "to"), get(e, "from"))
            if same(frm, at) and to not in seen and not same(to, id):
                seen[to] = None
                stack.append(to)
    return list(seen)


_HOW = {
    "default": "Find what would close it, using the notebook's sources and new ones you capture.",
    "unchecked-sources": "Closing this needs a person to open the sources. Prepare that: for each source, quote the passage the claim rests on and say where it sits in the capture, and for any ungraded source propose a grade with reasons.",
    "underived-number": "Reproduce the number from the held sources, show the calculation step by step, and say whether it holds. If it rests on other claims, name them so the derivation can be recorded.",
    "missing-record": "Find out whether the id was renumbered, merged or removed, and say what the record should point at instead. Do not edit the story files.",
    "single-source": "Look for a second, independent source: a record that confirms what a person said, or a person placed to confirm what a record says. Say how each candidate is independent of the claim's current source.",
}


def gap_prompt(g: dict[str, Any]) -> str:
    """What a gap asks of the agent. The agent reports and proposes; a person rules."""
    route = get(g, "route")
    route_s = f" Suggested route: {_t(route)} ({ROUTES[route].lower()})." if truthy(route) else ""
    ids = " ".join(f"[{_t(x)}]" for x in g["ids"])
    how = _HOW.get(get(g, "type"), _HOW["default"])
    return (
        f"Work this gap from the story map: {_t(get(g, 'text'))}{route_s} Involved: {ids}. {how} Report what you found with ids in brackets and what you could not establish."
        f" If closing it needs a person to act (a records request, an interview, a request for response), propose a reporting assignment with flip question assign --route {_t(coalesce(route, 'records'))} rather than acting."
        " Do not verify, bank or set aside any claim; that ruling is the reporter's."
    )


# ---- exports --------------------------------------------------------------------------------


def _key_of(id: Any) -> str:
    return f"stringer:{_t(id)}"


def to_tg(map: dict[str, Any]) -> dict[str, Any]:
    """Engine-neutral graph JSON. Keys derive from ids, so a re-export upserts in place."""
    kinds = {get(n, "kind") for n in map["nodes"]}
    nodes = []
    for n in map["nodes"]:
        kind = get(n, "kind")
        standing = get(n, "standing")
        label = get(standing, "label")
        shown = get(n, "figure") if same(kind, "figure") else get(n, "id")
        refs = [get(n, "projection") if same(kind, "beat") else None, get(n, "beat") if same(kind, "beat") else get(n, "figure") if same(kind, "figure") else get(n, "id")]
        nodes.append({
            "key": _key_of(get(n, "id")),
            "text": f"{_t(shown)} · {_clip(get(n, 'text'), 80)}",
            "group": f"stringer:kind:{_t(kind)}",
            "meta": obj({"detail": f"{_t(label)}{'. ' if truthy(label) else ''}{_t(get(n, 'text'))}", "refs": [r for r in refs if truthy(r)], "tone": get(standing, "tone"), "gap": truthy(get(n, "gap"))}),
        })
    return {
        "tg": 1,
        "groups": [{"key": f"stringer:kind:{k['kind']}", "label": k["label"]} for k in KINDS if k["kind"] in kinds],
        "nodes": nodes,
        "edges": [obj({"key": f"stringer:{_t(get(e, 'from'))}>{_t(get(e, 'to'))}:{_t(get(e, 'kind'))}", "from": _key_of(get(e, "from")), "to": _key_of(get(e, "to")), "label": get(e, "label")}) for e in map["edges"]],
    }


def _sid(id: Any) -> str:
    # JS replaces each UTF-16 code unit, so a character outside the BMP becomes two underscores.
    return "n_" + "".join(c if ("A" <= c <= "Z" or "a" <= c <= "z" or "0" <= c <= "9") else "__" if ord(c) > 0xFFFF else "_" for c in js_str(id))


def _esc(s: Any) -> str:
    out = js_str(s).replace('"', "#quot;")
    out = re.sub(r"[<>]", " ", out)
    return re.sub(r"[\[\]{}|]", " ", out)


def to_mermaid(map: dict[str, Any]) -> str:
    """A Mermaid flowchart of the same graph, for pasting into anything that renders Mermaid."""
    lines = ["flowchart LR"]
    for k in KINDS:
        ns = [n for n in map["nodes"] if same(get(n, "kind"), k["kind"])]
        if not ns:
            continue
        lines.append(f'  subgraph k_{k["kind"]}["{k["label"]}"]')
        for n in ns:
            shown = get(n, "figure") if same(get(n, "kind"), "figure") else get(n, "id")
            lines.append(f'    {_sid(get(n, "id"))}["{_esc(shown)}: {_esc(_clip(get(n, "text"), 60))}"]')
        lines.append("  end")
    for e in map["edges"]:
        lines.append(f"  {_sid(get(e, 'from'))} -->|{_esc(get(e, 'label'))}| {_sid(get(e, 'to'))}")
    lines += ["  classDef bank fill:#e2f1ea,stroke:#0f6b4f", "  classDef play fill:#fdf4cf,stroke:#f2c230", "  classDef aside fill:#f8e4e1,stroke:#b4322a", "  classDef query fill:#fbfcfd,stroke:#f2c230,stroke-dasharray:4 3"]
    for tone in ("bank", "play", "aside", "query"):
        ids = [_sid(get(n, "id")) for n in map["nodes"] if same(get(get(n, "standing"), "tone"), tone)]
        if ids:
            lines.append(f"  class {','.join(ids)} {tone}")
    return "\n".join(lines) + "\n"
