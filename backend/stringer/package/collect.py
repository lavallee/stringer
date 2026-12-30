"""Read one notebook into the plan of a package.

The piece, what it cites and rests on, the datasets and figures, how each printed number is
traced, the rights standing of every source, and the gate. Nothing is written here (except the
pinned-dataset export cache under ``<notebook>/data/exports``); the workbench's
pre-flight and ``stringer package`` both start from this.

| JavaScript          | Python               |
|---------------------|----------------------|
| ``collect``         | ``collect``          |
| ``pinnedDatasets``  | ``pinned_datasets``  |
| ``sourcesFor``      | ``sources_for``      |
| ``checkDerivation`` | ``check_derivation`` |
| ``choosePiece``     | ``choose_piece``     |
| ``readFigures``     | ``read_figures``     |
| ``sha256File``      | ``sha256_file``      |
| ``safeJoin``        | ``safe_join``        |
| ``preflight``       | ``preflight``        |
| ``titleOf``         | ``title_of``         |
| ``snapshot``        | ``snapshot``         |

flip is a CLI reached through a runner, ``flip_runner()``: ``run(args, *, cwd=None, timeout=…)``
returns stdout or raises ``FlipError`` with flip's own message. ``collect`` takes ``snap`` (an
already-read snapshot), ``flip`` (a runner) and ``pallet`` (a pallet runner, or None for none).
The plan is a dict with these keys (``flipVersion``, ``leftOut``, ``claimDerivations`` …).
"""

from __future__ import annotations

import functools
import hashlib
import os
import re
import subprocess
from typing import Any, Callable

from ..flip import composed, manifest
from ..logic import js_compat as js
from ..logic.package import (
    TOLERANCE,
    agrees,
    cited_ids,
    digits_of,
    figure_rows,
    figure_statistics,
    gate,
    is_claim_id,
    numbers_in,
    numbers_in_claim,
    prints_as,
    rights_of,
    run_derivation,
    significant,
    stated_number,
    suggest_rights,
)
from ..logic.story import ESTABLISHED, SET_ASIDE
from ._js import UNDEF, P, S, loads, locale_compare, nn, prop, truthy
from .charts import read_kept_chart
from .pins import export_pinned, pallet_available, pallet_runner, pinned_rows, read_pins, release_info
from .records import read_derivations, read_json, read_rights, story_dir
from .tables import tables_in

__all__ = [
    "FlipError", "flip_runner", "flip_version", "snapshot", "collect", "pinned_datasets", "sources_for", "check_derivation",
    "choose_piece", "read_figures", "sha256_file", "safe_join", "preflight", "title_of", "read_story",
]

FIGURE_KEY = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
#: JSON held copies up to this size are searched for the numbers the piece prints.
TRACE_LIMIT = 8 * 1024 * 1024
FLIP_TIMEOUT = 120.0
_DEFAULT = object()


# ---- flip ---------------------------------------------------------------------------------


class FlipError(RuntimeError):
    """flip failed; the message is flip's own (its last six lines)."""


