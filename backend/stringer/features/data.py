"""data: datasets with custody, through pallet, and the derivations that make a claim's number
recomputable.

Each notebook has its own pallet store at ``<notebook>/data/store``, its reviewed specs at
``<notebook>/data/specs/``, and one pin per dataset at ``<notebook>/story/pins/<id>.json``. This
feature also writes ``story/derivations.json`` (the package feature reads it): a derivation is run
when it is recorded and refused unless it reproduces the number the claim states.

Reads
  GET /api/nb/{slug}/data       the picture, with whether pallet is available and drafts to review
                                (``draftForms``: each draft's form, ``draftInferred``: what was inferred)

Commands (POST /api/commands/<name>; ``slug`` names the notebook)
  data-adopt        {source, entry?} | {url}, {id?}: pallet's draft spec, with what the tool could
                    infer accepted (``ACCEPT_INFERRED_SPEC``) and listed as ``inferred``; ``needs`` is
                    what a person must still give (always the rights). With ``rights`` (and nothing
                    else needed) it also describes the dataset, and with ``acquire: true`` it starts the
                    acquire-and-pin job: one decision brings a dataset in.
  data-describe     {spec} (the whole reviewed form), or {id, rights, set?, acquire?}: the draft with
                    the rights a person chose and any corrections (``set``: {"title": …,
                    "shape.fields.visits.unit": …}); registers it as the dataset's contract
  data-acquire      {id, pin?}  JOB: capture, shape and release, stopping at the first failure;
                    with ``pin: true`` then pins the release
  data-pin          {id}: pin the current release and record who pinned it
  data-verify       check every pin against the store
  data-issue        {id, title, effect, misuse?, instead?, field? | fields?, severity?}
  data-refresh      {id}: read ``pallet show`` again for a pinned dataset
  derivation-record {claim, from, op, …, number?} record, or {claim, number?, withdraw: true}
  derivation-try    the same, run and compared, never saved
  derivation-draft  JOB: ask the agent to propose derivations; each is run, and those that reproduce
                    exactly are kept as the agent's (``AUTO_KEEP_REPRODUCING_DRAFTS``)
  derivation-dismiss {claim, number?}: set aside the exceptions shown for a claim

The agent's file-drop. The agent appends derivations, one JSON object a line, to
``story/proposals/derivations.jsonl``: ``{claim, from: "figure:<id>" | "dataset:<id>", op, metric |
x, y, control, p?, where?, number?}``, the shape ``derivation-record`` takes. After each notebook
revision the standards step calls ``take_drops``: each new line is run, one that reproduces its
claim's number is recorded as the agent's exactly as a kept draft is (with the recomputation check
in flip), and one that does not is journaled in ``story/journal.jsonl`` as ``derivation.refused``
with the number stated, the number recomputed and why. The offset taken is kept in
``story/data-state.json`` (``{drop: {offset}}``).

Exceptions. Every derivation the agent tried that did not reproduce (from a draft or the drop) is a
``derivation.refused`` journal row; the picture's ``exceptions`` are the newest per claim and
number, until the number is recorded or a person dismisses it, and ``last_draft`` is the last
draft's counts.

Defaults (each a setting below)
  RECORD_RECOMPUTATION_IN_FLIP  a recorded derivation is also recorded on the claim in flip as a
      ``recomputation`` verification pointing at ``story/derivations.json#<claim>``: by the person
      who recorded it by hand, or by ``STANDARD_ACTOR`` when the number standard kept it. The note
      names the rule (``number@1``) and the derivation's digest (``recomputation_note``, the one
      place to switch to flip's ``--basis`` when it has one). Withdrawing a derivation cannot
      remove that record (flip's verifications are append-only), so a retracting ``inconclusive``
      test is recorded against the same reference.
  AUTO_KEEP_REPRODUCING_DRAFTS  the agent's drafts that reproduce their number are saved as the
      agent's; the rest are never saved and come back as ``exceptions`` with the mismatch.
  ACCEPT_INFERRED_SPEC  types, units, missing-value tokens and the key pallet inferred, and the
      title, description and edition label read from the notebook's own record, are accepted by
      default and shown for correction; only the rights (and whatever could not be inferred) wait
      on a person.

Pallet is called through one injectable runner (``settings.run``), with an argument list and a
timeout, never a shell string. When the data role is not filled, every pallet command answers 409
with the fix; derivations over figures need no pallet and keep working.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import math
import os
import re
import secrets
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from ..authz import need
from ..flip import FlipError
from ..logic import js_compat as js
from ..logic.data import DATASET_ID, MISSING, claim_numbers, draft_form, spec_problems, spec_toml
from ..logic.package import OPERATION_ARGS, OPERATIONS, agrees, derivation_list, digits_of, prints_as, run_derivation, source_of, stated_number
from ..logic.roles import role_by_id
from ..package._js import precision
from ..package.collect import read_figures, safe_join, sources_for
from ..package.pins import (
    pallet_available,
    pallet_message,
    pallet_runner,
    pin_file,
    pinned_rows,
    read_pins,
    read_show,
    release_info,
    show_cache_file,
    store_dir,
    valid_pin,
)
from ..package.records import DERIVATIONS_FILE
from ..package.tables import zip_entries
from ..store import dumps_js, now_iso, read_json, story_dir, write_json
from ..story import story_journal

name = "data"

#: A reproduced derivation is also a ``recomputation`` verification on the claim in flip.
RECORD_RECOMPUTATION_IN_FLIP = True
#: The agent's drafted derivations that reproduce their number are kept, as the agent's.
AUTO_KEEP_REPRODUCING_DRAFTS = True
#: What pallet and the notebook's record let the tool infer is accepted, and shown for correction.
ACCEPT_INFERRED_SPEC = True

#: Who records a check a standard applied (flip's ``tool:`` actors; never mistaken for a person).
STANDARD_ACTOR = "tool:stringer-standard"
#: The rule that settles a number, named in the check's note until flip carries a basis.
NUMBER_RULE = "number@1"

ASK_TIMEOUT = 120.0
#: The agent's file-drop for derivations (a JSON line each; see ``take_drops``), and where the
#: offset taken so far is kept.
DROP = os.path.join("proposals", "derivations.jsonl")
DROP_STATE = "data-state.json"
#: The newest derivation exceptions the picture carries.
EXCEPTIONS_SHOWN = 50
TABLE_EXT = re.compile(r"\.(csv|tsv|txt|psv|tab)\Z", re.I)
ZIP = re.compile(r"\.zip\Z", re.I)
WHERE_KEY = re.compile(r"[A-Za-z_][\w.-]{0,62}\Z")
SEVERITY = ["info", "caution", "warning"]


class _Settings:
    """Tests replace these: ``run(argv)`` -> {code, json, stdout, stderr} (sync or async);
    ``available()`` -> {ready, fix, detail}."""

    run: Callable[..., Any] | None = None
    available: Callable[[], dict[str, Any]] | None = None


settings = _Settings()
_state: dict[str, Any] = {"services": None, "default": None, "locks": {}}


class Refusal(Exception):
    """A refusal with a status; ``fix``, ``code`` and ``tried`` carry what the old answer did."""

    def __init__(self, message: str, status: int = 400, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra


def _clean(s: Any) -> str:
    return "" if s is None else js.trim(js.to_string(s))


def _env() -> dict[str, str]:
    services = _state["services"]
    return dict(services.settings.environ) if services is not None else dict(os.environ)


# ---- the data role ---------------------------------------------------------------------------


def role_state() -> dict[str, Any]:
    """Is the data role filled? From the roles check when it has run, else a look along PATH."""
    if settings.available is not None:
        return settings.available()
    fix = (role_by_id("data") or {}).get("fix", "")
    services = _state["services"]
    checks = getattr(services, "role_checks", None) if services is not None else None
    states = getattr(checks, "states", None) or []
    s = next((x for x in states if x.get("id") == "data"), None)
    if s and s.get("state") == "ready":
        return {"ready": True, "detail": s.get("detail"), "fix": ""}
    if pallet_available(_env()):
        return {"ready": True, "detail": "pallet found on PATH", "fix": ""}
    return {"ready": False, "detail": (s or {}).get("detail") or "pallet is not installed.", "fix": (s or {}).get("fix") or fix}


# ---- pallet's exit codes, in plain words ----------------------------------------------------

EXIT = {
    1: (500, "pallet failed unexpectedly"),
    2: (500, "pallet did not understand the request"),
    3: (422, "pallet found the spec, contract or data invalid"),
    4: (502, "pallet could not fetch it, or the custody it needs is missing"),
    5: (409, "verification failed: a hash, size or structure does not match"),
    6: (403, "refused by the dataset’s rights"),
    7: (409, "not ready for that step"),
    8: (404, "not found"),
}


def refusal(r: Any, step: str) -> Refusal | None:
    """A refusal for a pallet result that did not succeed, or None when it did."""
    if isinstance(r, dict) and r.get("code") == 0:
        return None
    said = pallet_message(r)
    code = r.get("code") if isinstance(r, dict) else None
    if code is None:
        if isinstance(r, dict) and r.get("timedOut"):
            return Refusal(f"{step}: pallet took too long and was stopped.", 504)
        fix = (role_by_id("data") or {}).get("fix", "")
        return Refusal(f"{step}: pallet could not be run{f' ({said})' if said else ''}. To fix: {fix}", 409, fix=fix)
    status, words = EXIT.get(code, (500, f"pallet exited with code {code}"))
    error = (r.get("json") or {}).get("error") if isinstance(r.get("json"), dict) else None
    return Refusal(f"{step}: {words}{f': {said}' if said else '.'}", status, code=code, pallet=error)


async def _run(argv: list[str]) -> dict[str, Any]:
    run = settings.run
    if run is None:
        # The runner is built for the app now serving (its environment: HOME, the desk, the
        # config). Kept while that environment is the same; a second app in the same process (the
        # tests make several) gets its own rather than the first one's.
        env = _env()
        key = tuple(sorted(env.items()))
        if _state["default"] is None or _state.get("default_env") != key:
            _state["default"], _state["default_env"] = pallet_runner(env=env), key
        return await asyncio.to_thread(_state["default"], argv)
    out = run(argv)
    return await out if inspect.isawaitable(out) else out


def _pallet_lock(root: str) -> asyncio.Lock:
    """One pallet command at a time per notebook store. Per event loop too: a lock waited on in
    one loop cannot be used from another (each test client runs its own)."""
    locks = _state["locks"]
    key = (root, id(asyncio.get_running_loop()))
    if key not in locks:
        locks[key] = asyncio.Lock()
    return locks[key]


async def pal(root: str, argv: list[str], step: str) -> tuple[dict[str, Any], Refusal | None]:
    store = store_dir(root)
    if not os.path.exists(os.path.join(store, "pallet-store.json")):
        os.makedirs(os.path.dirname(store), exist_ok=True)
        init = await _run(["init", "--store", store, "--json"])
        bad = refusal(init, "Making the notebook’s pallet store")
        if bad:
            raise bad
    r = await _run([*argv, "--store", store, "--json"])
    return r, refusal(r, step)


# ---- paths ----------------------------------------------------------------------------------


def specs_dir(root: str) -> str:
    return os.path.join(root, "data", "specs")


def held_dir(root: str) -> str:
    return os.path.join(root, "data", "held")


def derivations_file(root: str) -> str:
    return os.path.join(story_dir(root), DERIVATIONS_FILE)


def _write_atomic(file: str, data: bytes | str) -> None:
    os.makedirs(os.path.dirname(file), exist_ok=True)
    tmp = f"{file}.{secrets.token_hex(6)}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data.encode() if isinstance(data, str) else data)
    os.replace(tmp, file)


def id_from(text: Any) -> str:
    s = js.to_string("" if text is None else text).lower()
    s = re.sub(r"\.[a-z0-9]{2,4}\Z", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"\A-+|-+\Z", "", s)
    return s[:48] or "dataset"


def _sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _read_json_quiet(path: str, fallback: Any = None) -> Any:
    try:
        return read_json(path, fallback)
    except (ValueError, OSError):
        return fallback


# ---- the picture ----------------------------------------------------------------------------


def picture(root: str, snap: Any) -> dict[str, Any]:
    """Pinned datasets and the notebook's numbers. Reads files only; never runs pallet."""
    pins = read_pins(root)
    rows = story_journal(root).read()

    def last_pin(id_: str) -> Any:
        found = [r for r in rows if isinstance(r, dict) and r.get("event") == "data.pin" and r.get("dataset") == id_]
        return found[-1] if found else None

    datasets = []
    for x in pins:
        id_, pin, sha = x["id"], x["pin"], x["sha"]
        show = read_show(root, sha)
        show = show if isinstance(show, dict) else None
        info = release_info(root, pin)
        described_spec = _read_json_quiet(os.path.join(specs_dir(root), f"{id_}.json"))
        spec = described_spec.get("spec") if isinstance(described_spec, dict) and isinstance(described_spec.get("spec"), dict) else None
        pallet = (info or {}).get("pallet") or {}
        rights = (show or {}).get("rights") if (show or {}).get("rights") is not None else (pallet.get("rights") if pallet.get("rights") is not None else {"redistribution": pin.get("redistribution"), "license": pin.get("license")})
        rights = rights if isinstance(rights, dict) else {}
        own_fields = ((spec.get("shape") or {}).get("fields") or []) if spec else []
        fields = []
        for f in ((show or {}).get("fields") if (show or {}).get("fields") is not None else ((info or {}).get("fields") or [])):
            own = next((y for y in own_fields if isinstance(y, dict) and y.get("name") == f.get("name")), None)
            missing = None
            if spec:
                missing = {}
                for k in MISSING:
                    v = ((own or {}).get("missing") or {}).get(k)
                    if v is None:
                        v = (((spec.get("shape") or {}).get("missing")) or {}).get(k)
                    if v:
                        missing[k] = v
            states = (pallet.get("state_counts") or {}).get(f.get("name")) if info else None
            fields.append({"name": f.get("name"), "type": f.get("type"), "unit": f.get("unit"), "description": f.get("description"),
                           "missing": missing, "states": states})
        p = last_pin(id_)
        release_rows = next((r.get("rows") for r in ((show or {}).get("releases") or []) if isinstance(r, dict) and r.get("release_id") == pin.get("release_id")), None)
        issues = (show or {}).get("issues") if (show or {}).get("issues") is not None else (pallet.get("issues") or [])
        datasets.append({
            "id": id_,
            "title": ((show or {}).get("dataset") or {}).get("title") or (info or {}).get("title") or pin.get("title") or id_,
            "publisher": ((show or {}).get("dataset") or {}).get("publisher") or pallet.get("publisher"),
            "release_id": pin.get("release_id"),
            "current_release": (show or {}).get("current_release"),
            "pinned_at": pin.get("pinned_at") or (p or {}).get("ts"),
            "pinned_by": (p or {}).get("by"),
            "pin_sha": sha,
            "rows": pallet.get("row_count") if pallet.get("row_count") is not None else release_rows,
            "redistribution": rights.get("redistribution"),
            "redistribute_to": rights.get("redistribute_to") or [],
            "license": rights.get("license") if rights.get("license") is not None else pin.get("license"),
            "attribution": rights.get("attribution"),
            "prohibited_uses": rights.get("prohibited_uses") or [],
            "issues": [{"id": i.get("id"), "title": i.get("title"), "severity": i.get("severity"), "effect": i.get("effect") or "",
                        "misuse": i.get("misuse") or "", "instead": i.get("instead") or "", "fields": i.get("fields") or []}
                       for i in issues if isinstance(i, dict)],
            "fields": fields,
            "read": "pallet show" if show else "release files" if info else "pin only",
        })
    pinned = {p["id"] for p in pins}
    try:
        specs = sorted(os.listdir(specs_dir(root)))
    except OSError:
        specs = []
    drafts = [n[: -len(".draft.json")] for n in specs if n.endswith(".draft.json")]
    described = [n[:-5] for n in specs if n.endswith(".json") and not n.endswith(".draft.json") and n[:-5] not in pinned]
    recorded = read_derivations_raw(root)
    claims = (snap or {}).get("claims") or []
    numbers = []
    for c in claims:
        entry = {"id": c.get("id"), "status": c.get("status"), "text": js.to_string(c.get("text") if c.get("text") is not None else "")[:400],
                 "value": c.get("value"), "unit": c.get("unit"), "numbers": claim_numbers(c), "derivations": recorded.get(c.get("id"), [])}
        if entry["numbers"] or entry["derivations"]:
            numbers.append(entry)
    held = [{"id": s.get("id"), "title": s.get("title"), "file": os.path.basename(s["local"]), "zip": bool(ZIP.search(s["local"])),
             "bytes": (s.get("custody") or {}).get("bytes")}
            for s in (snap or {}).get("sources") or [] if s.get("local") and (TABLE_EXT.search(s["local"]) or ZIP.search(s["local"]))]
    last_draft = next((r for r in reversed(rows) if isinstance(r, dict) and r.get("event") == "derivation.draft"), None)
    return {"role": role_state(), "datasets": datasets, "drafts": drafts, "described": described, "numbers": numbers,
            "figures": figure_summaries(root), "held": held, "ops": [{"op": op, "args": OPERATION_ARGS[op]} for op in OPERATIONS],
            "exceptions": exceptions_of(rows, claims),
            "last_draft": {k: last_draft.get(k) for k in ("ts", "by", "proposed", "kept", "refused", "message")} if last_draft else None,
            "drop": {"file": f"story/{DROP}", "pending": drop_pending(root)},
            "settings": {"record_recomputation_in_flip": RECORD_RECOMPUTATION_IN_FLIP, "auto_keep_reproducing_drafts": AUTO_KEEP_REPRODUCING_DRAFTS,
                         "accept_inferred_spec": ACCEPT_INFERRED_SPEC}}


