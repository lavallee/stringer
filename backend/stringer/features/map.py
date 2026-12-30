"""The story map: a graph computed from the notebook, the story records and the notebook's
figures (``logic/story_map.py``). It writes nothing.

  picture(root, snap)                      the counts and the top gaps, for the live picture
  GET /api/nb/{slug}/map                   the whole map: nodes, edges, gaps, standing, counts, notes
  GET /api/nb/{slug}/map?focus=<id>        only what is within two steps of one claim, question,
                                           beat (``P1/B1``, or ``B1`` if that names one beat) or reader
                                           question, with ``focus: {id, steps, up, down}`` where up and
                                           down count everything it rests on and everything resting on it
  GET /api/nb/{slug}/map/export?format=tg|mermaid   the map as graph JSON or a Mermaid chart (text)

Words. The builder (``logic/story_map.py``) still speaks the first version's vocabulary ("in play", "established"
meaning flip-verified, "until a person rules on them", "no person has opened"), and it is
held to recorded cases, so it is left as it is.
This module restates its words from the standards' assessments (``restate``): each claim node's
label is its standing (established, probable, contested, not established) and what settling it
waits on, in the design's terms ("waits on a passage", "waits on a derivation", "needs a person
because ..."); each gap keeps its type, ids, key and route, and its text, label and prompt are
rewritten from the same assessments. The node keeps the builder's ``state`` and adds
``standing``. When the standards cannot be run the builder's words are served unchanged.
"""
from __future__ import annotations

import asyncio
import os
import re
from typing import Any

from starlette.responses import Response

from .. import standards_io as io
from ..logic import standards as S
from ..logic.signals import truthy
from ..logic.story_map import _HOW, ROUTES, build_map, to_mermaid, to_tg, walk
from ..store import dumps_js, js_string, read_json
from ..story import read_story

name = "map"

FIGURE_ID = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
STEPS = 2


