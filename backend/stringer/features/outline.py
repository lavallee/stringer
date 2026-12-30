"""outline: from established claims to a signed-off piece. Findings that
restate facts are warnings, and a piece is kept whole.

It owns ``story/outline.json`` (the projections) and ``story/proposals/`` (beat text the agent
proposes on request, which a person keeps or discards). The logic is in ``logic/outline.py``;
this module reads and writes the record, attributes every change and enforces the conditions.

Reads
  GET /api/nb/{slug}/outline/{P}/packet     the closed packet; each claim also carries its
                                            ``standing`` and how it was ``settled`` (the standards)
  GET /api/nb/{slug}/outline/{P}/critique   the layered review, with the assembled ``text``
  picture(root, snap)                       the projections with readiness, gate and track

Commands (POST /api/commands/<name>; every body names ``slug`` and, but for ``outline-new``,
the ``projection``)
  outline-new             {form, title?, audience?}
  outline-edit            {title?, audience?, definitions?, unknowns?}
  outline-beat            {op: add|remove|move|update, beat?, after?, function?, to?, by?, fields?, proposal?}
  outline-state           {to}                        move, if its condition holds
  outline-signoff         {acknowledged_lede?: [C…]}  an editor accepts it
  outline-assemble        {because}                   save the beats as a flip manuscript
  outline-draft-request   {beat}                      the prompt to hand the agent
  outline-proposal        {beat, op: discard} | {keep_all: true}
  outline-finding         {key, ruling: accepted|dismissed|clear, note?, quote?, message?}
  outline-model-critique  {}                          the optional model pass (a job)

The review (``RULING_LAYERS``): truth is the deterministic gate; it blocks and cannot be
dismissed. Publishability needs a person's ruling, but a claim's ``no-response-sought`` finding
is raised only when the standards read the claim as adverse or cannot tell. Evidence,
completeness, structure and copy are warnings: listed and counted, never holding a layer, a
state move or the sign-off; a person may dismiss one to hide it. With ``RULING_LAYERS`` set to
every layer and ``SIGNOFF_LEDE_AND_RIGHTS = False`` the review and the sign-off are the first
version's exactly.

The sign-off (``SIGNOFF_LEDE_AND_RIGHTS``): besides the gate, a current manuscript and every
ruling-layer finding ruled, each claim of the first beat is either established by a person's
recorded ruling or acknowledged as read in ``acknowledged_lede``, and every rights decision the
piece relies on (``story/rights.json``) was made by a person. A refusal lists everything missing.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
from datetime import UTC, datetime
from typing import Any

from wheelhouse.errors import AdminError

from ..actions import ActionError, act
from ..authz import need
from ..flip import FlipError
from ..logic._jscompat import js_str, trim
from ..logic.outline import (
    CLOSED_STATES,
    LAYERS,
    MODEL_CRITIQUE_SCHEMA,
    OUTLINE_STATES,
    assemble,
    beat_prompt,
    beat_readiness,
    check_draft,
    completeness,
    copy,
    critique,
    edit_beats,
    evidence,
    form_of,
    keep_quoted,
    model_critique_prompt,
    needs_for,
    new_projection,
    packet_for,
    publishability,
    read_proposal,
    settle,
    structure,
    track,
)
from ..logic.story import STORY_FILES
from ..store import now_iso, read_json, story_dir, write_json
from ..story import read_story, story_journal

name = "outline"

# --- the policy ----------------------------------------------------------------------------------

ALL_LAYERS: tuple[str, ...] = tuple(layer["id"] for layer in LAYERS)
#: The layers whose findings need a person's ruling. The rest are warnings.
RULING_LAYERS: tuple[str, ...] = ("truth", "publishability")
#: The sign-off also needs the lede's claims and the rights to be a person's.
SIGNOFF_LEDE_AND_RIGHTS = True

PID = re.compile(r"P\d+\Z", re.ASCII)
BID = re.compile(r"B\d+\Z", re.ASCII)
PROPOSAL = re.compile(r"(P\d+)-(B\d+)\.md\Z", re.ASCII)


def refuse(message: str, status: int = 400) -> AdminError:
    return AdminError(message, status)


def _old_review() -> bool:
    return set(RULING_LAYERS) >= set(ALL_LAYERS)


def _clean(s: Any) -> str:
    """``String(s ?? '').trim()``."""
    return trim("" if s is None else js_str(s))


def sha(text: str) -> str:
    """``createHash('sha256').update(text)``: Node encodes a lone surrogate as U+FFFD."""
    return hashlib.sha256(re.sub("[\ud800-\udfff]", "\ufffd", text).encode()).hexdigest()


def agent_actor(services: Any) -> str:
    return services.settings.environ.get("STRINGER_AGENT_ACTOR", "agent:codex")


# --- the record ----------------------------------------------------------------------------------

def outline_file(root: str) -> str:
    return os.path.join(story_dir(root), STORY_FILES["outline"])


def proposals_dir(root: str) -> str:
    return os.path.join(story_dir(root), "proposals")


def proposal_file(root: str, pid: str, bid: str) -> str:
    return os.path.join(proposals_dir(root), f"{pid}-{bid}.md")


def read_outline(root: str) -> dict[str, Any]:
    data = read_json(outline_file(root), {"projections": []})
    data = data if isinstance(data, dict) else {"projections": []}
    return {**data, "projections": data["projections"] if isinstance(data.get("projections"), list) else []}


def change(root: str, pid: str, by: str, event: str, fn: Any) -> dict[str, Any]:
    """Read, change one projection, write it back, journal the change. ``fn`` returns the new
    projection (the same object for no change). The caller holds the notebook's write lock."""
    data = read_outline(root)
    i = next((n for n, p in enumerate(data["projections"]) if isinstance(p, dict) and p.get("id") == pid), -1)
    if i < 0:
        raise refuse(f"No projection {pid}.", 404)
    before = data["projections"][i]
    after = fn(before)
    if after is before:
        return before
    data["projections"][i] = after
    write_json(outline_file(root), data)
    detail: dict[str, Any] = {"projection": pid}
    if after.get("state") != before.get("state"):
        detail.update({"from": before.get("state"), "to": after.get("state")})
    story_journal(root).append(by, event, detail)
    if before.get("signoff") and not after.get("signoff"):
        story_journal(root).append(by, "outline.signoff.void", {"projection": pid, "signoff": before["signoff"]})
    return after