def figure_summaries(root: str) -> list[dict[str, Any]]:
    """Figures by their definitions only; their rows are read when a derivation runs."""
    d = os.path.join(root, "analysis", "figures")
    try:
        with open(os.path.join(d, "index.json"), encoding="utf-8") as fh:
            index = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for item in (index or {}).get("figures") or [] if isinstance(index, dict) else []:
        fid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(fid, str) or not re.match(r"[a-z][a-z0-9-]{0,63}\Z", fid):
            continue
        try:
            with open(os.path.join(d, fid, "figure.json"), encoding="utf-8") as fh:
                f = json.load(fh)
            out.append({"id": fid, "title": f.get("title") if f.get("title") is not None else item.get("title"),
                        "regionLabel": f.get("regionLabel") or "Region",
                        "metrics": [{"id": m.get("id"), "label": m.get("label"), "unit": m.get("unit"), "digits": m.get("digits")} for m in f.get("metrics") or []]})
        except (OSError, ValueError, AttributeError):
            continue
    return out


def read_derivations_raw(root: str) -> dict[str, list[Any]]:
    try:
        d = read_json(derivations_file(root), None) or {}
        return {k: derivation_list(v) for k, v in ((d.get("derivations") or {}) if isinstance(d, dict) else {}).items()}
    except (ValueError, OSError):
        return {}