def flip_runner(*, bin: str | None = None, env: dict[str, str] | None = None) -> Callable[..., str]:  # noqa: A002
    """``run(args, cwd=None, timeout=120)``: flip with an argument list, never a shell."""
    env = dict(os.environ if env is None else env)
    b = bin or env.get("STRINGER_FLIP") or "flip"

    def run(args: list[str], cwd: str | None = None, timeout: float = FLIP_TIMEOUT) -> str:
        try:
            p = subprocess.run([b, *args], cwd=cwd, env={**env, "NO_COLOR": "1"}, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            raise FlipError(f"spawn {b} ENOENT") from None
        except subprocess.TimeoutExpired:
            raise FlipError(f"Command failed: {b} {' '.join(args)} (timed out)") from None
        out = p.stdout.decode("utf-8", "replace")
        if p.returncode != 0:
            err = p.stderr.decode("utf-8", "replace")
            text = err or out or f"Command failed: {b} {' '.join(args)}"
            raise FlipError("\n".join(text.strip().split("\n")[-6:]))
        return out

    return run


def flip_version(flip: Callable[..., str] | None = None) -> str | None:
    run = flip or flip_runner()
    try:
        out = run(["--version"], timeout=60.0)
    except Exception:  # noqa: BLE001
        out = ""
    v = re.sub(r"\Aflip,?" + js.S + r"*version" + js.S + r"*", "", js.trim(out), count=1, flags=re.I)
    return v or None


def snapshot(root: str, reporter: str = "", flip: Callable[..., str] | None = None) -> dict[str, Any]:
    """``flip snapshot`` and ``flip events``, shaped as the server shapes them."""
    run = flip or flip_runner()
    snap = loads(run(["--notebook", root, "snapshot"], cwd=root))
    try:
        ev = loads(run(["--notebook", root, "events", "--json"], cwd=root))
    except Exception:  # noqa: BLE001
        ev = {"events": []}
    readers: dict[str, Any] = {}
    for source in snap["sources"]:
        for entry in nn(prop(source, "read_by"), []):
            a = S(prop(entry, "actor"))
            readers.setdefault(a, {})
            readers[a].setdefault(S(source["id"]), {"at": prop(entry, "ts")})
    opened = readers.get(reporter, {})

    def sp(o: Any, extra: dict[str, Any]) -> dict[str, Any]:
        return {**o, **extra}

    return {
        "at": prop(snap, "generated"),
        "notebook": prop(snap, "notebook"),
        "sources": [sp(s, {"grade": nn(prop(s, "grade"), "?"), "cited_by": nn(prop(s, "cited_by"), []), "read_by": nn(prop(s, "read_by"), [])}) for s in snap["sources"]],
        "claims": snap["claims"],
        "questions": [sp(q, {"reopen_when": nn(prop(q, "reopen_when"), []), "resolves_via": nn(prop(q, "resolves_via"), [])}) for q in snap["questions"]],
        "decisions": [sp(d, {"text": prop(d, "decision")}) for d in snap["decisions"]],
        "sessions": snap["sessions"],
        "passed": [{"at": prop(p, "ts"), "text": prop(p, "text"), "reason": prop(p, "reason"), "url": prop(p, "url"), "by": prop(p, "actor")} for p in snap["passed"]],
        "log": [{"at": prop(x, "ts"), "text": prop(x, "text"), "by": prop(x, "actor")} for x in snap["log"]],
        "leads": [
            {"url": prop(x, "url"), "title": prop(x, "title"), "snippet": nn(prop(x, "snippet"), prop(x, "note")), "query": prop(x, "query"), "by": prop(x, "actor"), "at": prop(x, "ts")}
            for x in snap["leads"]
            if prop(x, "state") == "open"
        ],
        "guidance": [{"id": prop(d, "id"), "text": prop(d, "text"), "at": prop(d, "ts"), "by": prop(d, "actor")} for d in snap["directives"] if prop(d, "state") == "active"],
        "opened": opened,
        "readers": readers,
        "events": nn(prop(ev, "events"), []),
    }


def read_story(root: str) -> dict[str, Any]:
    """The story records a package reads; a missing or broken file reads as empty."""

    def safe(name: str, fallback: Any) -> Any:
        try:
            return nn(read_json(os.path.join(story_dir(root), name), fallback), fallback)
        except Exception:  # noqa: BLE001
            return fallback

    return {
        "commission": safe("commission.json", None),
        "audiences": nn(prop(safe("audiences.json", {"audiences": []}), "audiences"), []),
        "readerQuestions": nn(prop(safe("reader-questions.json", {"questions": []}), "questions"), []),
        "projections": nn(prop(safe("outline.json", {"projections": []}), "projections"), []),
        "derived": list(js.obj_order(nn(prop(safe("derivations.json", {"derivations": {}}), "derivations"), {})).keys()),
    }


# ---- collect ------------------------------------------------------------------------------


def _by_id_key(a: Any, b: Any) -> int:
    x = a if isinstance(a, str) else a["id"]
    y = b if isinstance(b, str) else b["id"]
    c = locale_compare(re.sub(r"[0-9]+", "", x, count=1), re.sub(r"[0-9]+", "", y, count=1))
    if c:
        return c
    d = js.to_number(re.sub(r"[^0-9]+", "", x)) - js.to_number(re.sub(r"[^0-9]+", "", y))
    return 0 if d != d or d == 0 else (-1 if d < 0 else 1)


by_id = functools.cmp_to_key(_by_id_key)


def collect(root: str, *, require_signoff: bool = False, snap: Any = None, pallet: Any = _DEFAULT, flip: Callable[..., str] | None = None) -> dict[str, Any]:
    root = os.path.abspath(root)
    if pallet is _DEFAULT:
        pallet = pallet_runner() if pallet_available() else None
    nb = manifest(root)
    if not nb:
        raise ValueError(f"{root} is not a flip notebook (no index.md with flip frontmatter).")
    if snap is None:
        snap = snapshot(root, "", flip)
    if not truthy(prop(snap, "answers")):
        snap.update(composed(root, snap))
    story = read_story(root)
    rights = read_rights(root)
    recorded = read_derivations(root)
    fversion = flip_version(flip)

    ids = {x["id"] for group in ("sources", "claims", "questions", "decisions") for x in snap[group]}
    piece = choose_piece(root, snap, story)
    piece["cited"] = cited_ids(piece["text"], lambda i: i in ids)
    bracketed = cited_ids(piece["text"])
    piece["unknown"] = [i for i in bracketed if i not in ids]

    claim_by_id = {c["id"]: c for c in snap["claims"]}
    source_by_id = {s["id"]: s for s in snap["sources"]}

    included: dict[str, None] = {}

    def walk(cid: Any) -> None:
        if cid in included or cid not in claim_by_id:
            return
        included[cid] = None
        for up in nn(prop(claim_by_id[cid], "derives_from"), []):
            walk(up)

    for cid in piece["cited"]:
        if is_claim_id(cid):
            walk(cid)
    claims = sorted((claim_by_id[i] for i in included), key=by_id)

    figures = read_figures(root, piece)
    source_ids: dict[str, None] = {}
    for c in claims:
        for s in [*nn(prop(c, "sources"), []), *nn(prop(c, "about"), [])]:
            source_ids.setdefault(s, None)
    for i in piece["cited"]:
        if i in source_by_id:
            source_ids.setdefault(i, None)
    for f in figures:
        for s in f["sources"]:
            source_ids.setdefault(s, None)

    sources = []
    for sid in sorted(source_ids, key=by_id):
        s = source_by_id.get(sid)
        if not s:
            continue
        local = prop(s, "local")
        held = safe_join(root, local) if truthy(local) else None
        exists = bool(held) and os.path.isfile(held)
        sha = sha256_file(held) if exists else None
        standing = rights_of(rights, sid)
        custody_sha = P(s, "custody", "sha256")
        sources.append(
            {
                **s,
                "heldPath": held if exists else None,
                "heldBytes": os.stat(held).st_size if exists else None,
                "heldSha": sha,
                "custodyOk": (sha == custody_sha) if (exists and truthy(custody_sha)) else None,
                "rights": standing,
                "suggestion": None if standing["decided"] else suggest_rights(s),
                "tables": _table_summaries(held) if exists else [],
            }
        )
    datasets = [s for s in sources if s["tables"]]

    pinned = pinned_datasets(root, pallet)
    derivation_sources = sources_for(figures, pinned)
    numbers = _trace_numbers(root, piece, claim_by_id=claim_by_id, source_by_id=source_by_id, sources=sources, figures=figures, recorded=recorded, derivation_sources=derivation_sources)
    claim_derivations = [check_derivation(c, spec, derivation_sources) for c in claims for spec in recorded.get(c["id"], [])]
    projection = nn(piece.get("projection"), None)
    verdict = gate({"piece": piece, "claims": snap["claims"], "projection": projection, "figures": figures, "rights": rights, "requireSignoff": require_signoff})
    blocks, warnings = verdict["blocks"], verdict["warnings"]
    for i in piece["unknown"]:
        blocks.append({"code": "unknown-ref", "ref": i, "text": f"The piece cites {i}, which the notebook does not have."})
    for s in sources:
        if s["custodyOk"] is False:
            blocks.append({"code": "custody", "ref": s["id"], "text": f"The held copy of {S(s['id'])} no longer matches the hash recorded when it was captured."})
    if nb.get("renders_public") == "false":
        warnings.append({"code": "policy", "text": "The notebook’s flip policy says its renders are not public (renders_public: false). Releasing this package publishes one; that is a person’s decision."})
    if nb.get("source_trail_public") == "false":
        warnings.append({"code": "policy", "text": "The notebook’s flip policy keeps the source trail private (source_trail_public: false). The package publishes source titles, addresses, hashes and retrieval dates so a reader can check them."})
    for n in numbers:
        for t in n["trace"]:
            if t["kind"] == "derivation" and (truthy(t["error"]) or not agrees(t["recomputed"], t["published"], n["digits"])):
                said = f"could not run: {S(t['error'])}" if truthy(t["error"]) else f"gives {S(t['recomputed'])}, which does not print as {S(n['text'])}"
                blocks.append({"code": "derivation", "ref": t["claim"], "text": f"{S(t['claim'])}'s recorded derivation {said}."})
    for f in figures:
        if truthy(f.get("error")):
            warnings.append({"code": "figure", "ref": f["id"], "text": f"Figure {S(f['id'])}: {S(f['error'])}"})
    blocked = {b["ref"] for b in blocks if b["code"] == "derivation"}
    for d in claim_derivations:
        if not d["agrees"] and d["claim"] not in blocked:
            blocked.add(d["claim"])
            said = f"could not run: {S(d['error'])}" if truthy(d["error"]) else f"now gives {S(d['recomputed'])}"
            blocks.append({"code": "derivation", "ref": d["claim"], "text": f"{S(d['claim'])}'s recorded derivation of {S(nn(d['stated'], 'its number'))} {said}."})
    for p in pinned:
        if truthy(p["error"]):
            warnings.append({"code": "dataset", "ref": p["id"], "text": f"Pinned dataset {S(p['id'])}: {S(p['error'])}"})
        elif truthy(P(p, "export", "refused")):
            warnings.append({"code": "dataset", "ref": p["id"], "text": f"Pinned dataset {S(p['id'])} goes out as a pointer only: {S(p['export']['refused'])}"})
    verdict["ok"] = len(blocks) == 0

    left_out = {"claims": len(snap["claims"]) - len(claims), "sources": len(snap["sources"]) - len(sources)}
    return {
        "root": root, "nb": nb, "snap": snap, "story": story, "rights": rights, "recorded": recorded, "flipVersion": fversion, "piece": piece,
        "claims": claims, "sources": sources, "datasets": datasets, "figures": figures, "numbers": numbers, "projection": projection,
        "verdict": verdict, "leftOut": left_out, "requireSignoff": require_signoff, "pinned": pinned, "claimDerivations": claim_derivations,
    }


def pinned_datasets(root: str, pallet: Any = None) -> list[dict[str, Any]]:
    """The datasets the notebook pinned through pallet, each made ready to publish and read for derivations."""
    out = []
    for x in read_pins(root):
        pin = x["pin"]
        entry: dict[str, Any] = {"id": x["id"], "pin": pin, "sha": x["sha"], "info": release_info(root, pin), "export": None, "rows": None, "error": None}
        try:
            entry["export"] = export_pinned(root, pin, run=pallet)
            if truthy(entry["export"].get("error")):
                entry["error"] = entry["export"]["error"]
        except Exception as e:  # noqa: BLE001
            entry["error"] = f"it could not be exported: {e}"
        try:
            entry["rows"] = pinned_rows(root, pin)["rows"]
        except Exception as e:  # noqa: BLE001
            entry["rowsError"] = str(e)
        out.append(entry)
    return out


def sources_for(figures: list[dict[str, Any]], pinned: list[dict[str, Any]] | None = None) -> dict[str, Callable[[str], Any]]:
    """What a derivation can read: a figure's rows by id, a pinned dataset's rows by id."""
    fig = {f["id"]: f["rows"] for f in figures if not truthy(f.get("error"))}
    ds = {p["id"]: p["rows"] for p in (pinned or []) if truthy(p.get("rows"))}
    return {"figure": lambda i: nn(fig.get(i), None), "dataset": lambda i: nn(ds.get(i), None)}


def check_derivation(claim: dict[str, Any], spec: Any, sources: Any) -> dict[str, Any]:
    """A claim's recorded derivation run now, against the number the claim states."""
    stated_text = nn(prop(claim, "value"), nn(prop(spec, "number"), None))
    stated = stated_number(stated_text)
    r = run_derivation(spec, sources)
    digits = nn(prop(spec, "digits"), None if stated_text is None else digits_of(stated_text))
    ok = not truthy(r["error"]) and stated is not None and agrees(r["value"], stated, digits)
    return {"claim": claim["id"], "stated": stated, "statedText": stated_text, "digits": digits, "spec": spec, "recomputed": r["value"], "rows": r["rows"], "used": r["used"], "excluded": r["excluded"], "error": r["error"], "agrees": ok}


def choose_piece(root: str, snap: dict[str, Any], story: dict[str, Any]) -> dict[str, Any]:
    """The piece: an accepted projection's manuscript, else flip's current draft, else the answers."""
    accepted = [p for p in nn(prop(story, "projections"), []) if prop(p, "state") in ("accepted", "released")]
    p = accepted[-1] if accepted else None
    if p:
        text = _manuscript_of(root, p)
        if js.trim(text):
            m = prop(p, "manuscript")
            path = nn(prop(m, "path"), None) if (isinstance(m, (dict, list)) or m is None) else None
            return {"kind": "projection", "title": nn(prop(p, "title"), None), "text": text, "projection": p, "path": path, "version": None}
    draft = prop(snap, "draft")
    dtext = prop(draft, "text")
    if isinstance(dtext, str) and js.trim(dtext):
        return {"kind": "draft", "title": None, "text": dtext, "path": prop(draft, "path"), "version": prop(draft, "version"), "projection": None}
    answers = prop(snap, "answers")
    answered = [q for q in snap["questions"] if truthy(prop(answers, q["id"]))]
    if answered:
        text = "\n\n".join(f"## {S(prop(q, 'text'))}\n\n{S(answers[q['id']])}" for q in answered)
        return {"kind": "answers", "title": prop(snap["notebook"], "title"), "text": text, "path": None, "version": None, "projection": None}
    return {"kind": "none", "title": prop(snap["notebook"], "title"), "text": "", "path": None, "version": None, "projection": None}


_MD = re.compile(r"\.md\Z")
_VERSION = re.compile(r"v[0-9]+\Z")
_BEAT = re.compile(js.BOL_M + r"<!-- beat [^\n]*-->\n?")


def _manuscript_of(root: str, p: Any) -> str:
    def read(rel: Any) -> str:
        path = safe_join(root, rel)
        if path and os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read().decode("utf-8", "replace")
        return ""

    m = prop(p, "manuscript")
    if isinstance(m, str):
        return read(m) if _MD.search(m) and "\n" not in m else m
    if truthy(prop(m, "text")):
        return prop(m, "text")
    if truthy(prop(m, "path")):
        return read(prop(m, "path"))
    if _VERSION.match(S(nn(prop(m, "version"), ""))):
        saved = read(f"drafts/{S(m['version'])}/draft.md")
        if js.trim(saved):
            return _BEAT.sub("", saved)
    texts = []
    for b in nn(prop(p, "beats"), []):
        d = prop(b, "draft")
        if isinstance(d, str):
            t = read(d) if _MD.search(d) and "\n" not in d else d
        else:
            t = nn(prop(d, "text"), "")
        if js.trim(S(t)):
            texts.append(S(t))
    return "\n\n".join(texts)


_PART = re.compile(r"[A-Za-z0-9_-]+\.json\Z")


def read_figures(root: str, piece: dict[str, Any]) -> list[dict[str, Any]]:
    """The figures the piece uses: those its beats name, or every figure the notebook holds."""
    d = os.path.join(root, "analysis", "figures")
    try:
        with open(os.path.join(d, "index.json"), "rb") as fh:
            index = loads(fh.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return []
    if not js.strict_eq(prop(index, "version"), 1) or not isinstance(prop(index, "figures"), list):
        return []
    named = {b["figure"] for b in nn(P(piece, "projection", "beats"), []) if truthy(prop(b, "figure"))}
    out: list[dict[str, Any]] = []
    for item in index["figures"]:
        if not FIGURE_KEY.match(S(nn(prop(item, "id"), ""))) or (named and item["id"] not in named):
            continue
        if prop(item, "kind") == "chart":
            out.append(read_kept_chart(d, item))
            continue
        try:
            try:
                with open(os.path.join(d, item["id"], "figure.json"), "rb") as fh:
                    f = loads(fh.read().decode("utf-8", "replace"))
            except FileNotFoundError as e:
                raise ValueError(f"ENOENT: no such file or directory, open '{e.filename}'") from None
            parts = prop(f, "parts")
            metrics = prop(f, "metrics")
            if not isinstance(parts, list) or not all(isinstance(x, str) and _PART.match(x) for x in parts) or not isinstance(metrics, list) or len(metrics) < 2:
                raise ValueError("invalid figure definition")
            rows: list[Any] = []
            for part in parts:
                with open(os.path.join(d, item["id"], part), "rb") as fh:
                    got = loads(fh.read().decode("utf-8", "replace"))
                rows.extend(got if isinstance(got, list) else [got])
            if not rows or len({js._zkey(prop(r, "id")) for r in rows}) != len(rows):
                raise ValueError("invalid figure rows")
            figure = {
                "id": item["id"],
                "title": nn(prop(f, "title"), prop(item, "title")),
                "geography": nn(prop(f, "geography"), ""),
                "regionLabel": nn(prop(f, "regionLabel"), "Region"),
                "method": nn(prop(f, "method"), ""),
                "sources": [s for s in nn(prop(f, "sources"), []) if isinstance(s, str)],
                "hashes": nn(prop(f, "hashes"), {}),
                "metrics": metrics,
                "width": prop(f, "width"),
                "height": prop(f, "height"),
                "parts": parts,
            }
            figure["rows"] = rows
            figure["stats"] = figure_statistics(figure, rows)
            out.append(figure)
        except Exception as e:  # noqa: BLE001
            out.append({"id": item["id"], "title": prop(item, "title"), "error": f"This figure could not be read: {e}.", "sources": [], "metrics": [], "rows": [], "stats": []})
    return out


_ANCESTOR = re.compile(r"(\.[^.\[\]]+|\[[0-9]+\])\Z")


def _ancestors(path: str) -> list[str]:
    """ "a[1].b.c" → ["a[1].b.c", "a[1].b", "a[1]", "a", ""] """
    out = [path]
    p = path
    while p:
        p = _ANCESTOR.sub("", p, count=1)
        if p == out[-1]:
            break
        out.append(p)
    return out


def _collect_leaves(v: Any, path: str, parent: str, out: dict[str, Any]) -> None:
    if len(out["leaves"]) > 400_000:
        return
    if js.is_finite(v):
        out["leaves"].append({"path": path, "parent": parent, "value": v})
    elif isinstance(v, str):
        if js.u16len(v) <= 16:
            out["strings"].setdefault(parent, set()).add(v)
    elif isinstance(v, list):
        for k, x in enumerate(v):
            _collect_leaves(x, f"{path}[{k}]", f"{path}[{k}]", out)
    elif isinstance(v, dict):
        for k, x in js.obj_order(v).items():
            _collect_leaves(x, f"{path}.{k}" if path else k, path, out)


def _printing_as(printed: Any, digits: Any, *, magnitude: bool = False) -> Callable[[Any], bool]:
    """``prints_as(candidate, printed, digits, {magnitude})`` with the printed side worked out once,
    for searching every leaf of a held file. Leaves are finite numbers already."""
    b = abs(js.to_number(printed)) if magnitude else js.to_number(printed)
    tol = 0.5 * js.js_pow(10, -js.to_number(digits)) + TOLERANCE

    def test(candidate: Any) -> bool:
        a = js.num(candidate)
        return abs((abs(a) if magnitude else a) - b) <= tol

    return test


def _trace_numbers(root: str, piece: dict[str, Any], *, claim_by_id: dict, source_by_id: dict, sources: list, figures: list, recorded: dict, derivation_sources: Any) -> list[dict[str, Any]]:
    """How each number the piece prints is held up: a recorded derivation, a held file, a claim, or nothing."""
    numbers = numbers_in(piece["text"])
    cache: dict[str, Any] = {}

    def held_json(sid: str) -> Any:
        if sid in cache:
            return cache[sid]
        leaves = None
        s = next((x for x in sources if x["id"] == sid), None)
        if s and truthy(s["heldPath"]) and re.search(r"\.json\Z", s["heldPath"], re.I) and s["heldBytes"] <= TRACE_LIMIT:
            try:
                leaves = {"leaves": [], "strings": {}}
                with open(s["heldPath"], "rb") as fh:
                    _collect_leaves(loads(fh.read().decode("utf-8", "replace")), "", "", leaves)
            except Exception:  # noqa: BLE001
                leaves = None
        cache[sid] = leaves
        return leaves

    for n in numbers:
        claim_refs = [i for i in n["refs"] if i in claim_by_id]
        n["claims"] = claim_refs
        trace: list[dict[str, Any]] = []
        n["trace"] = trace
        # 1. a recorded derivation on a claim cited here, whose value prints as this number.
        for cid in claim_refs:
            c = claim_by_id[cid]
            for spec in recorded.get(cid, []):
                stated = nn(prop(c, "value"), prop(spec, "number"))
                if js.nullish(stated):
                    continue
                published = stated_number(stated)
                if not prints_as(published, n["value"], n["digits"]):
                    continue
                r = run_derivation(spec, derivation_sources)
                frm = nn(r["source"], {})
                trace.append(
                    {
                        "kind": "derivation", "claim": cid, "spec": spec, "from": prop(spec, "from"),
                        "figure": frm["id"] if prop(frm, "kind") == "figure" else None,
                        "dataset": frm["id"] if prop(frm, "kind") == "dataset" else None,
                        "published": published, "recomputed": r["value"], "used": r["used"], "excluded": r["excluded"], "error": r["error"],
                    }
                )
        # 2. the claim's own words carry the number.
        for cid in claim_refs:
            c = claim_by_id[cid]
            if any(prints_as(v["value"], n["value"], n["digits"]) and js.strict_eq(v["digits"], n["digits"]) for v in numbers_in_claim(prop(c, "text"))):
                trace.append({"kind": "claim", "claim": cid})
        # 3. a value in a held JSON file the block or its claims cite.
        near: dict[str, None] = {i: None for i in n["refs"] if i in source_by_id}
        for cid in claim_refs:
            for s in nn(prop(claim_by_id[cid], "sources"), []):
                near.setdefault(s, None)
        for sid in near:
            held = held_json(sid)
            if not held:
                continue
            magnitude = False
            near_value = _printing_as(n["value"], n["digits"])
            hits = [leaf for leaf in held["leaves"] if near_value(leaf["value"])]
            if not hits and n["value"] > 0:
                in_magnitude = _printing_as(n["value"], n["digits"], magnitude=True)
                hits = [leaf for leaf in held["leaves"] if in_magnitude(leaf["value"])]
                magnitude = len(hits) > 0
            if not hits:
                continue
            if n["ids"]:
                words = prop(n, "words")

                def pinned_ok(leaf: dict[str, Any]) -> bool:
                    by_id_ = any(z in leaf["path"] or any(z in held["strings"].get(a, ()) for a in _ancestors(leaf["parent"])) for z in n["ids"])
                    by_word = not truthy(prop(words, "length")) or any(w in leaf["path"].lower() for w in words)
                    return by_id_ and by_word

                pinned = [leaf for leaf in hits if pinned_ok(leaf)]
                if pinned:
                    trace.append({"kind": "file", "source": sid, "path": pinned[0]["path"], "value": pinned[0]["value"], "matches": len(pinned), "magnitude": magnitude, "pinned": n["ids"]})
                else:
                    trace.append({"kind": "file", "source": sid, "path": hits[0]["path"], "value": hits[0]["value"], "matches": max(len(hits), 4), "magnitude": magnitude, "unpinned": True})
                continue
            specific = significant(n) >= 3 and len(hits) == 1
            trace.append({"kind": "file", "source": sid, "path": hits[0]["path"], "value": hits[0]["value"], "matches": 1 if specific else max(len(hits), 4), "magnitude": magnitude})
        if any(t["kind"] == "derivation" for t in trace):
            n["status"] = "derivation"
        elif any(t["kind"] == "file" and t["matches"] <= 3 for t in trace):
            n["status"] = "file"
        elif any(t["kind"] == "claim" for t in trace):
            n["status"] = "claim"
        else:
            n["status"] = "ambiguous" if trace else "none"
    return numbers


def _table_summaries(path: str) -> list[dict[str, Any]]:
    try:
        return [{"name": t["name"], "entry": nn(t.get("entry"), None), "columns": len(t["header"]), "rows": len(t["rows"]), "delimiter": nn(t.get("delimiter"), None)} for t in tables_in(path)]
    except Exception:  # noqa: BLE001
        return []


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_join(root: str, rel: Any) -> str | None:
    """A path inside ``root``, or None if ``rel`` leads out of it."""
    p = os.path.abspath(os.path.join(root, S(rel)))
    return p if p == root or p.startswith(root + os.sep) else None


def preflight(plan: dict[str, Any]) -> dict[str, Any]:
    """A short pre-flight for the workbench: what blocks, what goes out as a pointer, what reproduces."""
    counts = {"derivation": 0, "file": 0, "claim": 0, "ambiguous": 0, "none": 0}
    for n in plan["numbers"]:
        counts[n["status"]] += 1
    piece = plan["piece"]
    return {
        "piece": {"kind": piece["kind"], "path": piece["path"], "title": title_of(plan), "cited": piece["cited"]},
        "ok": plan["verdict"]["ok"],
        "blocks": plan["verdict"]["blocks"],
        "warnings": plan["verdict"]["warnings"],
        "claims": [{"id": c["id"], "status": prop(c, "status"), "established": prop(c, "status") in ESTABLISHED, "setAside": prop(c, "status") in SET_ASIDE} for c in plan["claims"]],
        "sources": [
            {
                "id": s["id"], "title": prop(s, "title"), "url": nn(prop(s, "url"), None), "grade": prop(s, "grade"), "kind": nn(prop(s, "kind"), None),
                "held": bool(s["heldPath"]), "bytes": s["heldBytes"], "dataset": len(s["tables"]) > 0,
                "figure": [f["id"] for f in plan["figures"] if s["id"] in f["sources"]], "rights": s["rights"], "suggestion": s["suggestion"],
            }
            for s in plan["sources"]
        ],
        "figures": [
            {"id": f["id"], "title": prop(f, "title"), "sources": f["sources"], "rows": nn(f.get("rowCount"), len(f["rows"])), "include": figure_rows(plan["rights"], f["id"]), "error": nn(f.get("error"), None), "stats": len(f["stats"])}
            for f in plan["figures"]
        ],
        "numbers": {"total": len(plan["numbers"]), **counts, "figureStats": sum(len(f["stats"]) for f in plan["figures"])},
        "leftOut": plan["leftOut"],
    }


_H1 = re.compile(js.BOL_M + r"#" + js.S + r"+(" + js.DOT + r"+)" + js.EOL_M)


def title_of(plan: dict[str, Any]) -> Any:
    m = _H1.search(plan["piece"]["text"])
    h1 = js.trim(m.group(1)) if m else UNDEF
    return nn(plan["piece"]["title"], nn(h1, P(plan, "snap", "notebook", "title")))