# --- what the outline can see ----------------------------------------------------------------------

def figures(root: str) -> list[dict[str, Any]]:
    """analysis/figures/index.json, if the notebook has figures."""
    try:
        index = read_json(os.path.join(root, "analysis", "figures", "index.json"), None)
    except (ValueError, OSError):
        return []
    items = index.get("figures") if isinstance(index, dict) else None
    if not isinstance(items, list):
        return []
    return [{"id": f["id"], "title": js_str(f["id"] if f.get("title") is None else f["title"])}
            for f in items if isinstance(f, dict) and isinstance(f.get("id"), str)]


def _mtime_iso(path: str) -> str:
    """``fs.statSync(path).mtime.toISOString()``."""
    sec, nsec = divmod(os.stat(path).st_mtime_ns, 1_000_000_000)
    ms = math.floor(sec * 1e3 + nsec / 1e6 + 0.5)
    at = datetime.fromtimestamp(ms // 1000, UTC).replace(microsecond=(ms % 1000) * 1000)
    return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def proposals(root: str, pid: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    folder = proposals_dir(root)
    if not os.path.isdir(folder):
        return out
    for file in sorted(os.listdir(folder)):
        m = PROPOSAL.match(file)
        if not m or m.group(1) != pid:
            continue
        try:
            path = os.path.join(folder, file)
            with open(path, encoding="utf-8", errors="replace", newline="") as handle:
                out[m.group(2)] = {**read_proposal(handle.read()), "at": _mtime_iso(path)}
        except OSError:
            pass
    return out


# Pinned transcript passages are read through flip and kept here; flip checks their digest.
_passages: dict[str, dict[str, Any]] = {}


def passages_for(root: str) -> dict[str, Any]:
    return _passages.setdefault(root, {})


async def read_passages(flip: Any, root: str, refs: list[str]) -> dict[str, Any]:
    cache = passages_for(root)

    async def one(ref: str) -> None:
        sid, _, label = ref.partition("§")
        try:
            out = json.loads(await flip.run(root, ["transcript", "read", sid, label, "--json"]))
            if isinstance(out, dict) and isinstance(out.get("text"), str):
                cache[ref] = {"text": out["text"]}
        except (FlipError, ValueError):
            pass

    await asyncio.gather(*(one(ref) for ref in refs if ref not in cache))
    return cache


def harm_notes(desk: str | None, story: dict[str, Any]) -> list[str]:
    """The harm note recorded when the lead was triaged, if the signals feature kept one."""
    sid = (story.get("commission") or {}).get("signal") if isinstance(story.get("commission"), dict) else None
    if not desk or not sid:
        return []
    path = os.path.join(desk, ".desk", "signals.jsonl")
    note = None
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().split("\n")
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or (row.get("id") != sid and row.get("signal") != sid):
            continue
        h = (row.get("triage") or {}).get("harm") if isinstance(row.get("triage"), dict) else None
        if h is None and row.get("dimension") == "harm":
            h = row
        if isinstance(h, dict) and isinstance(h.get("note"), str):
            note = h["note"]
    return [note] if note else []


def assess(root: str, snap: dict[str, Any], story: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    """Everything one projection's checks need, computed the same way for the picture and the routes."""
    packet = packet_for(p, snap, story, {"passages": passages_for(root)})
    text = assemble(p)
    gate = check_draft(text, packet, snap)
    manuscript = p.get("manuscript") or {}
    current = bool(manuscript) and manuscript.get("text_sha") == sha(text) and any(
        v.get("version") == manuscript.get("version") for v in (snap.get("notebook") or {}).get("draft_versions") or [])
    return {"packet": packet, "text": text, "gate": gate, "manuscriptCurrent": current}


def picture(root: str, snap: dict[str, Any]) -> dict[str, Any]:
    """The projections with their readiness, gate summary and track. Small: no packet, no critique."""
    story = read_story(root)
    out = []
    for p in read_outline(root)["projections"]:
        a = assess(root, snap, story, p)
        proposed = proposals(root, p.get("id"))
        beats = []
        for b in p.get("beats") or []:
            item = {**b, "readiness": beat_readiness(b, snap)}
            if _clean(b.get("draft")):
                g = check_draft(b["draft"], a["packet"], snap, {"beat": b.get("id")})
                item["gate"] = {"pass": g["pass"], "count": len(g["findings"])}
            if b.get("id") in proposed:
                item["proposal"] = proposed[b["id"]]
            beats.append(item)
        out.append({**p, "beats": beats,
                    "gate": {"pass": a["gate"]["pass"], "count": len(a["gate"]["findings"]), "sentences": a["gate"]["checked"]["sentences"],
                             "unread_passages": len(a["packet"]["unread_passages"])},
                    "manuscriptCurrent": a["manuscriptCurrent"], "track": track(p, {"gate": a["gate"], "manuscriptCurrent": a["manuscriptCurrent"]})})
    return {
        "audiences": [{"id": a.get("id"), "name": a.get("name"), "believes_wrongly": a.get("believes_wrongly") or []} for a in story["audiences"]],
        "readerQuestions": [{"id": q.get("id"), "audience": q.get("audience"), "text": q.get("text"), **({"question": q["question"]} if q.get("question") else {})}
                            for q in story["readerQuestions"]],
        "figures": figures(root),
        "projections": out,
    }


# --- the standards' reading of the claims -----------------------------------------------------------

def assessments(root: str, snap: dict[str, Any], desk: str) -> dict[str, Any]:
    """Claim id -> the standards' assessment, as the standards feature computes it for this
    notebook (the desk's set, the commission's tightenings, held copies). Empty when they cannot
    be run, which every reader below takes as "cannot tell"."""
    try:
        from .standards import compute

        found = compute(root, snap, desk).assessments
    except Exception:  # noqa: BLE001 - the standards read the record; an odd record must not stop the outline
        return {}
    return {a.item: a for a in found if a.item_type == "claim"}


def settled_of(a: Any) -> dict[str, Any]:
    """How a claim was settled, in the accepted vocabulary."""
    if a is None:
        return {"way": None, "rule": None, "why": "The standards could not assess this claim.", "awaiting": True}
    out = {"way": a.way, "rule": a.rule, "why": a.why, "why_code": a.why_code, "awaiting": a.awaiting, "adverse": a.adverse,
           "load_bearing": list(a.load_bearing), "standards": {k: a.standards.get(k) for k in ("id", "version", "digest")}}
    if a.reasons:
        out["reason"] = a.reasons[0]
    return out


def ruled_by_person(a: Any) -> bool:
    """Established by a person's recorded ruling (a ``human:`` status, verification or journal row)."""
    return a is not None and a.way == "person" and not a.awaiting and a.standing == "established"


# --- the review ---------------------------------------------------------------------------------------

def review(projection: dict[str, Any], snap: dict[str, Any], story: dict[str, Any], *, text: str | None, passages: dict[str, Any],
           harm: list[str], model: list[Any], claims: dict[str, Any] | None) -> dict[str, Any]:
    """The layered review. With every layer a ruling layer it is ``logic.outline.critique``
    exactly; otherwise the ruling layers rule and the rest warn (see the module's header)."""
    opts = {"text": text, "passages": passages, "harm": harm, "model": model}
    if _old_review():
        return critique(projection, snap, story, opts)
    packet = packet_for(projection, snap, story, {"passages": passages})
    draft = text if text is not None else assemble(projection)
    claims = claims or {}

    def raised(f: dict[str, Any]) -> bool:
        if f.get("kind") != "no-response-sought":
            return True
        a = claims.get((f.get("ids") or [None])[0])
        return a is None or a.adverse in ("adverse", "cannot-tell")

    computed = {
        "truth": lambda: check_draft(draft, packet, snap)["findings"],
        "publishability": lambda: [f for f in publishability(projection, packet, snap, story, harm) if raised(f)],
        "evidence": lambda: evidence(projection, packet, snap),
        "completeness": lambda: completeness(projection, packet),
        "structure": lambda: [*structure(projection), *keep_quoted([f for f in model if isinstance(f, dict) and f.get("layer") == "structure"], draft)],
        "copy": lambda: [*copy(draft, projection), *keep_quoted([f for f in model if isinstance(f, dict) and f.get("layer") == "copy"], draft)],
    }
    rulings = {r.get("key"): r for r in projection.get("findings") or [] if isinstance(r, dict)}
    layers = []
    held_by = None
    open_rulings = warnings = dismissed = 0
    for layer in LAYERS:
        lid = layer["id"]
        ruling = lid in RULING_LAYERS
        if ruling and held_by:
            layers.append({"id": lid, "label": layer["label"], "ruling": True, "held": f"Held until the {held_by} findings are settled.", "findings": []})
            continue
        findings = []
        for f in computed[lid]():
            r = rulings.get(f["key"])
            if r is not None:
                said = {"ruling": r.get("ruling"), "by": r.get("by"), "at": r.get("at"), **({"note": r["note"]} if r.get("note") else {})}
                f = {**f, "ruling": said}
            if not ruling:
                f = {**f, "warning": True}
            findings.append(f)
        layers.append({"id": lid, "label": layer["label"], "ruling": ruling, "findings": findings})
        if ruling:
            unsettled = [f for f in findings if lid == "truth" or not f.get("ruling")]
            open_rulings += len(unsettled)
            if unsettled:
                held_by = layer["label"].lower()
        else:
            warnings += sum(1 for f in findings if (f.get("ruling") or {}).get("ruling") != "dismissed")
            dismissed += sum(1 for f in findings if (f.get("ruling") or {}).get("ruling") == "dismissed")
    return {"layers": layers, "packet": {"claims": len(packet["claims"]), "withheld": len(packet["withheld"])},
            "ruling_layers": list(RULING_LAYERS), "counts": {"rulings_open": open_rulings, "warnings": warnings, "dismissed": dismissed}}


def lede_needs(projection: dict[str, Any], claims: dict[str, Any], acknowledged: list[str]) -> list[str]:
    """The first beat's claims that are neither ruled established by a person nor acknowledged."""
    beats = projection.get("beats") or []
    lede = [c for c in (beats[0].get("claims") or [] if beats else []) if isinstance(c, str)]
    return [c for c in dict.fromkeys(lede) if not ruled_by_person(claims.get(c)) and c not in acknowledged]


def rights_needs(root: str, projection: dict[str, Any], packet: dict[str, Any]) -> list[str]:
    """Rights decisions the piece relies on that were not made by a person. Undecided is not
    missing: it publishes as a pointer."""
    try:
        rights = read_json(os.path.join(story_dir(root), STORY_FILES.get("rights", "rights.json")), None)
    except (ValueError, OSError):
        return ["story/rights.json cannot be read."]
    if not isinstance(rights, dict):
        return []
    used = {"sources": list(dict.fromkeys(s.get("id") for c in packet["claims"] for s in c.get("sources") or [])),
            "figures": list(dict.fromkeys(b.get("figure") for b in projection.get("beats") or [] if b.get("figure")))}
    out = []
    for kind, ids in used.items():
        entries = rights.get(kind) if isinstance(rights.get(kind), dict) else {}
        for i in ids:
            e = entries.get(i)
            if isinstance(e, dict) and not js_str(e.get("by") or "").startswith("human:"):
                out.append(f"The rights for {i} were recorded by {e.get('by') or 'nobody named'}, not a person.")
    return out


# --- checks on input -----------------------------------------------------------------------------------

def check_beat_fields(fields: dict[str, Any], snap: dict[str, Any], story: dict[str, Any], p: dict[str, Any], root: str) -> None:
    claims = {c.get("id") for c in snap.get("claims") or []}
    rqs = {q.get("id") for q in story["readerQuestions"]}
    for i in fields.get("claims") or []:
        if i not in claims:
            raise refuse(f"{js_str(i)} is not a claim in this notebook.")
    for i in fields.get("reader_questions") or []:
        if i not in rqs:
            raise refuse(f"{js_str(i)} is not a reader question of this pursuit.")
    if fields.get("figure"):
        if not any(f["id"] == fields["figure"] for f in figures(root)):
            raise refuse(f'There is no figure "{js_str(fields["figure"])}" in analysis/figures/index.json.')
    if fields.get("corrects"):
        audience = next((a for a in story["audiences"] if a.get("id") == p.get("audience")), None)
        beliefs = {trim(js_str(x)).lower() for x in (audience or {}).get("believes_wrongly") or []}
        for c in fields["corrects"]:
            if trim(js_str(c)).lower() not in beliefs:
                raise refuse(f"“{js_str(c)}” is not among what this audience's brief says it believes wrongly.")
    for k in ("function", "says"):
        if k in fields and not isinstance(fields[k], str):
            raise refuse(f"{k} must be text.")
    if "draft" in fields and not isinstance(fields["draft"], str):
        raise refuse("The beat text must be text.")
    if isinstance(fields.get("says"), str) and len(fields["says"]) > 400:
        raise refuse('Keep "says" to one sentence.')


def check_audience(story: dict[str, Any], audience: Any) -> Any:
    if not audience:
        if story["audiences"]:
            raise refuse("Choose which audience this piece is for.")
        return None
    if not any(a.get("id") == audience for a in story["audiences"]):
        raise refuse(f"There is no audience {js_str(audience)} in this pursuit.")
    return audience


def is_open(p: dict[str, Any]) -> dict[str, Any]:
    if p.get("state") in CLOSED_STATES:
        raise refuse(f"{p.get('id')} is {p.get('state')}; changes to it go through a correction.", 409)
    return p


def _pure(fn: Any) -> Any:
    """A logic call whose ``ValueError`` is a refusal (422, as the first version answered it)."""
    try:
        return fn()
    except ValueError as error:
        raise refuse(str(error), 422) from None


# --- the routes ------------------------------------------------------------------------------------------

def register(admin: Any, services: Any) -> None:
    def hub_of(slug: Any) -> Any:
        return services.open_hub(admin, slug)

    async def snap_of(hub: Any) -> dict[str, Any]:
        if hub.snap is None:
            await hub.refresh()
        if hub.snap is None:
            raise refuse("The notebook could not be read.", 503)
        return hub.snap

    def current(root: str, pid: str) -> dict[str, Any]:
        found = next((x for x in read_outline(root)["projections"] if isinstance(x, dict) and x.get("id") == pid), None)
        if found is None:
            raise refuse(f"No projection {pid}.", 404)
        return found

    def pid_of(value: Any) -> str:
        if not isinstance(value, str) or not PID.match(value):
            raise refuse(f"No projection {js_str(value) if value is not None else ''}.".replace(" .", "."), 404)
        return value

    def reporter(ctx: Any) -> None:
        need(services.person(ctx), "reporter")

    async def prepared(hub: Any, pid: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """The snapshot, the story and the projection, with its pinned passages read."""
        s = await snap_of(hub)
        p = current(hub.root, pid)
        story = read_story(hub.root)
        await read_passages(services.flip, hub.root, packet_for(p, s, story)["unread_passages"])
        return s, story, p

    def review_of(hub: Any, p: dict[str, Any], s: dict[str, Any], story: dict[str, Any], text: str | None, model: list[Any] | None = None) -> dict[str, Any]:
        claims = None if _old_review() else assessments(hub.root, s, services.settings.desk)
        return review(p, s, story, text=text, passages=passages_for(hub.root), harm=harm_notes(services.settings.desk, story),
                      model=p.get("model_findings") or [] if model is None else model, claims=claims)

    # --- reads -------------------------------------------------------------------------------------

    @admin.read("/nb/{slug}/outline/{projection}/packet")
    async def read_packet(ctx: Any) -> dict[str, Any]:
        hub = hub_of(ctx.path_params["slug"])
        s, story, p = await prepared(hub, pid_of(ctx.path_params["projection"]))

        def build() -> dict[str, Any]:
            packet = packet_for(p, s, story, {"passages": passages_for(hub.root)})
            claims = assessments(hub.root, s, services.settings.desk)
            packet["claims"] = [{**c, "standing": getattr(claims.get(c.get("id")), "standing", None), "settled": settled_of(claims.get(c.get("id")))}
                                for c in packet["claims"]]
            return {"packet": packet}

        return await asyncio.to_thread(build)

    @admin.read("/nb/{slug}/outline/{projection}/critique")
    async def read_critique(ctx: Any) -> dict[str, Any]:
        hub = hub_of(ctx.path_params["slug"])
        s, story, p = await prepared(hub, pid_of(ctx.path_params["projection"]))
        text = assemble(p)
        result = await asyncio.to_thread(review_of, hub, p, s, story, text)
        return {**result, "text": text}

    # --- commands ----------------------------------------------------------------------------------

    @admin.command("outline-new")
    async def outline_new(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        if not form_of(p.get("form")):
            raise refuse("Choose a form for the piece.")
        story = read_story(hub.root)
        audience = check_audience(story, p.get("audience"))
        async with hub.lock:
            data = read_outline(hub.root)
            used = {x.get("id") for x in data["projections"] if isinstance(x, dict)}
            n = len(data["projections"]) + 1
            while f"P{n}" in used:
                n += 1
            projection = _pure(lambda: new_projection({"id": f"P{n}", "audience": audience, "form": p["form"], "title": p.get("title")}))
            data["projections"].append(projection)
            write_json(outline_file(hub.root), data)
            story_journal(hub.root).append(ctx.actor, "outline.projection.add", {"projection": projection["id"], "form": projection["form"], "audience": audience})
        hub.poke()
        return {"projection": projection}

    @admin.command("outline-edit")
    async def outline_edit(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        story = read_story(hub.root)

        def edit(x: dict[str, Any]) -> dict[str, Any]:
            is_open(x)
            nxt = dict(x)
            if "title" in p:
                nxt["title"] = _clean(p["title"]) or x.get("title")
            if "audience" in p:
                nxt["audience"] = check_audience(story, p["audience"] or None)
            if "definitions" in p:
                if not isinstance(p["definitions"], list):
                    raise refuse("Definitions are a list of {term, meaning}.")
                defs = [{"term": _clean(d.get("term") if isinstance(d, dict) else None), "meaning": _clean(d.get("meaning") if isinstance(d, dict) else None)}
                        for d in p["definitions"]]
                nxt["definitions"] = [d for d in defs if d["term"] and d["meaning"]]
            if "unknowns" in p:
                if not isinstance(p["unknowns"], list):
                    raise refuse("Unknowns are a list of sentences.")
                nxt["unknowns"] = [u for u in (_clean(x) for x in p["unknowns"]) if u]
            return settle(nxt)

        async with hub.lock:
            out = change(hub.root, pid, ctx.actor, "outline.projection.edit", edit)
        hub.poke()
        return {"projection": out}

    @admin.command("outline-beat")
    async def outline_beat(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        s = await snap_of(hub)
        story = read_story(hub.root)
        fields = p.get("fields") if isinstance(p.get("fields"), dict) else {}

        def edit(x: dict[str, Any]) -> dict[str, Any]:
            is_open(x)
            if p.get("op") == "update":
                check_beat_fields(fields, s, story, x, hub.root)
            op = {k: p[k] for k in ("op", "beat", "after", "function", "to", "by", "fields") if k in p}
            nxt = _pure(lambda: edit_beats(x, op))
            if p.get("op") == "update" and "draft" in fields and p.get("proposal"):
                if isinstance(p.get("beat"), str) and BID.match(p["beat"]):
                    try:
                        os.remove(proposal_file(hub.root, pid, p["beat"]))
                    except FileNotFoundError:
                        pass
                nxt = {**nxt, "beats": [{**b, "drafted_from": "proposal"} if b.get("id") == p.get("beat") else b for b in nxt["beats"]]}
            return settle(nxt)

        async with hub.lock:
            out = change(hub.root, pid, ctx.actor, f"outline.beat.{js_str(p.get('op')) if 'op' in p else 'undefined'}", edit)
        hub.poke()
        return {"projection": out}

    @admin.command("outline-state")
    async def outline_state(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        to = "" if p.get("to") is None else js_str(p.get("to"))
        if to == "accepted":
            raise refuse("An editor accepts a piece by signing it off.")
        if to not in OUTLINE_STATES:
            raise refuse(f'"{to}" is not a state the outline sets. Release belongs to the package.')
        s, story, _ = await prepared(hub, pid)

        def move(x: dict[str, Any]) -> dict[str, Any]:
            is_open(x)
            frm = OUTLINE_STATES.index(x["state"]) if x.get("state") in OUTLINE_STATES else -1
            target = OUTLINE_STATES.index(to)
            if target == frm:
                return x
            if target > frm:
                a = assess(hub.root, s, story, x)
                needs = needs_for(x, to, {"gate": a["gate"], "manuscriptCurrent": a["manuscriptCurrent"]})
                if needs:
                    raise refuse(f"Not yet: {' '.join(needs)}", 409)
                return {**x, "state": to}
            # Moving back is always allowed; it voids a sign-off.
            return {**{k: v for k, v in x.items() if k != "signoff"}, "state": to}

        async with hub.lock:
            out = change(hub.root, pid, ctx.actor, "outline.state", move)
        hub.poke()
        return {"projection": out}

    @admin.command("outline-signoff")
    async def outline_signoff(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "editor")
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        acknowledged = p.get("acknowledged_lede", [])
        if not isinstance(acknowledged, list) or not all(isinstance(c, str) for c in acknowledged):
            raise refuse("acknowledged_lede is a list of claim ids.")
        s, story, _ = await prepared(hub, pid)
        by = ctx.actor
        claims = assessments(hub.root, s, services.settings.desk) if SIGNOFF_LEDE_AND_RIGHTS else {}

        def sign(x: dict[str, Any]) -> dict[str, Any]:
            if x.get("state") != "verification":
                raise refuse(f"{pid} is {x.get('state')}; only a piece in verification can be signed off.", 409)
            a = assess(hub.root, s, story, x)
            gate, current_ms = a["gate"], a["manuscriptCurrent"]
            rev = review(x, s, story, text=None, passages=passages_for(hub.root), harm=harm_notes(services.settings.desk, story),
                         model=x.get("model_findings") or [], claims=claims or None)
            unruled = [f for layer in rev["layers"] if layer["id"] == "publishability" for f in layer["findings"] if not f.get("ruling")]
            if not SIGNOFF_LEDE_AND_RIGHTS:
                if not gate["pass"]:
                    raise refuse(f"The truth check now finds {len(gate['findings'])} problem(s). Fix them before signing off.", 409)
                if not current_ms:
                    raise refuse("The saved manuscript no longer matches the beats. Assemble again first.", 409)
                if unruled:
                    raise refuse(f"{len(unruled)} publishability finding(s) have no ruling. Accept or dismiss each one first.", 409)
                lede: list[str] = []
            else:
                missing = []
                if not gate["pass"]:
                    missing.append(f"The truth check now finds {len(gate['findings'])} problem(s); fix them.")
                if not current_ms:
                    missing.append("The saved manuscript no longer matches the beats; assemble again.")
                held = [layer for layer in rev["layers"] if layer.get("ruling") and layer.get("held") and layer["id"] != "truth"]
                ruled_open = [f for layer in rev["layers"] if layer.get("ruling") and layer["id"] != "truth" for f in layer["findings"] if not f.get("ruling")]
                if ruled_open:
                    missing.append(f"{len(ruled_open)} publishability finding(s) have no ruling: " + " ".join(js_str(f.get("message")) for f in ruled_open))
                elif held and gate["pass"]:
                    missing.append("The publishability review is held; settle the truth check first.")
                need_lede = lede_needs(x, claims, acknowledged)
                if need_lede:
                    first = (x.get("beats") or [{}])[0].get("id")
                    missing.append(f"The lede ({first}) rests on {', '.join(need_lede)}, which no person has ruled established: "
                                   "read each and acknowledge it in acknowledged_lede.")
                missing += rights_needs(hub.root, x, a["packet"])
                if missing:
                    raise refuse(f"Not yet: {' '.join(missing)}", 409)
                beats = x.get("beats") or []
                lede = [c for c in dict.fromkeys(beats[0].get("claims") or [] if beats else []) if c in acknowledged and not ruled_by_person(claims.get(c))]
            version = next((v for v in (s.get("notebook") or {}).get("draft_versions") or [] if v.get("version") == x["manuscript"]["version"]), None)
            if services.settings.environ.get("STRINGER_SIGNOFF_SECOND_PERSON") == "1" and (version or {}).get("by") == by:
                raise refuse("This desk asks for a second person: you saved the manuscript, so someone else signs it off.", 403)
            signoff = {"by": by, "at": now_iso(), "version": x["manuscript"]["version"], "sha256": (version or {}).get("sha256")}
            if lede:
                signoff["acknowledged_lede"] = lede
            return {**x, "state": "accepted", "signoff": signoff}

        async with hub.lock:
            out = change(hub.root, pid, by, "outline.signoff", sign)
        hub.poke()
        return {"projection": out}

    @admin.command("outline-assemble")
    async def outline_assemble(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        because = _clean(p.get("because"))
        if not because:
            raise refuse("Say what changed in this version.")
        async with hub.lock:
            x = is_open(current(hub.root, pid))
            needs = needs_for(x, "drafted")
            if needs:
                raise refuse(f"Not every beat has text yet: {' '.join(needs)}", 409)
            s = await snap_of(hub)
            text = assemble(x)
            saved = (s.get("notebook") or {}).get("draft_versions") or []
            base = saved[-1].get("version") if saved else (s.get("draft") or {}).get("version") or "none"
            try:
                result = await act(services.flip, hub.root, ctx.actor, "draft.save", {"note": text, "because": f"{pid} · {because}", "base": base})
            except (FlipError, ActionError) as error:
                raise refuse(getattr(error, "message", str(error)), 422) from None
            m = re.search(r"Saved draft (v\d+)", result.get("output") or "")
            if not m:
                raise refuse("flip saved the manuscript but did not say which version it is.", 502)
            version = m.group(1)

            # The hub may be mid-refresh from an earlier change; wait until its picture has the new version.
            def has() -> bool:
                return any(v.get("version") == version for v in ((hub.snap or {}).get("notebook") or {}).get("draft_versions") or [])

            for _ in range(40):
                if has():
                    break
                await hub.refresh()
                if not has():
                    await asyncio.sleep(0.15)
            entry = next((v for v in ((hub.snap or {}).get("notebook") or {}).get("draft_versions") or [] if v.get("version") == version), None)
            out = change(hub.root, pid, ctx.actor, "outline.assemble", lambda y: {**y, "manuscript": {
                "version": version, "text_sha": sha(text), "sha256": (entry or {}).get("sha256"), "at": now_iso(), "by": ctx.actor}})
        hub.poke()
        return {"projection": out, "version": version}

    @admin.command("outline-draft-request")
    async def outline_draft_request(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        x = is_open(current(hub.root, pid))
        beat = next((b for b in x.get("beats") or [] if b.get("id") == p.get("beat")), None)
        if beat is None:
            raise refuse(f"No beat {js_str(p.get('beat')) if 'beat' in p else 'undefined'}.", 404)
        s, story, _ = await prepared(hub, pid)
        r = beat_readiness(beat, s)
        if not r["ready"]:
            raise refuse(f"{beat['id']} is not ready to draft. {r['note']}", 409)
        packet = packet_for(x, s, story, {"passages": passages_for(hub.root)})
        os.makedirs(proposals_dir(hub.root), exist_ok=True)
        file = f"story/proposals/{pid}-{beat['id']}.md"
        story_journal(hub.root).append(ctx.actor, "outline.draft.request", {"projection": pid, "beat": beat["id"], "agent": agent_actor(services)})
        return {"prompt": beat_prompt(x, beat["id"], packet, file), "label": f"Draft {pid} · {beat['id']} ({beat.get('function')})", "file": file}

    @admin.command("outline-draft-oneshot")
    async def outline_draft_oneshot(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        """Draft one ready beat from its closed packet using any configured LLM backend (somm / HTTP / command / Codex)."""
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        x = is_open(current(hub.root, pid))
        beat = next((b for b in x.get("beats") or [] if b.get("id") == p.get("beat")), None)
        if beat is None:
            raise refuse(f"No beat {js_str(p.get('beat')) if 'beat' in p else 'undefined'}.", 404)
        s, story, _ = await prepared(hub, pid)
        r = beat_readiness(beat, s)
        if not r["ready"]:
            raise refuse(f"{beat['id']} is not ready to draft. {r['note']}", 409)
        packet = packet_for(x, s, story, {"passages": passages_for(hub.root)})
        file = f"story/proposals/{pid}-{beat['id']}.md"
        base_prompt = beat_prompt(x, beat["id"], packet, file)
        prompt = (
            f"{base_prompt}\n\n"
            "Instead of writing a file with tools, return the drafted beat prose as plain Markdown inside the JSON `prose` field. "
            "Every factual statement must cite an established claim from the packet (e.g. [C1]) and explain it clearly for a general reader."
        )
        schema: dict[str, Any] = {
            "type": "object",
            "required": ["prose"],
            "properties": {"prose": {"type": "string"}},
        }
        try:
            raw = await services.ask(prompt, schema, cwd=hub.root, timeout=90.0, workload="outline_beat_draft")
        except Exception as error:  # noqa: BLE001 - reported cleanly to the user
            raise refuse(f"Could not draft {beat['id']}: {error}", 502) from None
        try:
            parsed = json.loads(raw)
            prose = str(parsed.get("prose") or "").strip() if isinstance(parsed, dict) else raw.strip()
        except json.JSONDecodeError:
            prose = raw.strip()
        if not prose:
            raise refuse(f"The model returned empty prose for {beat['id']}.", 502)
        async with hub.lock:
            os.makedirs(proposals_dir(hub.root), exist_ok=True)
            with open(proposal_file(hub.root, pid, beat["id"]), "w", encoding="utf-8") as fh:
                fh.write(prose + "\n")
            story_journal(hub.root).append(ctx.actor, "outline.draft.oneshot", {"projection": pid, "beat": beat["id"]})
        hub.poke()
        return {"ok": True, "file": file, "prose": prose}

    @admin.command("outline-proposal")
    async def outline_proposal(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        if p.get("keep_all") is True:
            return await keep_all(ctx, hub, pid)
        if not isinstance(p.get("beat"), str) or not BID.match(p["beat"]):
            raise refuse("Which beat?")
        if p.get("op") != "discard":
            raise refuse("A proposal is discarded here, or taken by saving it as the beat text, or every one kept with keep_all.")
        async with hub.lock:
            try:
                os.remove(proposal_file(hub.root, pid, p["beat"]))
            except FileNotFoundError:
                pass
            story_journal(hub.root).append(ctx.actor, "outline.proposal.discard", {"projection": pid, "beat": p["beat"]})
        hub.poke()
        return {"ok": True}

    async def keep_all(ctx: Any, hub: Any, pid: str) -> dict[str, Any]:
        """Keep every proposed beat text of a projection in one act: the person read the piece whole."""
        async with hub.lock:
            x = is_open(current(hub.root, pid))
            waiting = proposals(hub.root, pid)
            ids = [b.get("id") for b in x.get("beats") or []]
            kept = [b for b in ids if b in waiting]
            gone = [b for b in waiting if b not in ids]
            if not kept:
                raise refuse(f"No proposed text is waiting for {pid}.", 409)

            def keep(y: dict[str, Any]) -> dict[str, Any]:
                nxt = y
                for bid in kept:
                    nxt = _pure(lambda nxt=nxt, bid=bid: edit_beats(nxt, {"op": "update", "beat": bid, "fields": {"draft": waiting[bid]["text"]}}))
                    nxt = {**nxt, "beats": [{**b, "drafted_from": "proposal"} if b.get("id") == bid else b for b in nxt["beats"]]}
                return settle(nxt)

            out = change(hub.root, pid, ctx.actor, "outline.proposal.keep_all", keep)
            for bid in kept:
                try:
                    os.remove(proposal_file(hub.root, pid, bid))
                except FileNotFoundError:
                    pass
                story_journal(hub.root).append(ctx.actor, "outline.proposal.keep", {"projection": pid, "beat": bid})
        hub.poke()
        return {"projection": out, "kept": kept, **({"no_beat": gone} if gone else {})}

    @admin.command("outline-finding")
    async def outline_finding(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        ruling = p.get("ruling")
        if ruling not in ("accepted", "dismissed", "clear"):
            raise refuse("A finding is accepted or dismissed.")
        key = _clean(p.get("key"))
        if not key:
            raise refuse("Which finding?")
        layer = key.split(":")[0]
        if not any(entry["id"] == layer for entry in LAYERS):
            raise refuse("That is not a finding key.")
        if layer == "truth" and ruling == "dismissed":
            raise refuse("A truth finding cannot be dismissed: change the text, or the beat it rests on, until it passes.", 409)

        def rule(x: dict[str, Any]) -> dict[str, Any]:
            rest = [f for f in x.get("findings") or [] if not (isinstance(f, dict) and f.get("key") == key)]
            if ruling == "clear":
                return {**x, "findings": rest}
            row = {"key": key, "layer": layer, "ruling": ruling, "by": ctx.actor, "at": now_iso()}
            for k in ("quote", "message", "note"):
                if _clean(p.get(k)):
                    row[k] = _clean(p.get(k))
            return {**x, "findings": [*rest, row]}

        async with hub.lock:
            out = change(hub.root, pid, ctx.actor, "outline.finding", rule)
        hub.poke()
        return {"projection": out}

    @admin.command("outline-model-critique")
    async def outline_model_critique(ctx: Any, p: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(p.get("slug"))
        pid = pid_of(p.get("projection"))
        s, story, x = await prepared(hub, pid)
        text = assemble(x)
        rev = await asyncio.to_thread(review_of, hub, x, s, story, text, [])
        if _old_review():
            lower = [layer for layer in rev["layers"] if layer["id"] in ("truth", "publishability", "evidence", "completeness")]
            if any(layer.get("held") or any(layer["id"] == "truth" or not f.get("ruling") for f in layer["findings"]) for layer in lower):
                raise refuse("Rule on every publishability, evidence and completeness finding, and clear the truth check, before asking for a structure and copy read.", 409)
        elif rev["counts"]["rulings_open"] or any(layer.get("held") for layer in rev["layers"] if layer.get("ruling")):
            raise refuse("Clear the truth check and rule on every publishability finding before asking for a structure and copy read.", 409)
        packet = packet_for(x, s, story, {"passages": passages_for(hub.root)})
        by = ctx.actor
        agent = agent_actor(services)

        async def work(progress: Any) -> dict[str, Any]:
            raw = await services.ask(model_critique_prompt(x, packet, text), MODEL_CRITIQUE_SCHEMA, cwd=hub.root, timeout=120.0, workload="outline_critique")
            try:
                parsed = json.loads(raw)
            except ValueError:
                raise refuse("The agent did not return a readable review.", 502) from None
            offered = parsed.get("findings") if isinstance(parsed, dict) and isinstance(parsed.get("findings"), list) else []
            kept = keep_quoted([{**f, "by": agent} if isinstance(f, dict) else f for f in offered], text)
            async with hub.lock:
                out = change(hub.root, pid, by, "outline.model-critique", lambda y: {**y, "model_findings": [{**f, "at": now_iso()} for f in kept]})
            hub.poke()
            return {"projection": out, "kept": len(kept), "discarded": len(offered) - len(kept)}

        return services.jobs.start("outline-model-critique", work, slug=hub.slug, by=by)