def read_figures(root: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The notebook's figures as ``{id, title, sources}``, and a note for each one that could not be read."""
    folder = os.path.join(root, "analysis", "figures")
    figures: list[dict[str, Any]] = []
    notes: list[str] = []
    if not os.path.exists(os.path.join(folder, "index.json")):
        return figures, notes
    try:
        index = read_json(os.path.join(folder, "index.json"), None)
    except (ValueError, OSError):
        return figures, ["The figure index could not be read, so figures are left off the map."]
    items = index.get("figures") if isinstance(index, dict) and isinstance(index.get("figures"), list) else []
    for item in items:
        item = item if isinstance(item, dict) else {}
        raw_id = item.get("id")
        fid = "" if raw_id is None else js_string(raw_id)
        if not FIGURE_ID.match(fid):
            notes.append(f"A figure in the index has an unusable id ({dumps_js(None if raw_id is None else raw_id)}) and is left off the map.")
            continue
        try:
            # A chart kept from "How to show this" records what it draws on in chart.json.
            f = read_json(os.path.join(folder, fid, "chart.json" if item.get("kind") == "chart" else "figure.json"), None)
            if not truthy(f):
                raise ValueError("missing")
            sources = [s for s in f.get("sources") if isinstance(s, str)] if isinstance(f, dict) and isinstance(f.get("sources"), list) else []
            title = item.get("title") if item.get("title") is not None else (f.get("title") if isinstance(f, dict) else None)
            figures.append({"id": fid, "title": js_string(title if title is not None else fid), "sources": sources})
        except (ValueError, OSError):
            notes.append(f'Figure "{fid}" has no readable figure.json, so what it draws on is unknown.')
            figures.append({"id": fid, "title": js_string(item["title"] if item.get("title") is not None else fid), "sources": []})
    return figures, notes


def map_of(root: str, snap: Any) -> dict[str, Any]:
    figures, notes = read_figures(root)
    return build_map({"snap": snap, "story": read_story(root), "figures": figures, "notes": notes})


# --- the words, restated from the standards -------------------------------------------------------

TONE = {"established": "bank", "probable": "play", "contested": "strike", "not established": "query"}

#: Why a person must look, by the assessment's ``why_code``, as the end of "needs a person because ...".
BECAUSE = {
    "adverse": "it may be adverse to someone identifiable",
    "adverse-cannot-tell": "the record cannot show it is not adverse to someone",
    "absence": "it says something is absent, which no search can witness by rule",
    "load-bearing": "the answer or the lede rests on it",
    "interview-quotation": "it quotes speech, which the reporter who heard it certifies",
    "contrary-since-ruling": "a test recorded after a person's ruling found an error",
    "passage-caveat": "the agent recorded its passage as carrying only part of it",
    "audit-disagreed": "an audit disagreed with the standard that settled it",
    "contrary-evidence": "the record holds evidence against it",
    "passage-short": "its passage does not carry the whole claim",
    "verified-without-basis": "flip records it verified but no standard settles it",
    "thin-evidence": "no standard settles it yet and this desk queues those",
    "routed": "a machine check asked a person to look",
}

GAP_LABELS = {
    "rq-unverified": "Reader question answered only by claims not established",
    "unchecked-sources": "Claim on sources the standards cannot settle yet",
    "nothing-established": "Nothing is established yet",
}


def _plain(text: str) -> str:
    """An assessment's next move without its "agent:" or "stringer:" prefix."""
    return re.sub(r"^(agent|stringer|person): ", "", text or "").rstrip(".")


def need(a: Any) -> str:
    """What settling an item waits on, in the design's words."""
    if a.set_aside:
        return "set aside"
    if a.way in ("standard", "sample") and a.standing == "established":
        return "settled by standard" + (f" ({a.rule})" if a.rule else "") + (", and audited" if a.way == "sample" else "")
    if a.way == "person" and not a.awaiting:
        return "ruled by a person"
    if a.way in ("person", "exception"):
        return "needs a person because " + BECAUSE.get(a.why_code or "", (a.why or "a check could not decide it").rstrip(".").lower())
    nxt = a.next or ""
    if "derivation" in nxt:
        return "waits on a derivation"
    if "record the passage" in nxt or "widen the recorded passage" in nxt or "--about" in nxt:
        return "waits on a passage"
    if "readable text" in nxt:
        return "waits on readable text of its source"
    if "machine reading" in nxt:
        return "waits on the machine reading of its passage"
    if "second source" in nxt:
        return "waits on a second, independent source"
    if "pin the dataset" in nxt:
        return "waits on pinned data"
    return "waits on " + _plain(nxt) if nxt else "nothing settles it yet"


def claim_label(a: Any) -> str:
    return f"{a.standing} · {need(a)}" if a.standing and not a.set_aside else need(a)


def _source_need(a: Any) -> str:
    if a.grade in (None, "?"):
        return f"{a.item} is ungraded (waits on the agent's grade against the desk's rubric)"
    if a.way in ("person", "exception") and a.awaiting:
        return f"{a.item} needs a person because " + (a.why or "its grade decides a claim that matters").rstrip(".").lower()
    if a.way == "default" and a.next:
        return f"{a.item} waits on " + _plain(a.next)
    return f"{a.item} (graded {a.grade})"


def _words(ids: list[str]) -> str:
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + " and " + ids[-1] if ids else ""


#: The builder's "how" per gap type, with the two that still asked a person to open sources or
#: show a calculation restated: the standards check passages and derivations, not readings.
HOW = {**_HOW,
       "unchecked-sources": "Grade each ungraded source against the desk's rubric, and record the passage each claim rests on, word for word "
                            "from the held copy, so the standards can check it.",
       "underived-number": "Reproduce the number from pinned data and record its derivation, so the workbench reruns it; if it rests on "
                           "other claims, name them."}


def _prompt(g: dict[str, Any]) -> str:
    route = g.get("route")
    route_s = f" Suggested route: {route} ({ROUTES[route].lower()})." if route in ROUTES else ""
    ids = " ".join(f"[{x}]" for x in g.get("ids") or [])
    how = HOW.get(g.get("type"), HOW["default"])
    return (f"Work this gap from the story map: {g['text']}{route_s} Involved: {ids}. {how} Report what you found with ids in brackets and what you "
            "could not establish. If closing it needs a person to act (a records request, an interview, a request for response), propose a "
            f"reporting assignment with flip question assign --route {route or 'records'} rather than acting. Settle nothing yourself: record "
            "the passages and derivations the desk's standards check; what only a person can rule on stays theirs.")


def restate(m: dict[str, Any], assessments: list[Any]) -> dict[str, Any]:
    """The map with its words in the design's vocabulary (see the module docstring)."""
    by_id = {a.item: a for a in assessments}
    nodes = {n["id"]: n for n in m["nodes"]}
    for n in m["nodes"]:
        a = by_id.get(n["id"])
        if n.get("kind") == "claim" and a is not None:
            n["standing"] = {**n["standing"], "label": claim_label(a), "standing": a.standing, "settled": a.way,
                             "tone": "aside" if a.set_aside else TONE.get(a.standing or "", n["standing"].get("tone"))}
        if n.get("kind") == "beat" and n["standing"].get("claims"):
            waiting = [i for i in n["standing"]["claims"] if i in by_id and by_id[i].standing != "established"]
            if waiting and not n["standing"].get("ready"):
                n["standing"] = {**n["standing"], "label": "waiting on " + "; ".join(f"{i} ({claim_label(by_id[i])})" for i in waiting)}
    claims = [a for a in assessments if a.item_type == "claim" and not a.set_aside]
    summary = (m.get("standing") or {}).get("summary")
    if isinstance(summary, str) and claims:
        settled = sum(1 for a in claims if a.standing == "established")
        lead = (f"By the desk's standards, {settled} of {len(claims)} claim{'s' if len(claims) != 1 else ''} "
                f"{'is' if settled == 1 else 'are'} established.")
        rest = re.sub(r"^(None of the [^.]*? is established yet; nothing can be built on until a person banks one\.|\d+ claims? (is|are) established\.)\s*", "", summary)
        m["standing"]["summary"] = (lead + " " + rest).strip()
    for g in m["gaps"]:
        t, ids = g.get("type"), [i for i in g.get("ids") or [] if isinstance(i, str)]
        text = None
        if t == "beat-unestablished" and len(ids) == 2 and ids[1] in by_id and not by_id[ids[1]].set_aside:
            beat, cid = nodes.get(ids[0]) or {}, ids[1]
            text = f"Beat {beat.get('beat', ids[0])} in {beat.get('projection', '')} rests on {cid}, which is {claim_label(by_id[cid])}."
        elif t == "rq-unverified":
            live = [i for i in ids[1:] if i in by_id]
            text = f"{ids[0]} is answered only by claims that are not established: " + "; ".join(f"{i} ({claim_label(by_id[i])})" for i in live) + "."
        elif t == "unchecked-sources" and ids and ids[0] in by_id:
            srcs = [by_id[i] for i in ids[1:] if i in by_id]
            unsettled = [x for x in srcs if x.grade in (None, "?") or x.awaiting or x.way == "default"]
            if unsettled:
                text = f"{ids[0]} ({claim_label(by_id[ids[0]])}) rests on sources the standards cannot settle yet: " + "; ".join(map(_source_need, unsettled)) + "."
            else:
                text = (f"{ids[0]} ({claim_label(by_id[ids[0]])}) rests on " + _words([_source_need(x) for x in srcs]) +
                        ", which only the agent has read; the standards need nothing more of them, but a person may want to open them.")
        elif t == "nothing-established":
            waits: dict[str, list[str]] = {}
            for a in claims:
                if a.standing != "established":
                    waits.setdefault(need(a), []).append(a.item)
            if claims and len(waits) and not any(a.standing == "established" for a in claims):
                n = sum(len(v) for v in waits.values())
                text = (f"No claim is established yet: of {n}, " + "; ".join(f"{_words(v)} {'waits' if len(v) == 1 else 'wait'} "
                        f"{k[len('waits '):] if k.startswith('waits ') else 'because it ' + k if k.startswith('needs') else 'as ' + k}" for k, v in sorted(waits.items(), key=lambda kv: -len(kv[1]))) + ".")
                text = text.replace("because it needs a person because", "on a person because")
        if text is not None:
            g["text"] = text
        g["prompt"] = _prompt(g)
        if t in GAP_LABELS:
            g["label"] = GAP_LABELS[t]
    return m


def assessments_of(root: str, snap: Any) -> list[Any]:
    """The standards' reading without the held texts: cheap enough for the live picture."""
    story, _ = io.story_inputs(root, snap)
    return S.assess(snap, story)


def picture(root: str, snap: Any) -> dict[str, Any]:
    """Kept small: it is sent to every open tab on every change."""
    m = map_of(root, snap)
    try:
        m = restate(m, assessments_of(root, snap))
    except Exception:  # noqa: BLE001 - the builder's words still stand when the standards cannot run
        pass
    return {"counts": m["counts"], "gaps": [{k: g.get(k) for k in ("key", "type", "ids", "text", "route") if k in g} for g in m["gaps"][:5]]}


def within(edges: list[dict[str, Any]], start: Any, steps: int = STEPS) -> list[Any]:
    """The ids reachable from ``start`` in at most ``steps`` edges, either way (``walk`` follows a
    whole chain, so it cannot stop at two)."""
    seen = [start]
    frontier = [start]
    for _ in range(steps):
        nxt = []
        for e in edges:
            for a, b in ((e.get("from"), e.get("to")), (e.get("to"), e.get("from"))):
                if a in frontier and b not in seen:
                    seen.append(b)
                    nxt.append(b)
        frontier = nxt
    return seen


def focus_on(m: dict[str, Any], focus: str, admin: Any) -> dict[str, Any]:
    ids = [n["id"] for n in m["nodes"]]
    target = focus if focus in ids else None
    if target is None:
        suffixed = [i for i in ids if isinstance(i, str) and i.endswith("/" + focus)]  # a beat named by its own id
        target = suffixed[0] if len(suffixed) == 1 else None
    if target is None:
        raise admin.NotFound(f'Nothing on the map is called "{focus}". Name a claim, question, beat or reader question.')
    keep = set(within(m["edges"], target))
    return {
        **m,
        "nodes": [n for n in m["nodes"] if n["id"] in keep],
        "edges": [e for e in m["edges"] if e.get("from") in keep and e.get("to") in keep],
        "gaps": [g for g in m["gaps"] if any(i in keep for i in g.get("ids") or [])],
        "focus": {"id": target, "steps": STEPS, "up": len(walk(m["edges"], target, "up")), "down": len(walk(m["edges"], target, "down"))},
    }


def register(admin: Any, services: Any) -> None:
    async def built(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        await hub.ensure()
        if hub.snap is None:
            raise admin.AdminError("The notebook could not be read yet; try again in a moment.", 503)
        m = await asyncio.to_thread(map_of, hub.root, hub.snap)
        try:
            from . import standards  # the standards' cached reading of this revision, with the held texts

            view = await standards._runtime_of(services).view(hub)
            return restate(m, view.assessments)
        except Exception:  # noqa: BLE001 - the builder's words still stand when the standards cannot run
            return m

    @admin.read("/nb/{slug}/map")
    async def map_read(ctx: Any) -> dict[str, Any]:
        m = await built(ctx)
        focus = ctx.query.get("focus")
        return focus_on(m, focus, admin) if focus else m

    @admin.read("/nb/{slug}/map/export")
    async def map_export(ctx: Any) -> Any:
        m = await built(ctx)
        fmt = ctx.query.get("format", "tg")
        if fmt == "tg":
            return to_tg(m)
        if fmt == "mermaid":
            return Response(to_mermaid(m), media_type="text/plain; charset=utf-8")
        raise admin.AdminError("Export as format=tg or format=mermaid.", 400)