# ---- derivations ----------------------------------------------------------------------------


def derivation_sources(root: str) -> dict[str, Any]:
    """What a derivation can read in this notebook: every figure's rows, every pinned release's rows."""
    figures = read_figures(root, {"projection": None})
    pinned = []
    for x in read_pins(root):
        try:
            pinned.append({"id": x["id"], "pin": x["pin"], "rows": pinned_rows(root, x["pin"])["rows"]})
        except Exception as error:  # noqa: BLE001 - a pin that cannot be read is said, not raised
            pinned.append({"id": x["id"], "pin": x["pin"], "rows": None, "error": str(error)})
    return {**sources_for(figures, pinned), "pinned": pinned}


def clean_spec(b: Any) -> dict[str, Any]:
    """A derivation as a person or the agent wrote it, checked and reduced to what is recorded."""
    b = b if isinstance(b, dict) else {}
    spec: dict[str, Any] = {}
    src = source_of(b.get("from"))
    if not src:
        raise Refusal("Say where the number is computed from: figure:<id> or dataset:<id>.")
    spec["from"] = f"{src['kind']}:{src['id']}"
    if b.get("op") not in OPERATIONS:
        raise Refusal(f"Choose an operation: {', '.join(OPERATIONS)}.")
    spec["op"] = b["op"]
    for a in OPERATION_ARGS[b["op"]]:
        key = a.replace("?", "")
        v = b.get(key)
        if key == "p":
            p = js.to_number(v)
            if not (p > 0 and p < 1):
                raise Refusal("A quantile needs p between 0 and 1 (0.5 is the median).")
            spec["p"] = p
        elif _clean(v):
            spec[key] = _clean(v)
        elif not a.endswith("?"):
            raise Refusal(f"{b['op']} needs {key}.")
    where = b.get("where")
    if isinstance(where, dict):
        entries = [(k, v) for k, v in where.items() if WHERE_KEY.match(k) and (len(v) if isinstance(v, list) else _clean(v) != "")]
        if len(entries) > 8:
            raise Refusal("A filter can name at most eight fields.")
        if entries:
            spec["where"] = {k: ([js.to_string(x) for x in v][:50] if isinstance(v, list) else js.to_string(v)) for k, v in entries}
    return spec


def _fmt(v: Any) -> str:
    return js.num_str(precision(v, 8)) if js.is_finite(v) else js.to_string(v)


def _has_value(claim: dict[str, Any]) -> bool:
    v = claim.get("value")
    return v is not None and js.trim(js.to_string(v)) != ""


def try_derivation(snap: Any, body: Any, sources: Any) -> dict[str, Any]:
    """Run a derivation for a claim and compare it with the number the claim states. A claim's
    recorded value is its number; a claim without one needs ``number``, which must be in its
    words, and exactly one number in its words may agree with the result."""
    body = body if isinstance(body, dict) else {}
    claim = next((c for c in (snap or {}).get("claims") or [] if c.get("id") == body.get("claim")), None)
    if not claim:
        raise Refusal("Name a claim the notebook has.")
    spec = clean_spec(body)
    result = run_derivation(spec, sources)
    numbers = claim_numbers(claim)
    matches = [] if result["error"] else [n for n in numbers if agrees(result["value"], n["value"], n["digits"])]
    stated = None
    reason = None
    if _has_value(claim):
        stated = numbers[0] if numbers else None
        if not stated:
            reason = f"{claim['id']}'s recorded value \"{js.to_string(claim['value'])}\" is not a number."
    elif body.get("number") is not None and _clean(body.get("number")) != "":
        n = stated_number(body["number"])
        stated = next((x for x in numbers if n is not None and prints_as(x["value"], n, x["digits"]) and digits_of(body["number"]) == x["digits"]), None) \
            or next((x for x in numbers if n is not None and prints_as(n, x["value"], x["digits"])), None)
        if not stated:
            reason = f"{claim['id']} does not state {_clean(body['number'])}. Its words carry {', '.join(x['text'] for x in numbers) or 'no number'}."
    else:
        reason = (f"{claim['id']} has no recorded value. Say which of its numbers this reproduces: {', '.join(x['text'] for x in numbers)}."
                  if numbers else f"{claim['id']} states no number to reproduce.")
    if not reason and result["error"]:
        reason = f"The derivation could not run: {result['error']}."
    if not reason and not agrees(result["value"], stated["value"], stated["digits"]):
        reason = f"It gives {_fmt(result['value'])}, which does not print as {stated['text']}."
    if not reason and not _has_value(claim) and len(matches) > 1:
        reason = (f"{_fmt(result['value'])} agrees with more than one number {claim['id']} states "
                  f"({', '.join(m['text'] for m in matches)}), so it is not clear which it reproduces.")
    return {"claim": claim["id"], "spec": spec, "result": result, "stated": stated, "matches": [m["text"] for m in matches],
            "ok": not reason, "reason": reason}


def record_derivation(root: str, snap: Any, body: Any, by: str, sources: Any = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record a derivation that reproduces its claim's number, or refuse it. Returns the tried
    result and the record as saved. The caller holds the notebook's write lock."""
    sources = derivation_sources(root) if sources is None else sources
    t = try_derivation(snap, body, sources)
    if not t["ok"]:
        raise Refusal(f"Not recorded: {t['reason']}", 409, tried=t)
    claim = next(c for c in snap["claims"] if c.get("id") == t["claim"])
    has_value = _has_value(claim)
    r = t["result"]
    saved = {**t["spec"], **({} if has_value else {"number": t["stated"]["text"]}), "recomputed": r["value"], "rows": r["rows"], "used": r["used"],
             **({"excluded": r["excluded"]} if r["excluded"] else {}), "by": by, "at": now_iso()}
    if (r.get("source") or {}).get("kind") == "dataset":
        p = next((x for x in sources.get("pinned") or [] if x["id"] == r["source"]["id"]), None)
        if p:
            saved["pin"] = {"release_id": p["pin"].get("release_id"), "manifest_sha256": p["pin"].get("manifest_sha256")}
    every = read_derivations_raw(root)
    kept = [] if has_value else [s for s in every.get(t["claim"], []) if stated_number(s.get("number")) != t["stated"]["value"]]
    every[t["claim"]] = [*kept, saved]
    save_derivations(root, every)
    return t, saved


def withdraw_derivation(root: str, snap: Any, claim: Any, number: Any) -> list[dict[str, Any]]:
    """Remove a claim's derivation (or the one for ``number``). Returns the records removed."""
    if not any(c.get("id") == claim for c in (snap or {}).get("claims") or []):
        raise Refusal("Name a claim the notebook has.")
    every = read_derivations_raw(root)
    before = every.get(claim, [])
    n = None if number is None or _clean(number) == "" else stated_number(number)
    left = [] if n is None else [s for s in before if stated_number(s.get("number")) != n]
    if len(left) == len(before):
        raise Refusal(f"{claim} has no recorded derivation{'' if n is None else f' for {js.to_string(number)}'}.", 404)
    if left:
        every[claim] = left
    else:
        every.pop(claim, None)
    save_derivations(root, every)
    return [s for s in before if s not in left]


def save_derivations(root: str, every: dict[str, list[Any]]) -> None:
    def order(k: str) -> float:
        n = js.to_number(k[1:])
        return float("inf") if math.isnan(n) else n

    derivations = {k: (v[0] if len(v) == 1 else v) for k, v in sorted(every.items(), key=lambda kv: order(kv[0])) if v}
    write_json(derivations_file(root), {"derivations": derivations})


# ---- exceptions: what was tried and did not reproduce ------------------------------------------


def exceptions_of(rows: list[Any], claims: list[Any]) -> list[dict[str, Any]]:
    """The derivations tried for a claim that did not reproduce its number, from the journal's
    ``derivation.refused`` rows: the newest per claim and number, until that number is recorded
    or a person dismisses it. So they survive a reload and are the same for everyone."""
    known = {c.get("id") for c in claims or [] if isinstance(c, dict)}
    open_: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("claim"), str):
            continue
        ev, claim, number = r.get("event"), r["claim"], js.to_string(r.get("number") if r.get("number") is not None else "")
        if ev == "derivation.refused":
            open_.pop((claim, number), None)
            open_[(claim, number)] = r
        elif ev == "derivation.record" or ev == "derivation.dismiss":
            for key in [k for k in open_ if k[0] == claim and ((ev == "derivation.dismiss" and not number) or k[1] in (number, ""))]:
                open_.pop(key)
    out = [{"claim": r["claim"], "number": r.get("number"), "stated": r.get("stated"), "result": r.get("recomputed"),
            "reason": r.get("reason"), "spec": r.get("spec"), "via": r.get("via"), "line": r.get("line"),
            "by": r.get("by"), "at": r.get("ts")} for r in open_.values() if r["claim"] in known]
    return out[-EXCEPTIONS_SHOWN:]


def drop_pending(root: str) -> int:
    """Bytes of the derivations drop not yet taken (so a line appended changes the picture)."""
    try:
        size = os.path.getsize(os.path.join(story_dir(root), DROP))
    except OSError:
        return 0
    state = _read_json_quiet(os.path.join(story_dir(root), DROP_STATE), {}) or {}
    taken = int(((state.get("drop") or {}).get("offset")) or 0) if isinstance(state, dict) else 0
    return size - taken if size >= taken else size


def drop_body(line: Any) -> dict[str, Any]:
    """A drop line as ``derivation-record`` takes it (``claim``, ``from``, ``op``, its arguments,
    ``where``, ``number``); anything else on the line is ignored."""
    line = line if isinstance(line, dict) else {}
    keys = ("claim", "from", "op", "metric", "x", "y", "control", "p", "where", "number")
    return {k: line[k] for k in keys if k in line and line[k] is not None}


# ---- the recomputation check in flip ------------------------------------------------------------


def derivation_digest(saved: dict[str, Any]) -> str:
    """The sha256 of a derivation record as it is saved: what the check in flip ran against."""
    return hashlib.sha256(dumps_js(saved).encode()).hexdigest()


def standard_tag(desk: str | None, commission: Any = None) -> str:
    """How the standards feature names the number rule in force, so its own idempotency check
    sees a recomputation this feature already recorded. Falls back to the desk default."""
    from ..logic import standards as S

    base = dict(S.DEFAULT_STANDARDS)
    try:
        from ..standards_io import load_desk_standards, validate_commission

        found, problems, _ = load_desk_standards(desk) if desk else (base, ["no desk"], "")
        base = found if not problems else base
        commission = commission if commission and not validate_commission(commission) else None
    except Exception:  # noqa: BLE001 - without the standards' files, the desk default names the rule
        commission = None
    try:
        std = S.effective(base, commission)
    except Exception:  # noqa: BLE001
        std = S.effective(dict(S.DEFAULT_STANDARDS), None)
    ref = S._std_ref(std)
    return f"standard {ref['id']} v{ref['version']} rule {S._rule_ref(std, 'number')} (digest {str(ref['digest'])[:12]})"


def recomputation_note(claim: str, saved: dict[str, Any], digest: str, tag: str, *, by_standard: bool) -> str:
    """The note on the recomputation check. The rule and the derivation's digest travel here
    until flip's ``--basis`` is installed; switch this one function then."""
    number = saved.get("number") if saved.get("number") is not None else "its recorded value"
    how = f"{saved.get('op')} of {saved.get('from')}"
    who = f"Settled by {tag}" if by_standard else f"Recomputed by hand under rule {NUMBER_RULE} ({tag})"
    return (f"{who}: rule {NUMBER_RULE}; derivation sha256:{digest} ({how}) recomputes {_fmt(saved.get('recomputed'))}, "
            f"which prints as {number}. Recorded in story/derivations.json#{claim}.")


def recomputation_argv(claim: str, note: str) -> list[str]:
    return ["claim", "verify", claim, "--method", "recomputation", "--against", f"story/derivations.json#{claim}", "--note", note]


def retraction_argv(claim: str, digest: str, by: str) -> list[str]:
    """flip keeps verification records append-only, so a withdrawn derivation's check is answered
    by an ``inconclusive`` test against the same reference, saying it no longer stands."""
    return ["claim", "test", claim, "--probe", "substance",
            "--error", f"the recomputation recorded for {claim} no longer stands: its derivation was withdrawn",
            "--result", "inconclusive", "--against", f"story/derivations.json#{claim}",
            "--note", f"Withdrawn by {by}: derivation sha256:{digest} is no longer recorded, so the recomputation check "
                      f"that ran against it (rule {NUMBER_RULE}) no longer supports this number."]


def _checked(snap: Any, claim: str, digest: str) -> bool:
    c = next((x for x in (snap or {}).get("claims") or [] if x.get("id") == claim), None)
    return any(v.get("method") == "recomputation" and digest in js.to_string(v.get("note") or "") for v in (c or {}).get("verified") or [] if isinstance(v, dict))


# ---- the agent's proposals ------------------------------------------------------------------


def _nullable(t: str) -> dict[str, Any]:
    return {"type": [t, "null"]}


PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "proposals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"claim": {"type": "string"}, "number": {"type": "string"}, "from": {"type": "string"}, "op": {"type": "string", "enum": OPERATIONS},
                               "metric": _nullable("string"), "x": _nullable("string"), "y": _nullable("string"), "control": _nullable("string"),
                               "p": _nullable("number"), "where_field": _nullable("string"), "where_value": _nullable("string"), "why": {"type": "string"}},
                "required": ["claim", "number", "from", "op", "metric", "x", "y", "control", "p", "where_field", "where_value", "why"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["proposals"],
    "additionalProperties": False,
}


def proposal_prompt(pic: dict[str, Any], sources: dict[str, Any]) -> str:
    underived = [c for c in pic["numbers"] if not c["derivations"] and c["numbers"]][:30]

    def sample(rows: list[Any], key: str) -> list[str]:
        seen: dict[str, None] = {}
        for r in rows:
            v = (r.get("fields") or {}).get(key) if isinstance(r, dict) and r.get("fields") is not None else (r.get(key) if isinstance(r, dict) else None)
            if v:
                seen.setdefault(js.to_string(v), None)
        return list(seen)[:12]

    lines = ["Claims whose numbers have no recorded derivation:"]
    for c in underived:
        value = f"value {c['value']}{' ' + js.to_string(c['unit']) if c.get('unit') else ''}; " if c.get("value") else ""
        lines.append(f"  [{c['id']}] {value}numbers {', '.join(n['text'] for n in c['numbers'])}: {c['text']}")
    lines += ["", 'Figures (from "figure:<id>"; rows have id, label, region and these measures):']
    for f in pic["figures"]:
        rows = sources["figure"](f["id"]) or []
        measures = "; ".join(f"{m['id']} ({m['label']}{', ' + js.to_string(m['unit']) if m.get('unit') else ''})" for m in f["metrics"])
        lines.append(f"  figure:{f['id']} \"{f['title']}\", {len(rows)} rows. Measures: {measures}. {f['regionLabel']} values: "
                     f"{', '.join(sample(rows, 'region'))}. Example ids: {', '.join(sample(rows, 'id')[:6])}.")
    lines += ["", 'Pinned datasets (from "dataset:<id>"; suppressed and not-collected cells have no value):']
    for d in pic["datasets"]:
        rows = sources["dataset"](d["id"]) or []
        fields = "; ".join(f"{f['name']} ({f['type']}{', ' + js.to_string(f['unit']) if f.get('unit') else ''})" for f in d["fields"])
        lines.append(f"  dataset:{d['id']} \"{d['title']}\", {len(rows)} rows. Fields: {fields}.")
        for f in [x for x in d["fields"] if x.get("type") == "string"][:4]:
            lines.append(f"    {f['name']} values: {', '.join(sample(rows, f['name']))}")
    if not pic["datasets"]:
        lines.append("  (none)")
    ops = "; ".join(f"{op}({', '.join(OPERATION_ARGS[op])})" for op in OPERATIONS)
    kept = ("Each proposal is run by the workbench; one that reproduces the stated number exactly is kept as yours, and one that "
            "does not is never saved." if AUTO_KEEP_REPRODUCING_DRAFTS else
            "Each proposal is run by the workbench and shown beside the stated number; nothing is saved until the reporter keeps it.")
    return (f"You are helping a reporter make the numbers in their notebook recomputable. For claims below whose numbers could come from the "
            f"figures or datasets listed, propose how each number is computed, so it can be recorded. Propose only what you expect to reproduce "
            f"the stated number exactly at its printed precision; it is fine to propose nothing for a claim. {kept}\n\n"
            f"Operations: {ops}. \"metric\" is the field for one-field operations; x and y (and control for partial) for correlations; p is the "
            f"quantile between 0 and 1. A filter is one field equal to one value (where_field, where_value), for example a region, an id or a "
            f"year; use null when there is none. \"number\" is the claim's number this reproduces, written as the claim writes it. \"why\" says "
            f"in one sentence which rows and operation produce it.\n\n" + "\n".join(lines))


def _proposal_body(p: dict[str, Any]) -> dict[str, Any]:
    body = {k: p.get(k) for k in ("claim", "number", "from", "op", "metric", "x", "y", "control", "p")}
    if p.get("where_field"):
        body["where"] = {p["where_field"]: p.get("where_value") if p.get("where_value") is not None else ""}
    return body


# ---- adopting a dataset ---------------------------------------------------------------------


def resolve_input(root: str, snap: Any, b: dict[str, Any]) -> dict[str, Any]:
    """The bytes to adopt: a URL as given, or a held source's file (or a table inside its zip)."""
    if _clean(b.get("url")):
        url = _clean(b["url"])
        if not re.match(r"https?://", url, re.I):
            raise Refusal("Give an http or https address, or choose a source the notebook holds.")
        return {"arg": url, "editionUrl": url, "held": None, "source": None, "defaultId": id_from(os.path.basename(urlparse(url).path))}
    s = next((x for x in (snap or {}).get("sources") or [] if x.get("id") == b.get("source")), None)
    if not s:
        raise Refusal("Choose a source the notebook holds, or give an address.")
    file = safe_join(root, s["local"]) if s.get("local") else None
    if not file or not os.path.isfile(file):
        raise Refusal(f"{s['id']} has no held copy to bring in.")
    sha = _sha256_file(file)
    if (s.get("custody") or {}).get("sha256") and s["custody"]["sha256"] != sha:
        raise Refusal(f"The held copy of {s['id']} no longer matches the hash recorded when it was captured. It cannot be relied on.", 409)
    rel = lambda p: os.path.relpath(p, specs_dir(root)).replace(os.sep, "/")  # noqa: E731
    if ZIP.search(file):
        with open(file, "rb") as fh:
            entries = [e for e in zip_entries(fh.read()) if TABLE_EXT.search(e.name) and not e.name.startswith("__MACOSX")]
        pick = next((e for e in entries if e.name == _clean(b.get("entry"))), None) if _clean(b.get("entry")) else (entries[0] if len(entries) == 1 else None)
        if not pick:
            return {"choose": [e.name for e in entries]}
        out = os.path.join(held_dir(root), s["id"], os.path.basename(pick.name))
        data = pick.read()
        digest = hashlib.sha256(data).hexdigest()
        if not os.path.exists(out) or _sha256_file(out) != digest:
            _write_atomic(out, data)
        return {"arg": out, "editionUrl": rel(out), "source": s,
                "held": {"source": s["id"], "file": s["local"], "sha256": sha, "entry": pick.name, "entry_sha256": digest},
                "defaultId": id_from(os.path.basename(pick.name))}
    return {"arg": file, "editionUrl": rel(file), "held": {"source": s["id"], "file": s["local"], "sha256": sha}, "source": s,
            "defaultId": id_from(os.path.basename(file))}


def _host(url: Any) -> str:
    try:
        return (urlparse(js.to_string(url)).hostname or "") if url else ""
    except ValueError:
        return ""


def infer_spec(form: dict[str, Any], summary: dict[str, Any], *, source: dict[str, Any] | None, url: str | None,
               title_guessed: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Accept what the tool could infer and fill what the notebook's own record says, never the
    rights. Returns the form, what was inferred (each ``{field, value, by, how}``) and what a person
    must still give. Nothing is made up: what cannot be read from pallet or the record is a need."""
    f = json.loads(json.dumps(form))
    inferred: list[dict[str, Any]] = []

    def took(field: str, value: Any, by: str, how: str) -> None:
        inferred.append({"field": field, "value": value, "by": by, "how": how})

    for fld in f["shape"]["fields"]:
        took(f"shape.fields.{fld['name']}.type", fld.get("type"), "pallet", "inferred from the cells")
        for token, state in (fld.get("tokens") or {}).items():
            took(f"shape.fields.{fld['name']}.tokens.{token}", state, "pallet", "a marker pallet read as a missing-value state")
    for k, v in (f["shape"].get("missing") or {}).items():
        if v:
            took(f"shape.missing.{k}", v, "pallet", "missing-value tokens seen in the table")
    if f["shape"].get("key"):
        took("shape.key", f["shape"]["key"], "pallet", "the first column whose values are unique")
    took("source.format", f["source"].get("format"), "pallet", "read from the file")
    if f["source"].get("delimiter"):
        took("source.delimiter", f["source"]["delimiter"], "pallet", "read from the file")

    s = source or {}
    name = (s.get("title") if s else None) or ""
    entry = (f.get("held") or {}).get("entry")
    where = os.path.basename(entry) if entry else os.path.basename(s["local"]) if s.get("local") else os.path.basename(urlparse(url or "").path) or (url or "")
    if title_guessed and _clean(f.get("title")) and not name:
        took("title", f["title"], "pallet", "the file's name, pallet's guess")
    if not _clean(f.get("title")) or (title_guessed and name):
        if name:
            f["title"] = name
            took("title", name, "stringer", f"the title {s['id']} carries in the notebook")
        elif where:
            f["title"] = where
            took("title", where, "stringer", "the file's name")
    if not _clean(f.get("description")):
        rows = summary.get("rows")
        key = (f["shape"].get("key") or [None])[0]
        held = f", as held in the notebook as {s['id']}" if s.get("id") else (f", as fetched from {url}" if url else "")
        f["description"] = (f"The table in {where}{held}" + (f": {rows} rows" if rows is not None else "")
                            + (f", one row per {key}." if key else "."))
        took("description", f["description"], "stringer", "what the file is and its row count, read from the record")
    if not _clean(f.get("publisher")):
        publisher = _clean(s.get("publisher") or s.get("site") or s.get("author") or "")
        how = "the publisher the notebook's record names"
        if not publisher:
            publisher = _host(s.get("url") or url)
            how = "the site it was captured from"
        if publisher:
            f["publisher"] = publisher
            took("publisher", publisher, "stringer", how)
    if not _clean(f.get("cadence")):
        f["cadence"] = "unknown"
        took("cadence", "unknown", "pallet", "pallet's own default: how often it is published is not in the file")
    for e in f["source"]["editions"]:
        if not _clean(e.get("label")):
            when = _clean((s.get("custody") or {}).get("captured_at") or (s.get("custody") or {}).get("retrieved") or s.get("captured") or "")[:10]
            # pallet's edition labels are short tokens: ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$
            e["label"] = f"captured-{when}" if re.fullmatch(r"\d{4}-\d\d-\d\d", when) else ("held" if s else "adopted")
            took("source.editions.label", e["label"], "stringer", "when the notebook captured it" if when else "pallet's default label")
    if not _clean(f["rights"].get("license")):
        f["rights"]["license"] = "unknown"
        took("rights.license", "unknown", "stringer", "no licence is recorded with it; say it if you know it")
    for token in summary.get("review_tokens") or []:
        took("shape.review_tokens", token, "pallet", "pallet could not tell whether this is a value or a missing-value marker; it is kept as a value")
    needs = ["rights.redistribution"]
    if not _clean(f.get("publisher")):
        needs.append("publisher")
    return f, inferred, needs


def apply_choice(form: dict[str, Any], rights: Any, corrections: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A person's rights decision and corrections onto a draft. Returns the form and what they confirmed."""
    f = json.loads(json.dumps(form))
    confirmed: list[dict[str, Any]] = []
    if isinstance(rights, dict):
        for k in ("redistribution", "license", "license_url", "attribution"):
            if k in rights and rights[k] is not None:
                f["rights"][k] = js.to_string(rights[k])
                confirmed.append({"field": f"rights.{k}", "value": f["rights"][k]})
        for k in ("redistribute_to", "allowed_uses", "prohibited_uses"):
            if k in rights and rights[k] is not None:
                v = rights[k] if isinstance(rights[k], list) else js.to_string(rights[k]).split("\n")
                f["rights"][k] = [_clean(x) for x in v if _clean(x)]
                confirmed.append({"field": f"rights.{k}", "value": f["rights"][k]})
    for path, value in (corrections.items() if isinstance(corrections, dict) else []):
        parts = js.to_string(path).split(".")
        target: Any = f
        ok = True
        for i, part in enumerate(parts[:-1]):
            if isinstance(target, dict) and part == "fields" and parts[i - 1:i] == ["shape"]:
                target = target.get("fields")
            elif isinstance(target, list):
                target = next((x for x in target if isinstance(x, dict) and x.get("name") == part), None) if not part.isdigit() else (target[int(part)] if int(part) < len(target) else None)
            elif isinstance(target, dict):
                target = target.get(part)
            else:
                target = None
            if target is None:
                ok = False
                break
        if not ok or not isinstance(target, dict) or parts[-1] in ("id",):
            raise Refusal(f"There is no {js.to_string(path)} to correct in this spec.")
        target[parts[-1]] = value
        confirmed.append({"field": js.to_string(path), "value": value})
    return f, confirmed


STEP_WORDS = {"capture": "Capture", "shape": "Shape", "release": "Release"}


def step_summary(step: str, j: Any) -> Any:
    if not j:
        return None
    if step == "capture":
        return {"results": [{"edition": x.get("edition"), "status": x.get("status"), "sha256": x.get("sha256")} for x in j.get("results") or []]}
    if step == "shape":
        return {"rows": j.get("row_count"), "states": j.get("state_counts"), "parse_failures": len(j.get("parse_failures") or [])}
    return {"release_id": j.get("release_id"), "status": j.get("status"), "rows": j.get("row_count"), "verified": j.get("verified")}


# ---- commands -------------------------------------------------------------------------------


# ---- keeping what reproduces: the agent's drafts and its file-drop ---------------------------


async def record_check(services: Any, hub: Any, claim: str, saved: dict[str, Any], *, actor: str, by_standard: bool) -> dict[str, Any]:
    """The recomputation check on the claim in flip, as ``actor``. Never raises: what flip
    refused is said in the answer, and the derivation stays recorded."""
    if not RECORD_RECOMPUTATION_IN_FLIP:
        return {"recorded": False, "why": "RECORD_RECOMPUTATION_IN_FLIP is off."}
    digest = derivation_digest(saved)
    story = _read_json_quiet(os.path.join(story_dir(hub.root), "commission.json"))
    tag = await asyncio.to_thread(standard_tag, services.settings.desk, story)
    note = recomputation_note(claim, saved, digest, tag, by_standard=by_standard)
    try:
        await services.flip.run(hub.root, recomputation_argv(claim, note), actor=actor)
    except FlipError as error:
        return {"recorded": False, "actor": actor, "why": error.message}
    return {"recorded": True, "actor": actor, "method": "recomputation", "against": f"story/derivations.json#{claim}", "digest": digest, "rule": NUMBER_RULE}


def tried(snap: Any, body: dict[str, Any], sources: Any, why: Any = None) -> dict[str, Any]:
    """One proposed derivation, run: ``try_derivation``'s answer, or a refusal as one."""
    try:
        return {**try_derivation(snap, body, sources), "why": _clean(why), "body": body}
    except Refusal as e:
        return {"claim": body.get("claim"), "ok": False, "reason": e.message, "why": _clean(why), "body": body}


async def keep_tried(services: Any, hub: Any, snap: Any, proposals: list[dict[str, Any]], sources: Any, *, agent: str, via: str,
                     requested_by: str | None = None, lines: list[int | None] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep, as the agent's, each proposal that reproduces its claim's number (under the number
    standard, with the recomputation check in flip); journal each one that does not as
    ``derivation.refused`` with the number stated and the number recomputed. The caller holds the
    notebook's write lock. Returns (kept, exceptions); each proposal is marked ``kept``."""
    kept: list[dict[str, Any]] = []
    exceptions: list[dict[str, Any]] = []
    journal = story_journal(hub.root)
    recorded = read_derivations_raw(hub.root)

    def refuse(x: dict[str, Any], reason: str, at: int | None) -> None:
        body = x.get("body") or {}
        stated = (x.get("stated") or {}).get("text") if x.get("stated") else None
        result = (x.get("result") or {}).get("value") if x.get("result") else None
        row = {"claim": x.get("claim") if isinstance(x.get("claim"), str) else js.to_string(body.get("claim") or ""),
               "number": stated or (_clean(body.get("number")) or None), "stated": stated, "recomputed": result,
               "reason": reason, "spec": x.get("spec") or {k: v for k, v in body.items() if k != "claim"}, "via": via,
               **({"line": at} if at is not None else {}), **({"requested_by": requested_by} if requested_by else {})}
        journal.append(agent, "derivation.refused", row)
        exceptions.append({"claim": row["claim"], "number": row["number"], "reason": reason, "result": result})

    for i, x in enumerate(proposals):
        at = lines[i] if lines is not None else None
        if not x["ok"]:
            x["kept"] = False
            refuse(x, x["reason"], at)
            continue
        stated = x["stated"]
        if any(stated_number(r.get("number")) == stated["value"] or r.get("number") is None for r in recorded.get(x["claim"], [])):
            x["kept"] = False
            x["note"] = f"{x['claim']} already has a recorded derivation of {stated['text']}; it was left as it is."
            continue
        if not AUTO_KEEP_REPRODUCING_DRAFTS:
            x["kept"] = False
            refuse(x, "It reproduces, but the agent's derivations are kept only by a person here "
                      "(AUTO_KEEP_REPRODUCING_DRAFTS is off): record it by hand.", at)
            continue
        try:
            _, saved = record_derivation(hub.root, snap, x["body"], agent, sources)
        except Refusal as e:  # it reproduced a moment ago; anything else is an exception
            x["kept"], x["ok"], x["reason"] = False, False, e.message
            refuse(x, e.message, at)
            continue
        recorded = read_derivations_raw(hub.root)
        journal.append(agent, "derivation.record", {
            "claim": x["claim"], "number": stated["text"], "from": saved["from"], "op": saved["op"], "recomputed": saved["recomputed"],
            "kept_by": "standard", "rule": NUMBER_RULE, "via": via, **({"requested_by": requested_by} if requested_by else {})})
        x["kept"] = True
        x["check"] = await record_check(services, hub, x["claim"], saved, actor=STANDARD_ACTOR, by_standard=True)
        kept.append({"claim": x["claim"], "number": stated["text"], "recomputed": saved["recomputed"], "by": agent, "check": x["check"]})
    return kept, exceptions


async def take_drops(services: Any, hub: Any) -> dict[str, int]:
    """Take the new lines of ``story/proposals/derivations.jsonl``: run each, keep those that
    reproduce as the agent's, journal the rest as refused. Called from the standards step after
    each notebook revision, before the standards settle. Writes only when there are lines."""
    from .. import standards_io as io
    from ..flip import snapshot

    state_file = os.path.join(story_dir(hub.root), DROP_STATE)

    def offset() -> int:
        st = _read_json_quiet(state_file, {}) or {}
        return int(((st.get("drop") or {}).get("offset")) or 0) if isinstance(st, dict) else 0

    lines, _ = io.read_lines(hub.root, DROP, offset())
    if not lines:
        return {"recorded": 0, "refused": 0, "already": 0}
    agent = services.settings.environ.get("STRINGER_AGENT_ACTOR", "agent:codex")
    async with hub.lock:
        lines, new_offset = io.read_lines(hub.root, DROP, offset())
        snap = await snapshot(services.flip, hub.root)
        sources = await asyncio.to_thread(derivation_sources, hub.root)
        proposals = [tried(snap, drop_body(p), sources) if isinstance(p, dict) else
                     {"claim": None, "ok": False, "reason": "The line is not a JSON object.", "body": {}} for _, p in lines]
        kept, refused = await keep_tried(services, hub, snap, proposals, sources, agent=agent, via=f"story/{DROP}",
                                         lines=[at for at, _ in lines])
        st = _read_json_quiet(state_file, {}) or {}
        write_json(state_file, {**(st if isinstance(st, dict) else {}), "drop": {"offset": new_offset}})
    hub.poke()
    return {"recorded": len(kept), "refused": len(refused), "already": len(proposals) - len(kept) - len(refused)}


def register(admin: Any, services: Any) -> None:
    _state["services"] = services

    def fail(e: Refusal) -> Exception:
        return admin.AdminError(e.message, e.status)

    async def snap_of(hub: Any) -> Any:
        if hub.snap is None:
            await hub.refresh()
        return hub.snap

    def hub_of(p: dict[str, Any]) -> Any:
        return services.open_hub(admin, p.get("slug"))

    def reporter(ctx: Any) -> None:
        need(services.person(ctx), "reporter")

    def pallet_ready() -> None:
        r = role_state()
        if not r["ready"]:
            raise admin.AdminError(f"Datasets need the pallet CLI, which is not available here ({r['detail']}). To fix: {r['fix']}", 409)

    def agent_actor() -> str:
        return services.settings.environ.get("STRINGER_AGENT_ACTOR", "agent:codex")

    def done(hub: Any, body: dict[str, Any]) -> dict[str, Any]:
        hub.poke()
        return {"ok": True, **body}

    @admin.read("/nb/{slug}/data")
    async def data_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        snap = await snap_of(hub)

        def read() -> dict[str, Any]:
            pic = picture(hub.root, snap)
            forms, inferred = {}, {}
            for id_ in pic["drafts"]:
                d = _read_json_quiet(os.path.join(specs_dir(hub.root), f"{id_}.draft.json"))
                if isinstance(d, dict) and d.get("form"):
                    forms[id_] = d["form"]
                    if d.get("inferred") is not None:
                        inferred[id_] = {"inferred": d["inferred"], "needs": d.get("needs") or []}
            return {**pic, "draftForms": forms, "draftInferred": inferred}

        return await asyncio.to_thread(read)

    # --- recording the check in flip ----------------------------------------------------------

    async def check_in_flip(hub: Any, claim: str, saved: dict[str, Any], *, actor: str, by_standard: bool) -> dict[str, Any]:
        return await record_check(services, hub, claim, saved, actor=actor, by_standard=by_standard)

    async def retract_checks(hub: Any, snap: Any, claim: str, removed: list[dict[str, Any]], by: str) -> list[dict[str, Any]]:
        out = []
        if not RECORD_RECOMPUTATION_IN_FLIP:
            return out
        for saved in removed:
            digest = derivation_digest(saved)
            if not _checked(snap, claim, digest):
                continue
            try:
                await services.flip.run(hub.root, retraction_argv(claim, digest, by), actor=by)
                out.append({"digest": digest, "recorded": True, "how": "an inconclusive test; flip keeps verifications append-only"})
            except FlipError as error:
                out.append({"digest": digest, "recorded": False, "why": error.message})
        return out

    # --- derivations ----------------------------------------------------------------------------

    @admin.command("derivation-try")
    async def derivation_try(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(b)
        snap = await snap_of(hub)
        try:
            return await asyncio.to_thread(lambda: try_derivation(snap, b, derivation_sources(hub.root)))
        except Refusal as e:
            raise fail(e) from None

    @admin.command("derivation-record")
    async def derivation_record(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        reporter(ctx)
        hub = hub_of(b)
        if b.get("withdraw"):
            await hub.refresh()  # the checks flip already holds decide what to retract
        snap = await snap_of(hub)
        async with hub.lock:
            try:
                if b.get("withdraw"):
                    removed = withdraw_derivation(hub.root, snap, b.get("claim"), b.get("number"))
                    n = None if b.get("number") is None or _clean(b.get("number")) == "" else stated_number(b["number"])
                    story_journal(hub.root).append(ctx.actor, "derivation.withdraw", {"claim": b["claim"], "number": n})
                    retracted = await retract_checks(hub, snap, b["claim"], removed, ctx.actor)
                    return done(hub, {"withdrawn": b["claim"], "retracted": retracted})
                sources = await asyncio.to_thread(derivation_sources, hub.root)
                t, saved = record_derivation(hub.root, snap, b, ctx.actor, sources)
            except Refusal as e:
                raise fail(e) from None
            story_journal(hub.root).append(ctx.actor, "derivation.record", {"claim": t["claim"], "number": t["stated"]["text"], "from": saved["from"],
                                                                             "op": saved["op"], "recomputed": saved["recomputed"]})
            check = await check_in_flip(hub, t["claim"], saved, actor=ctx.actor, by_standard=False)
        return done(hub, {"recorded": t, "check": check})

    @admin.command("derivation-draft")
    async def derivation_draft(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        """A job: the agent can take up to ``ASK_TIMEOUT`` seconds. Its result is the old answer
        (``proposals``, ``kept``, ``exceptions``); the exceptions are also journaled, so the
        Datasets screen reads them from the picture after a reload."""
        reporter(ctx)
        hub = hub_of(b)
        by = ctx.actor

        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            progress({"step": "asking"})
            snap = await snap_of(hub)
            pic, sources = await asyncio.to_thread(lambda: (picture(hub.root, snap), derivation_sources(hub.root)))
            try:
                raw = json.loads(await services.ask(proposal_prompt(pic, sources), PROPOSAL_SCHEMA, cwd=hub.root, timeout=ASK_TIMEOUT, workload="dataset_describe"))
            except Exception:  # noqa: BLE001 - nothing is invented in the agent's place
                message = "The stringer could not be reached or gave no usable answer, so there are no proposals. Record derivations yourself; nothing was saved."
                async with hub.lock:
                    story_journal(hub.root).append(by, "derivation.draft", {"proposed": 0, "kept": 0, "refused": 0, "message": message})
                hub.poke()
                return {"by": "none", "proposals": [], "kept": [], "exceptions": [], "message": message}
            progress({"step": "running"})
            proposals = [tried(snap, _proposal_body(p if isinstance(p, dict) else {}), sources, (p or {}).get("why") if isinstance(p, dict) else None)
                         for p in (raw.get("proposals") if isinstance(raw, dict) and isinstance(raw.get("proposals"), list) else [])[:12]]
            async with hub.lock:
                kept, exceptions = await keep_tried(services, hub, snap, proposals, sources, agent=agent_actor(), via="derivation-draft",
                                                    requested_by=by)
                story_journal(hub.root).append(by, "derivation.draft", {"proposed": len(proposals), "kept": len(kept), "refused": len(exceptions)})
            hub.poke()
            return {"by": "agent", "proposals": proposals, "kept": kept, "exceptions": exceptions, "auto_keep": AUTO_KEEP_REPRODUCING_DRAFTS}

        return services.jobs.start("derivation-draft", work, slug=hub.slug, by=by)

    @admin.command("derivation-dismiss")
    async def derivation_dismiss(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        """{claim, number?}: a person sets aside the exceptions for a claim (or one of its
        numbers). Journaled; the derivations tried stay in the journal."""
        reporter(ctx)
        hub = hub_of(b)
        snap = await snap_of(hub)
        if not any(c.get("id") == b.get("claim") for c in (snap or {}).get("claims") or []):
            raise admin.Invalid("Name a claim the notebook has.")
        number = _clean(b.get("number")) or None
        async with hub.lock:
            story_journal(hub.root).append(ctx.actor, "derivation.dismiss", {"claim": b["claim"], **({"number": number} if number else {})})
        return done(hub, {"dismissed": b["claim"], "number": number})

    # --- bringing a dataset in --------------------------------------------------------------------

    async def describe_form(ctx: Any, hub: Any, form: dict[str, Any]) -> dict[str, Any]:
        root = hub.root
        problems = spec_problems(form)
        if problems:
            raise admin.AdminError(f"The spec is not ready: {' '.join(problems)}", 422)
        for e in form["source"]["editions"]:
            u = _clean(e.get("url"))
            if re.match(r"https?://", u, re.I) or not u:
                continue
            p = os.path.abspath(os.path.join(specs_dir(root), u))
            if os.path.isabs(u) or re.match(r"[a-z]+:", u, re.I) or not p.startswith(os.path.abspath(root) + os.sep):
                raise admin.AdminError("An edition is an http or https address or a file this notebook holds.", 400)
        toml = spec_toml(form)
        file = os.path.join(specs_dir(root), f"{form['id']}.toml")
        async with _pallet_lock(root):
            _write_atomic(file, toml)
            _, bad = await pal(root, ["describe", file], "Registering the spec")
        if bad:
            raise fail(bad)
        async with hub.lock:
            write_json(os.path.join(specs_dir(root), f"{form['id']}.json"), {"spec": form, "by": ctx.actor, "at": now_iso()})
            for n in (f"{form['id']}.draft.json", f"{form['id']}.draft.toml"):
                try:
                    os.remove(os.path.join(specs_dir(root), n))
                except FileNotFoundError:
                    pass
            story_journal(root).append(ctx.actor, "data.describe", {"dataset": form["id"], "redistribution": form["rights"]["redistribution"]})
        return {"id": form["id"], "toml": toml}

    async def acquire(root: str, hub: Any, id_: str, actor: str, progress: Callable[[Any], None] | None = None) -> dict[str, Any]:
        steps: list[dict[str, Any]] = []
        for step in ("capture", "shape", "release"):
            if progress:
                progress({"step": step})
            argv = ["release", id_, "--note", f"acquired in stringer by {actor}"] if step == "release" else [step, id_]
            async with _pallet_lock(root):
                r, bad = await pal(root, argv, STEP_WORDS[step])
            if bad:
                steps.append({"step": step, "ok": False, "message": bad.message, "code": r.get("code")})
                async with hub.lock:
                    story_journal(root).append(actor, "data.acquire", {"dataset": id_, "ok": False, "failed": step})
                return {"ok": False, "steps": steps}
            steps.append({"step": step, "ok": True, "summary": step_summary(step, r.get("json"))})
        async with hub.lock:
            story_journal(root).append(actor, "data.acquire", {"dataset": id_, "ok": True, "release": (steps[-1].get("summary") or {}).get("release_id")})
        return {"ok": True, "steps": steps}

    async def refresh_show(root: str, id_: str) -> Any:
        p = next((x for x in read_pins(root) if x["id"] == id_), None)
        if not p:
            return None
        async with _pallet_lock(root):
            r, bad = await pal(root, ["show", id_], "Reading the dataset")
        if bad:
            raise bad
        write_json(show_cache_file(root, p["sha"]), r.get("json"))
        return r.get("json")

    async def pin(root: str, hub: Any, id_: str, actor: str) -> dict[str, Any]:
        async with _pallet_lock(root):
            r, bad = await pal(root, ["pin", id_], "Pinning the release")
        if bad:
            raise bad
        doc = r.get("json")
        if not valid_pin(doc) or doc.get("dataset_id") != id_:
            raise Refusal("Pinning the release: pallet did not return a pin.", 500)
        stdout = r.get("stdout") or ""
        async with hub.lock:
            _write_atomic(pin_file(root, id_), stdout if stdout.endswith("\n") else stdout + "\n")
            story_journal(root).append(actor, "data.pin", {"dataset": id_, "release": doc.get("release_id"), "manifest_sha256": doc.get("manifest_sha256")})
        await refresh_show(root, id_)
        return {"pin": doc}

    def acquire_job(hub: Any, id_: str, actor: str, then_pin: bool) -> dict[str, Any]:
        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            out = await acquire(hub.root, hub, id_, actor, progress)
            if out["ok"] and then_pin:
                progress({"step": "pin"})
                try:
                    out["pin"] = (await pin(hub.root, hub, id_, actor))["pin"]
                except Refusal as e:
                    out["ok"] = False
                    out["steps"].append({"step": "pin", "ok": False, "message": e.message})
            hub.poke()
            return out
        return services.jobs.start("data-acquire", work, slug=hub.slug, by=actor)

    def dataset_id(b: dict[str, Any]) -> str:
        id_ = _clean(b.get("id"))
        if not DATASET_ID.match(id_):
            raise admin.AdminError("Name a dataset.", 400)
        return id_

    def gate() -> None:
        pallet_ready()

    @admin.command("data-adopt")
    async def data_adopt(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        root = hub.root
        snap = await snap_of(hub)
        try:
            inp = await asyncio.to_thread(resolve_input, root, snap, b)
        except Refusal as e:
            raise fail(e) from None
        if inp.get("choose") is not None:
            return done(hub, {"choose": inp["choose"], "message": "This archive holds several tables. Choose one." if inp["choose"]
                              else "This archive holds no CSV, TSV or text table pallet can read."})
        id_ = _clean(b.get("id")) or inp["defaultId"]
        if not DATASET_ID.match(id_):
            raise admin.AdminError("A dataset id is lowercase letters, digits, dots, dashes or underscores.", 400)
        if any(p["id"] == id_ for p in read_pins(root)) or os.path.exists(os.path.join(specs_dir(root), f"{id_}.json")):
            raise admin.AdminError(f"{id_} is already in this notebook. Choose another id.", 409)
        draft_toml = os.path.join(specs_dir(root), f"{id_}.draft.toml")
        os.makedirs(specs_dir(root), exist_ok=True)
        async with _pallet_lock(root):
            r, bad = await pal(root, ["adopt", inp["arg"], "--id", id_, "--out", draft_toml, "--force"], "Reading it for a draft spec")
        if bad:
            raise fail(bad)
        try:
            with open(draft_toml, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            text = ""
        m = re.search(r'^title = "((?:[^"\\]|\\.)*)"', text, re.M)
        title = m.group(1) if m else ""
        m = re.search(r'^delimiter = "((?:[^"\\]|\\.)*)"', text, re.M)
        delimiter = m.group(1) if m else None

        def unquote(v: str) -> str:
            try:
                return json.loads(f'"{v}"')
            except ValueError:
                return v

        summary = {k: v for k, v in (r.get("json") or {}).items() if k not in ("url", "draft")}
        form = draft_form(summary, {"id": id_, "url": inp["editionUrl"], "title": unquote(title), "delimiter": unquote(delimiter) if delimiter else None, "held": inp["held"]})
        inferred: list[dict[str, Any]] | None = None
        needs: list[str] | None = None
        if ACCEPT_INFERRED_SPEC:
            guessed = bool(re.search(r'^title = "(?:[^"\\]|\\.)*"\s*#\s*REVIEW', text, re.M))
            form, inferred, needs = infer_spec(form, summary, source=inp.get("source"), url=_clean(b.get("url")) or None, title_guessed=guessed)
        async with hub.lock:
            write_json(os.path.join(specs_dir(root), f"{id_}.draft.json"),
                       {"form": form, "by": ctx.actor, "at": now_iso(), **({"inferred": inferred, "needs": needs} if inferred is not None else {})})
            story_journal(root).append(ctx.actor, "data.adopt", {"dataset": id_, "from": {"source": inp["held"]["source"], "entry": inp["held"].get("entry")}
                                                                 if inp["held"] else {"url": inp["editionUrl"]}})
        out: dict[str, Any] = {"form": form, "summary": {"rows": summary.get("rows"), "review_tokens": summary.get("review_tokens") or [], "key": summary.get("key"),
                                                         "sha256": summary.get("sha256")}}
        if inferred is not None:
            out.update(inferred=inferred, needs=needs, confirmed=[])
        if b.get("rights") is not None and ACCEPT_INFERRED_SPEC:
            return {**out, **(await finish_describe(ctx, hub, id_, form, inferred or [], b))}
        return done(hub, out)

    async def finish_describe(ctx: Any, hub: Any, id_: str, draft: dict[str, Any], inferred: list[dict[str, Any]], b: dict[str, Any]) -> dict[str, Any]:
        rights = b.get("rights")
        if not isinstance(rights, dict) or rights.get("redistribution") in (None, ""):
            raise admin.AdminError("Choose whether it may be redistributed: allowed, restricted, prohibited or unknown. Nothing is assumed.", 400)
        try:
            form, confirmed = apply_choice(draft, rights, b.get("set"))
        except Refusal as e:
            raise fail(e) from None
        corrected = {c["field"] for c in confirmed}
        still_inferred = [x for x in inferred if x["field"] not in corrected]
        described = await describe_form(ctx, hub, form)
        out = {"ok": True, "described": described, "form": form, "inferred": still_inferred, "confirmed": confirmed, "needs": []}
        if b.get("acquire"):
            out["job"] = acquire_job(hub, id_, ctx.actor, then_pin=b.get("pin") is not False)
        hub.poke()
        return out

    @admin.command("data-describe")
    async def data_describe(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        if isinstance(b.get("spec"), dict):
            return done(hub, await describe_form(ctx, hub, b["spec"]))
        id_ = dataset_id(b)
        d = _read_json_quiet(os.path.join(specs_dir(hub.root), f"{id_}.draft.json"))
        if not isinstance(d, dict) or not isinstance(d.get("form"), dict):
            raise admin.AdminError(f"There is no draft spec for {id_}. Bring it in first, or send the whole reviewed spec.", 404)
        return await finish_describe(ctx, hub, id_, d["form"], d.get("inferred") or [], b)

    @admin.command("data-acquire")
    async def data_acquire(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        return acquire_job(hub, dataset_id(b), ctx.actor, then_pin=b.get("pin") is True)

    @admin.command("data-pin")
    async def data_pin(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        try:
            return done(hub, await pin(hub.root, hub, dataset_id(b), ctx.actor))
        except Refusal as e:
            raise fail(e) from None

    @admin.command("data-verify")
    async def data_verify(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        out = []
        for p in read_pins(hub.root):
            async with _pallet_lock(hub.root):
                r, bad = await pal(hub.root, ["verify", "--pin", p["file"]], f"Verifying {p['id']}")
            j = r.get("json") if isinstance(r.get("json"), dict) else {}
            out.append({"id": p["id"], "release_id": p["pin"].get("release_id"), "ok": not bad, "checked": j.get("checked"),
                        "message": bad.message if bad else f"{j.get('checked') if j.get('checked') is not None else 'All'} files match the pin.",
                        "problems": j.get("problems") or []})
        async with hub.lock:
            story_journal(hub.root).append(ctx.actor, "data.verify", {"results": [{"dataset": x["id"], "ok": x["ok"]} for x in out]})
        return done(hub, {"results": out})

    @admin.command("data-issue")
    async def data_issue(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        id_ = _clean(b.get("id"))
        if not DATASET_ID.match(id_):
            raise admin.AdminError("Name a dataset.", 400)
        if not _clean(b.get("title")) or not _clean(b.get("effect")):
            raise admin.AdminError("An issue needs a title and what it does to the numbers.", 400)
        argv = ["issue", "add", id_, "--title", _clean(b["title"]), "--effect", _clean(b["effect"])]
        if _clean(b.get("misuse")):
            argv += ["--misuse", _clean(b["misuse"])]
        if _clean(b.get("instead")):
            argv += ["--instead", _clean(b["instead"])]
        fields = b["fields"] if isinstance(b.get("fields"), list) else ([b["field"]] if _clean(b.get("field")) else [])
        for f in [_clean(x) for x in fields]:
            if f:
                argv += ["--field", f]
        if b.get("severity") in SEVERITY:
            argv += ["--severity", b["severity"]]
        async with _pallet_lock(hub.root):
            r, bad = await pal(hub.root, argv, "Recording the issue")
        if bad:
            raise fail(bad)
        issue = (r.get("json") or {}).get("issue") if isinstance(r.get("json"), dict) else None
        async with hub.lock:
            story_journal(hub.root).append(ctx.actor, "data.issue", {"dataset": id_, "issue": (issue or {}).get("id"), "title": _clean(b["title"])})
        try:
            await refresh_show(hub.root, id_)
        except Refusal:
            pass
        return done(hub, {"issue": issue})

    @admin.command("data-refresh")
    async def data_refresh(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        gate()
        reporter(ctx)
        hub = hub_of(b)
        try:
            return done(hub, {"show": await refresh_show(hub.root, dataset_id(b))})
        except Refusal as e:
            raise fail(e) from None
