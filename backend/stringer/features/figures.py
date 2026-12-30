"""figures: how to show a table.

For any table the notebook holds (an explorer figure's rows, a tabular held source, a pinned
dataset release), the configured chart tool ranks the ways to show it, best first, draws them from
the real rows, and says what each shows, hides and invites a reader to misread. Exploring comes
first (``figures-explore``); a person keeps one option as a figure of the story.

Reads
  GET /api/nb/{slug}/figures/tables               what can be shown, what was skipped and why, the role
  GET /api/nb/{slug}/figures/render/{key}/{file}  a file a run produced, read-only (a ``Response``)
  GET /api/nb/{slug}/figures/kept/{id}            a kept chart, checked (with its dataset caveats)
  GET /api/nb/{slug}/figures/kept/{id}/{file}     one of its files (``CHART_FILES`` only)
  GET /api/nb/{slug}/figures/explorations         the exploration log and its counts

Commands (POST /api/commands/<name>; ``slug`` names the notebook)
  figures-explore      {table, focus?, by?, where?, x?, y?, series?, view?, maxViews?}  JOB: the
                       exploration (``vizier explore``, or the reduced look from ``show``)
  figures-log          {key, view?, act}  a view opened large or acted on
  figures-note         {key, view?, question, text}  "note what I see": a note on a flip question,
                       citing the view and how it was found; never a claim
  figures-question     {key, view?, text}  "make this a question": a new flip question
  figures-suggest      {table, for?, x?, y?, series?, top?}  JOB: ranked options from ``show``
  figures-keep         {key, rank, claims, title?, serves?}  keep one (reporter). With a title of
                       the person's own and a tool that takes ``--title``, the chart is drawn again
                       with it, so the SVG says what the figure is called; otherwise the answer's
                       ``title_in_chart`` says the drawing keeps the tool's title, and why
  figures-datawrapper  {…as suggest, confirm}  build it on Datawrapper (reporter); a dry run
                       without ``DATAWRAPPER_API_TOKEN``

Design changes. A note or question made from a view records how it was found: the comparisons
examined in that exploration and, for a view with a statistic, its n and what dropping its most
extreme rows does to it (``how_found``), so a claim later built on it carries that. A kept chart
also carries the dataset caveats in force (the pin's known issues and prohibited uses, through
``logic.data.caveats_for``) as ``dataset_caveats`` in ``chart.json``.

The chart tool is ``STRINGER_VIZIER`` (a command line, default ``vizier``), always run as an
argument list with a timeout through one runner, never through a shell. Runs are cached under the
config directory, keyed by the table's bytes and the arguments. A kept chart is written beside the
explorer figures in ``analysis/figures/``, so the map, the outline and the package find it.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import re
import secrets
import shutil
import time
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar

from starlette.responses import Response

from ..actions import ActionError, act
from ..authz import need, need_act
from ..flip import FlipError
from ..logic import js_compat as js
from ..logic.data import caveats_for
from ..logic.figures import (
    CHART_FILES,
    CHART_FORMAT,
    CLAIM_ID,
    FIGURE_ID,
    RUN_FILE,
    RUN_KEY,
    VIEW_ID,
    caveats_from,
    chart_id,
    check_chart,
    explore_from_show,
    figure_as_table,
    normalize_explore,
    normalize_spec,
    run_files,
    show_args,
    view_reference,
    vizier_command,
    where_args,
)
from ..logic.package import parse_delimited, to_csv
from ..logic.roles import role_by_id
from ..package.tables import tables_in
from ..store import dumps_js, journal, loads_js, now_iso, read_json, story_dir, write_json
from ..story import story_journal

name = "figures"

#: Held files larger than this are not opened as tables.
MAX_TABLE_BYTES = 25 * 1024 * 1024
TABULAR = {".csv", ".tsv", ".tab", ".psv", ".txt", ".json", ".jsonl", ".ndjson", ".zip"}
KEEP_RUNS = 24
PROBE_TIMEOUT = 30.0
TYPES = {".svg": "image/svg+xml", ".csv": "text/csv; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".json": "application/json"}
PIN_DATASET = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
PIN_RELEASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
ACTS = ["opened", "asked", "noted", "question", "show"]
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"

Run = Callable[..., Awaitable[dict[str, Any]]]


class Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def first_line(s: Any) -> str:
    return js.trim(js.to_string("" if s is None else s)).split("\n")[0][:300]


def tail(s: Any) -> str:
    """The last few lines of what the tool said on failure: where a CLI puts its reason."""
    lines = [x for x in js.trim(js.to_string("" if s is None else s)).split("\n") if x]
    return "\n".join(lines[-4:])[:1200]


# ---- the runner -----------------------------------------------------------------------------


def vizier_runner(env: dict[str, str] | None = None) -> Run:
    """``run(args, *, timeout, cwd, env)`` -> {code, stdout, stderr, missing, timedOut}; never raises.
    ``args`` follow the configured command."""
    base = dict(os.environ if env is None else env)

    async def run(args: list[str], *, timeout: float | None = None, cwd: str | None = None, env: dict[str, str] | None = None) -> dict[str, Any]:
        bin_, *pre = vizier_command(base)
        environ = {**(base if env is None else env), "NO_COLOR": "1"}
        try:
            proc = await asyncio.create_subprocess_exec(bin_, *pre, *args, env=environ, cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError as error:
            return {"code": None, "stdout": "", "stderr": str(error), "missing": True, "timedOut": False}
        except OSError as error:
            return {"code": None, "stdout": "", "stderr": str(error), "missing": False, "timedOut": False}
        try:
            out, err = await asyncio.wait_for(proc.communicate(), 120.0 if timeout is None else timeout)
        except TimeoutError:
            proc.kill()
            out, err = await proc.communicate()
            return {"code": None, "stdout": out.decode(errors="replace"), "stderr": err.decode(errors="replace"), "missing": False, "timedOut": True}
        code = proc.returncode if proc.returncode is not None and proc.returncode >= 0 else None
        return {"code": code, "stdout": out.decode(errors="replace"), "stderr": err.decode(errors="replace"), "missing": False, "timedOut": False}

    return run


class _Settings:
    env: ClassVar[dict[str, str]] = {}
    run: Run | None = None
    timeout: float | None = None
    configured_env: bool = False


settings = _Settings()
_probe: dict[str, Any] = {"show": None, "explore": None}
_inflight: dict[str, asyncio.Future] = {}
_parse_cache: dict[str, Any] = {}


def configure(*, run: Run | None = None, env: dict[str, str] | None = None, timeout: float | None = None) -> None:
    """Replace the runner or the environment (tests). Clears the readiness cache."""
    if env is not None:
        settings.env = dict(env)
        settings.configured_env = True
    settings.run = run
    settings.timeout = timeout
    _probe["show"] = None
    _probe["explore"] = None


def runner() -> Run:
    return settings.run or vizier_runner(settings.env)


def show_timeout() -> float:
    if settings.timeout is not None:
        return settings.timeout
    ms = js.to_number(settings.env.get("STRINGER_VIZIER_TIMEOUT"))
    return (ms if ms == ms and ms else 120_000) / 1000  # noqa: PLR0124 - ms == ms is false for NaN, as in the JavaScript


def without_token(env: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in env.items() if k != "DATAWRAPPER_API_TOKEN"}


async def readiness() -> dict[str, Any]:
    """Is the figures role filled: does the configured command have ``show``? Cached; a miss is re-probed after 30 s."""
    now = time.monotonic()
    p = _probe["show"]
    if p is not None:
        if p.get("value") is None:
            return await asyncio.shield(p["pending"])
        if now - p["at"] < (600 if p["value"]["ready"] else 30):
            return p["value"]
    role = role_by_id("figures") or {}
    cmd = " ".join(vizier_command(settings.env))

    async def probe() -> dict[str, Any]:
        r = await runner()(["show", "--help"], timeout=PROBE_TIMEOUT, env=without_token(settings.env))
        fix = f"{role.get('fix')}, or set STRINGER_VIZIER to a command that has it"
        if r.get("code") == 0:
            value = {"ready": True, "detail": f"{cmd} show is available.", "fix": "", "accepts_title": "--title" in (r.get("stdout") or "")}
        elif r.get("missing"):
            value = {"ready": False, "detail": f"{vizier_command(settings.env)[0]} is not installed or not on PATH.", "fix": fix}
        elif r.get("timedOut"):
            value = {"ready": False, "detail": f"{cmd} show --help did not answer within {int(PROBE_TIMEOUT)} s.", "fix": fix}
        else:
            said = first_line(r.get("stderr") or r.get("stdout"))
            value = {"ready": False, "detail": f"{cmd} has no working show command{f': {said}' if said else ''}.", "fix": fix}
        value = {**value, "title": role.get("title"), "without": role.get("without"), "command": cmd}
        _probe["show"] = {"at": time.monotonic(), "value": value}
        return value

    task = asyncio.ensure_future(probe())
    _probe["show"] = {"at": now, "value": None, "pending": task}
    return await asyncio.shield(task)


async def explore_ready() -> bool:
    """Does the configured tool have ``explore``? Probed once, re-probed after a minute when it does not."""
    now = time.monotonic()
    p = _probe["explore"]
    if p is not None:
        if p.get("value") is None:
            return await asyncio.shield(p["pending"])
        if now - p["at"] < (600 if p["value"] else 60):
            return p["value"]

    async def probe() -> bool:
        r = await runner()(["explore", "--help"], timeout=PROBE_TIMEOUT, env=without_token(settings.env))
        _probe["explore"] = {"at": time.monotonic(), "value": r.get("code") == 0}
        return _probe["explore"]["value"]

    task = asyncio.ensure_future(probe())
    _probe["explore"] = {"at": now, "value": None, "pending": task}
    return await asyncio.shield(task)


# ---- what can be shown ----------------------------------------------------------------------


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def held_tables(path: str) -> list[dict[str, Any]]:
    """Tables in a held file, parsed once per (path, size, mtime)."""
    st = os.stat(path)
    k = f"{path}:{st.st_size}:{st.st_mtime_ns}"
    if k in _parse_cache:
        return _parse_cache[k]
    ext = _ext(path)
    if ext in (".jsonl", ".ndjson"):
        with open(path, encoding="utf-8", errors="replace") as fh:
            tables = json_lines(os.path.basename(path)[: -len(ext)], fh.read())
    else:
        tables = [{**t, "header": [js.to_string(h) for h in t["header"]]} for t in tables_in(path)]
    if len(_parse_cache) > 64:
        _parse_cache.clear()
    _parse_cache[k] = tables
    return tables


def json_lines(name_: str, text: str) -> list[dict[str, Any]]:
    recs = []
    for line in text.split("\n"):
        if not js.trim(line):
            continue
        try:
            r = loads_js(line)
        except ValueError:
            return []
        if isinstance(r, dict):
            recs.append(r)
        else:
            return []
    if not recs:
        return []
    header = list(dict.fromkeys(k for r in recs for k in r))

    def cell(v: Any) -> str:
        return "" if v is None else dumps_js(v) if isinstance(v, (dict, list)) else js.to_string(v)

    return [{"name": name_, "header": header, "rows": [[cell(r.get(k)) for k in header] for r in recs]}]


def safe_join(root: str, rel: Any) -> str | None:
    p = os.path.abspath(os.path.join(root, js.to_string(rel)))
    return p if p == root or p.startswith(root + os.sep) else None


def figure_index(root: str) -> dict[str, Any]:
    """analysis/figures/index.json entries, or [] (a missing index is not an error; an unreadable one is said)."""
    file = os.path.join(root, "analysis", "figures", "index.json")
    if not os.path.exists(file):
        return {"items": [], "error": None}
    try:
        with open(file, encoding="utf-8") as fh:
            index = loads_js(fh.read())
    except (OSError, ValueError) as error:
        return {"items": [], "error": f"The figure index could not be read: {error}"}
    if not isinstance(index, dict) or index.get("version") != 1 or not isinstance(index.get("figures"), list):
        return {"items": [], "error": "The figure index is not version 1 with a figures list."}
    return {"items": [f for f in index["figures"] if isinstance(f, dict) and isinstance(f.get("id"), str) and FIGURE_ID.match(f["id"])], "error": None}


def explorer_figure(root: str, id_: str) -> dict[str, Any]:
    d = os.path.join(root, "analysis", "figures", id_)
    with open(os.path.join(d, "figure.json"), encoding="utf-8") as fh:
        f = loads_js(fh.read())
    parts = f.get("parts") if isinstance(f, dict) else None
    if not isinstance(parts, list) or not all(isinstance(p, str) and re.fullmatch(r"[\w-]+\.json", p) for p in parts) \
            or not isinstance(f.get("metrics"), list) or not f["metrics"]:
        raise ValueError("its figure.json has no parts or measures")
    rows: list[Any] = []
    for p in parts:
        with open(os.path.join(d, p), encoding="utf-8") as fh:
            got = loads_js(fh.read())
        rows.extend(got if isinstance(got, list) else [got])
    if not rows:
        raise ValueError("it has no rows")
    return {**f, "id": id_, "rows": rows}


def read_pins_loosely(root: str) -> dict[str, list[dict[str, Any]]]:
    """Pins the data feature wrote, read without trusting them: [{id, pin, release, data}] and what was skipped."""
    d = os.path.join(root, "story", "pins")
    pins: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    try:
        names = sorted(n for n in os.listdir(d) if n.endswith(".json"))
    except OSError:
        return {"pins": pins, "skipped": skipped}
    for n in names:
        id_ = f"pin:{n[:-5]}"
        try:
            try:
                with open(os.path.join(d, n), encoding="utf-8") as fh:
                    pin = loads_js(fh.read())
            except ValueError:
                raise ValueError("the pin is not readable JSON") from None
            if not isinstance(pin, dict):
                raise ValueError("it is not a pin document")
            if not isinstance(pin.get("dataset_id"), str) or not PIN_DATASET.match(pin["dataset_id"]):
                raise ValueError("it names no usable dataset id")
            if not isinstance(pin.get("release_id"), str) or not PIN_RELEASE.match(pin["release_id"]):
                raise ValueError("it names no usable release id")
            if not isinstance(pin.get("artifacts"), list):
                raise ValueError("it lists no artifacts")
            arts = [a for a in pin["artifacts"] if isinstance(a, dict)]
            art = next((a for a in arts if a.get("path") == "data.csv"), None) or \
                next((a for a in arts if isinstance(a.get("path"), str) and re.fullmatch(r"[\w.-]+\.csv", a["path"])), None)
            if not art:
                raise ValueError("it pins no CSV")
            release = os.path.join(root, "data", "store", "datasets", pin["dataset_id"], "releases", pin["release_id"])
            data = os.path.join(release, art["path"])
            if not os.path.exists(data):
                raise ValueError(f"release {pin['release_id']} is not in this notebook's store")
            if os.path.getsize(data) > MAX_TABLE_BYTES:
                raise ValueError(f"its data is larger than {MAX_TABLE_BYTES // 1024 // 1024} MB")
            if isinstance(art.get("sha256"), str):
                with open(data, "rb") as fh:
                    if sha(fh.read()) != art["sha256"]:
                        raise ValueError(f"the store's {art['path']} no longer matches its pin")
            pins.append({"id": f"pin:{pin['dataset_id']}", "pin": pin, "release": release, "data": data})
        except (OSError, ValueError) as error:
            skipped.append({"id": id_, "what": f"pinned dataset {n}", "why": f"Not shown: {error}."})
    return {"pins": pins, "skipped": skipped}


def _describe(header: list[str]) -> list[dict[str, Any]]:
    return [{"name": h} for h in header]


def caveats_of_pin(p: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for file in ("issues.json", "datapackage.json"):
        try:
            with open(os.path.join(p["release"], file), encoding="utf-8") as fh:
                doc = loads_js(fh.read())
            out += caveats_from(doc if file == "issues.json" else (doc.get("issues") if doc.get("issues") is not None else (doc.get("known_issues") or [])))
        except (OSError, ValueError, AttributeError):
            pass
    out += caveats_from(p["pin"].get("issues") or [])
    seen: set[str] = set()
    kept = []
    for c in out:
        if c["effect"] not in seen:
            seen.add(c["effect"])
            kept.append(c)
    return kept


def _sources_of(x: Any) -> list[str]:
    return [s for s in x if isinstance(s, str)] if isinstance(x, list) else []


def list_tables(root: str, snap: Any) -> dict[str, list[dict[str, Any]]]:
    """Everything the notebook holds that can be shown as a table, and what was skipped."""
    tables: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    titles = {s.get("id"): s.get("title") for s in (snap or {}).get("sources") or []}

    # 1. explorer figures: their rows, flattened
    index = figure_index(root)
    if index["error"]:
        skipped.append({"id": "figures", "what": "analysis/figures/index.json", "why": index["error"]})
    for item in index["items"]:
        if item.get("kind") == "chart":
            continue
        try:
            f = explorer_figure(root, item["id"])
            t = figure_as_table(f, f["rows"])
            units = {m.get("id"): m.get("unit") for m in f.get("metrics") or [] if isinstance(m, dict)}
            shown = [js.to_string(u) for u in units.values() if u]
            tables.append({"id": f"figure:{item['id']}", "kind": "figure", "title": js.to_string(item.get("title") if item.get("title") is not None else f.get("title") if f.get("title") is not None else item["id"]),
                           "rows": len(t["rows"]), "columns": [{"name": c.get("name"), "title": c.get("title"), "unit": c.get("unit")} for c in t["datapackage"]["resources"][0]["schema"]["fields"]],
                           "sources": _sources_of(f.get("sources")), "note": f"{len(f['metrics'])} measures" + (f" ({', '.join(shown)})" if shown else "")})
        except ValueError as error:
            why = "a file of it is not readable JSON" if isinstance(error, json.JSONDecodeError) else str(error)
            skipped.append({"id": f"figure:{item['id']}", "what": f"figure {item['id']}", "why": f"Not shown: {why}."})
        except OSError as error:
            skipped.append({"id": f"figure:{item['id']}", "what": f"figure {item['id']}", "why": f"Not shown: {error.strerror or error}."})

    # 2. held sources that are tables
    held = [{"id": s.get("id"), "path": safe_join(root, s["local"]), "title": s.get("title")} for s in (snap or {}).get("sources") or [] if s.get("local")]
    if not snap:
        raw = os.path.join(root, "sources", "raw")
        try:
            for n in sorted(os.listdir(raw)):
                p = os.path.join(raw, n)
                files = [os.path.join(p, f) for f in sorted(os.listdir(p)) if f != "flip.json"] if os.path.isdir(p) else [p]
                for f in files:
                    held.append({"id": re.sub(r"\.[^.]+\Z", "", n), "path": f, "title": os.path.basename(f)})
        except OSError:
            pass
    for s in held:
        if not s["path"] or not os.path.exists(s["path"]):
            continue
        ext = _ext(s["path"])
        if ext not in TABULAR:
            continue  # a page, a PDF, a script: not a table, and not worth listing as skipped
        size = os.path.getsize(s["path"])
        base = os.path.basename(s["path"])
        if size > MAX_TABLE_BYTES:
            skipped.append({"id": f"source:{s['id']}", "what": f"{s['id']} ({base})",
                            "why": f"Not opened: {js.to_fixed(size / 1024 / 1024, 0)} MB is over the {MAX_TABLE_BYTES // 1024 // 1024} MB limit for showing a table here."})
            continue
        try:
            found = held_tables(s["path"])
        except (OSError, ValueError):
            found = []
        if not found:
            why = ("Not a table: the JSON is not a list of records or of rows under a header." if ext == ".json" else
                   "The archive holds no table it could read." if ext == ".zip" else "Not a table: no consistent header and columns.")
            skipped.append({"id": f"source:{s['id']}", "what": f"{s['id']} ({base})", "why": why})
            continue
        for k, t in enumerate(found):
            if not t["rows"]:
                skipped.append({"id": f"source:{s['id']}", "what": f"{s['id']} {t['name']}", "why": "The table has a header and no rows."})
                continue
            title = titles.get(s["id"]) if titles.get(s["id"]) is not None else (s["title"] if s["title"] is not None else base)
            suffix = f" · {t.get('entry') if t.get('entry') is not None else t['name']}" if len(found) > 1 or t.get("entry") else ""
            tables.append({"id": f"source:{s['id']}:{k}" if len(found) > 1 else f"source:{s['id']}", "kind": "source", "title": f"{s['id']}: {title}{suffix}",
                           "rows": len(t["rows"]), "columns": _describe(t["header"]), "sources": [s["id"]], "note": base})

    # 3. pinned dataset releases
    loose = read_pins_loosely(root)
    skipped += loose["skipped"]
    for p in loose["pins"]:
        try:
            got = tables_in(p["data"])
            t = got[0] if got else None
            if not t or not t["rows"]:
                raise ValueError("its data has no rows")
            tables.append({"id": p["id"], "kind": "pin", "title": f"{p['pin'].get('title') or p['pin']['dataset_id']} · release {p['pin']['release_id']}",
                           "rows": len(t["rows"]), "columns": _describe([js.to_string(h) for h in t["header"]]), "sources": _sources_of(p["pin"].get("sources")),
                           "note": f"pinned dataset {p['pin']['dataset_id']}", "caveats": len(caveats_of_pin(p))})
        except ValueError as error:
            skipped.append({"id": p["id"], "what": f"pinned dataset {p['pin']['dataset_id']}", "why": f"Not shown: {error}."})
    return {"tables": tables, "skipped": skipped}


def materialise(root: str, snap: Any, id_: Any) -> dict[str, Any]:
    """One table, ready for the chart tool: CSV bytes, its columns, an optional datapackage and the
    dataset's caveats, and where it came from."""
    id_ = js.to_string("" if id_ is None else id_)
    titles = {s.get("id"): s.get("title") for s in (snap or {}).get("sources") or []}
    m = re.fullmatch(r"figure:([a-z][a-z0-9-]{0,63})", id_)
    if m:
        item = next((f for f in figure_index(root)["items"] if f["id"] == m.group(1) and f.get("kind") != "chart"), None)
        if not item:
            raise Refused(404, f'There is no figure "{m.group(1)}" to show.')
        try:
            f = explorer_figure(root, m.group(1))
        except (OSError, ValueError) as error:
            raise Refused(422, f"Figure {m.group(1)} could not be read: {error}.") from None
        named = _sources_of(f.get("sources"))
        source_title = "; ".join(f"{s} {titles[s]}" if titles.get(s) else s for s in named) if named else ""
        t = figure_as_table(f, f["rows"], {"sourceTitle": source_title})
        return {"id": id_, "name": m.group(1), "title": js.to_string(item.get("title") if item.get("title") is not None else f.get("title") if f.get("title") is not None else m.group(1)),
                "csv": to_csv(t["header"], t["rows"]).encode(), "rows": len(t["rows"]), "columns": t["header"], "datapackage": t["datapackage"], "caveats": [], "sources": named, "dataset": None}
    m = re.fullmatch(r"source:([A-Za-z]+\d+)(?::(\d+))?", id_)
    if m:
        s = next((x for x in (snap or {}).get("sources") or [] if x.get("id") == m.group(1)), None)
        path = safe_join(root, s["local"]) if s and s.get("local") else None
        if not path or not os.path.exists(path):
            raise Refused(404, f"{m.group(1)} has no held copy to show.")
        if os.path.getsize(path) > MAX_TABLE_BYTES:
            raise Refused(413, f"{m.group(1)} is over the {MAX_TABLE_BYTES // 1024 // 1024} MB limit for showing a table here.")
        found = held_tables(path)
        k = int(m.group(2) or 0)
        t = found[k] if k < len(found) else None
        if not t:
            raise Refused(404, f"{m.group(1)} holds no such table.")
        plain = _ext(path) == ".csv" and len(found) == 1
        if plain:
            with open(path, "rb") as fh:
                csv = fh.read()
        else:
            csv = to_csv(t["header"], t["rows"]).encode()
        nm = f"{m.group(1).lower()}{'-' + m.group(2) if m.group(2) else ''}"
        return {"id": id_, "name": nm, "title": f"{m.group(1)}: {s.get('title') if s.get('title') is not None else os.path.basename(path)}", "csv": csv, "rows": len(t["rows"]),
                "columns": t["header"], "datapackage": None, "caveats": [], "sources": [m.group(1)], "dataset": None}
    m = re.fullmatch(r"pin:([a-z0-9][a-z0-9._-]{0,63})", id_)
    if m:
        loose = read_pins_loosely(root)
        p = next((x for x in loose["pins"] if x["pin"]["dataset_id"] == m.group(1)), None)
        if not p:
            why = next((x["why"] for x in loose["skipped"] if x["id"] == id_), None)
            raise Refused(404, why or f'There is no pinned dataset "{m.group(1)}".')
        got = tables_in(p["data"])
        t = got[0] if got else None
        if not t:
            raise Refused(422, f"The pinned data of {m.group(1)} is not a table.")
        datapackage = None
        try:
            with open(os.path.join(p["release"], "datapackage.json"), encoding="utf-8") as fh:
                datapackage = loads_js(fh.read())
            if isinstance(datapackage.get("resources"), list) and len(datapackage["resources"]) == 1:
                datapackage["resources"][0]["path"] = f"{m.group(1)}.csv"
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        with open(p["data"], "rb") as fh:
            csv = fh.read()
        return {"id": id_, "name": m.group(1), "title": f"{p['pin'].get('title') or m.group(1)} · release {p['pin']['release_id']}", "csv": csv, "rows": len(t["rows"]),
                "columns": [js.to_string(h) for h in t["header"]], "datapackage": datapackage, "caveats": caveats_of_pin(p), "sources": _sources_of(p["pin"].get("sources")),
                "dataset": {"id": m.group(1), "release_id": p["pin"]["release_id"], "manifest_sha256": p["pin"].get("manifest_sha256") if isinstance(p["pin"].get("manifest_sha256"), str) else None}}
    raise Refused(400, "Choose a table: figure:<id>, source:<id> or pin:<dataset>.")


# ---- running the tool -----------------------------------------------------------------------


def cache_root(config_dir: str, root: str) -> str:
    return os.path.join(config_dir, "figures", sha(root)[:16])


def stage(d: str, t: dict[str, Any]) -> dict[str, Any]:
    """Write the table where the tool can read it, with its datapackage and caveats beside it."""
    os.makedirs(d, exist_ok=True)
    csv = os.path.join(d, f"{t['name']}.csv")
    with open(csv, "wb") as fh:
        fh.write(t["csv"])
    if t["datapackage"]:
        dp = copy.deepcopy(t["datapackage"])
        if isinstance(dp.get("resources"), list) and dp["resources"]:
            dp["resources"][0]["path"] = f"{t['name']}.csv"
        with open(os.path.join(d, "datapackage.json"), "w", encoding="utf-8") as fh:
            fh.write(dumps_js(dp, 2))
    caveats = None
    if t["caveats"]:
        caveats = os.path.join(d, "caveats.json")
        with open(caveats, "w", encoding="utf-8") as fh:
            fh.write(dumps_js(t["caveats"], 2))
    return {"csv": csv, "caveats": caveats}


def refusal(r: dict[str, Any], what: str) -> Refused:
    if r.get("missing"):
        return Refused(409, f"The chart tool ({vizier_command(settings.env)[0]}) is not installed. {(role_by_id('figures') or {}).get('fix')}.")
    if r.get("timedOut"):
        return Refused(504, f"The chart tool took longer than {round(show_timeout())} s {what} and was stopped. Try a smaller table or fewer options.")
    said = tail(r.get("stderr")) or tail(r.get("stdout"))
    code = r.get("code")
    return Refused(422, f"The chart tool could not {what}" + (f": {said}" if said else f" (exit {code})."))


def parse_json(text: str) -> Any:
    try:
        return loads_js(text)
    except ValueError:
        at = text.find("{")
        if at > 0:
            try:
                return loads_js(text[at:])
            except ValueError:
                pass
        return None


def run_key(t: dict[str, Any], parts: list[str]) -> str:
    return sha("\n".join([sha(t["csv"]), dumps_js(t["datapackage"]), dumps_js(t["caveats"]), *parts, " ".join(vizier_command(settings.env))]))[:32]


def prune(runs: str) -> None:
    try:
        dirs = sorted(((n, os.stat(os.path.join(runs, n)).st_mtime) for n in os.listdir(runs) if RUN_KEY.match(n)), key=lambda x: -x[1])
        for n, _ in dirs[KEEP_RUNS:]:
            shutil.rmtree(os.path.join(runs, n), ignore_errors=True)
    except OSError:
        pass


async def cached_run(base: str, t: dict[str, Any], key: str, build: Callable[[dict[str, Any], str], list[str]],
                     read: Callable[[dict[str, Any], str, set[str]], dict[str, Any]]) -> dict[str, Any]:
    """Run the tool once for a key, or return the cached record. Only the files a run names are
    kept, and only those are ever served."""
    d = os.path.join(base, "runs", key)
    record = os.path.join(d, "result.json")
    if os.path.exists(record):
        return read_json(record)
    if key in _inflight:
        return await asyncio.shield(_inflight[key])

    async def job() -> dict[str, Any]:
        tmp = f"{d}.tmp-{secrets.token_hex(4)}"
        try:
            staged = stage(os.path.join(tmp, "table"), t)
            out = os.path.join(tmp, "out")
            r = await runner()(build(staged, out), timeout=show_timeout(), cwd=tmp, env=without_token(settings.env))
            produced = set(os.listdir(out)) if os.path.exists(out) else set()
            got = read(r, out, produced)
            os.makedirs(d, exist_ok=True)
            for f in got["files"]:
                shutil.copyfile(os.path.join(out, f), os.path.join(d, f))
            with open(os.path.join(d, "input.csv"), "wb") as fh:
                fh.write(t["csv"])
            run = {"key": key, "at": now_iso(), "table": {"id": t["id"], "title": t["title"], "rows": t["rows"], "sha256": sha(t["csv"]), "sources": t["sources"],
                                                          "dataset": t["dataset"], "caveats": len(t["caveats"])}, **got}
            write_json(record, run)
            prune(os.path.join(base, "runs"))
            return run
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    task = asyncio.ensure_future(job())
    _inflight[key] = task
    try:
        return await asyncio.shield(task)
    finally:
        _inflight.pop(key, None)


def read_show_run(r: dict[str, Any], out: str, produced: set[str]) -> dict[str, Any]:
    if r.get("code") != 0:
        raise refusal(r, "show this table")
    raw = parse_json(r.get("stdout") or "")
    if not raw and os.path.exists(os.path.join(out, "spec.json")):
        with open(os.path.join(out, "spec.json"), encoding="utf-8") as fh:
            raw = parse_json(fh.read())
    if not raw:
        raise Refused(422, f"The chart tool answered, but not with JSON: {first_line(r.get('stdout')) or first_line(r.get('stderr')) or 'nothing'}")
    try:
        spec = normalize_spec(raw)
    except ValueError as error:
        raise Refused(422, f"The chart tool's answer could not be read: {error}.") from None
    for o in spec["options"]:
        for k in [k for k, f in o["files"].items() if f not in produced]:
            del o["files"][k]
        o["rendered"] = len(o["files"]) > 0
    return {"raw": raw, "spec": spec}


async def suggest(base: str, t: dict[str, Any], args: list[str], inp: dict[str, Any]) -> dict[str, Any]:
    """Run ``show`` for a table and arguments, or return the cached run. Returns the run record."""
    def build(staged: dict[str, Any], out: str) -> list[str]:
        return ["show", staged["csv"], *args, *([f"--caveats={staged['caveats']}"] if staged["caveats"] else []), f"--out={out}", "--json"]

    def read(r: dict[str, Any], out: str, produced: set[str]) -> dict[str, Any]:
        spec = read_show_run(r, out, produced)["spec"]
        return {"kind": "show", "input": {"for": inp.get("for") or "", "x": inp.get("x") or "", "y": inp.get("y") or "", "series": inp.get("series") or "",
                                          "top": inp.get("top")}, "spec": spec, "files": sorted(run_files(spec))}

    return await cached_run(base, t, run_key(t, ["show", *args]), build, read)


def subset(t: dict[str, Any], where: list[dict[str, str]]) -> dict[str, Any]:
    """Only the rows matching every filter, for the reduced mode (explore filters for itself)."""
    if not where:
        return t
    rows = [r for r in parse_delimited(t["csv"].decode("utf-8", "replace")) if len(r) > 1 or r[0]]
    header, body = rows[0], rows[1:]
    at = [(header.index(w["column"]) if w["column"] in header else -1, w["value"]) for w in where]
    kept = [r for r in body if all((r[k] if 0 <= k < len(r) else "") == v for k, v in at)]
    if not kept:
        raise Refused(422, f"No rows match {' and '.join(w['column'] + ' = ' + w['value'] for w in where)}.")
    return {**t, "csv": to_csv(header, kept).encode(), "rows": len(kept)}


def explore_input(t: dict[str, Any], inp: dict[str, Any]) -> dict[str, Any]:
    """The exploration's arguments, checked against the table before anything runs."""
    def col(v: Any) -> str:
        c = js.trim(js.to_string("" if v is None else v))
        if c and c not in t["columns"]:
            raise Refused(400, f'The table has no column "{c}".')
        return c

    focus, by = col(inp.get("focus")), col(inp.get("by"))
    try:
        where = where_args(inp.get("where"), t["columns"])
        picked = show_args({"x": inp.get("x"), "y": inp.get("y"), "series": inp.get("series")}, t["columns"])
    except ValueError as error:
        raise Refused(400, str(error)) from None
    view = js.to_string(inp.get("view") or "")
    if view and not VIEW_ID.match(view):
        raise Refused(400, "That is not a view id.")
    max_views = min(60, max(1, int(js.to_number(inp["maxViews"]) or 0))) if inp.get("maxViews") else None
    return {"focus": focus, "by": by, "where": where, "picked": picked, "view": view, "maxViews": max_views,
            "clean": {"focus": focus, "by": by, "where": where, "x": inp.get("x") or "", "y": inp.get("y") or "", "series": inp.get("series") or "", "view": view}}


async def explore(base: str, t: dict[str, Any], inp: dict[str, Any], e: dict[str, Any]) -> dict[str, Any]:
    """Explore a table: with ``vizier explore`` when the tool has it, else the reduced form from
    ``show`` (the column profile, and options drawn for the columns the person picks)."""
    focus, by, where, picked, view_id, max_views, clean = e["focus"], e["by"], e["where"], e["picked"], e["view"], e["maxViews"], e["clean"]
    if await explore_ready():
        args = [*([f"--focus={focus}"] if focus else []), *([f"--by={by}"] if by else []), *[f"--where={w['column']}={w['value']}" for w in where],
                *([f"--view={view_id}"] if view_id else []), *([f"--max-views={max_views}"] if max_views else [])]
        # explore has no x/y/series: a picked pair is drawn by show, beside the exploration
        pair = await explore_pair(base, subset(t, where), picked) if picked else None

        def read(r: dict[str, Any], out: str, produced: set[str]) -> dict[str, Any]:
            if r.get("code") != 0:
                raise refusal(r, "explore this table")
            raw = parse_json(r.get("stdout") or "")
            if not raw and os.path.exists(os.path.join(out, "explore.json")):
                with open(os.path.join(out, "explore.json"), encoding="utf-8") as fh:
                    raw = parse_json(fh.read())
            if not raw:
                raise Refused(422, f"The chart tool answered, but not with JSON: {first_line(r.get('stdout')) or first_line(r.get('stderr')) or 'nothing'}")
            try:
                ex = normalize_explore(raw)
            except ValueError as error:
                raise Refused(422, f"The exploration could not be read: {error}.") from None
            for v in ex["views"]:
                if v["file"] and v["file"] not in produced:
                    v["file"] = None
            return {"kind": "explore", "input": {**clean, "x": "", "y": "", "series": ""}, "explore": ex, "files": [v["file"] for v in ex["views"] if v["file"]]}

        run = await cached_run(base, t, run_key(t, ["explore", *args]), lambda staged, out: ["explore", staged["csv"], *args, f"--out={out}", "--json"], read)
        return {"run": run, "pair": pair}
    # Reduced: focus and split-by become the columns `show` draws, unless the person picked them.
    sub = subset(t, where)
    show_input = {"x": inp.get("x") or (focus if focus and not inp.get("y") else ""), "y": inp.get("y") or "", "series": inp.get("series") or by or "", "top": 4}
    try:
        args = show_args(show_input, t["columns"])
    except ValueError as error:
        raise Refused(400, str(error)) from None

    def read_reduced(r: dict[str, Any], out: str, produced: set[str]) -> dict[str, Any]:
        got = read_show_run(r, out, produced)
        ex = explore_from_show(got["raw"], got["spec"], {"focus": focus, "by": by, "where": where})
        ex["notes"].insert(0, "This chart tool has no explore command yet, so this is a reduced look: the column profile, and the forms it would draw for the columns chosen. Pick x, y and colour to look at other pairs.")
        return {"kind": "explore", "input": clean, "explore": ex, "files": [v["file"] for v in ex["views"] if v["file"]]}

    run = await cached_run(base, sub, run_key(sub, ["reduced", *args]),
                           lambda staged, out: ["show", staged["csv"], *args, *([f"--caveats={staged['caveats']}"] if staged["caveats"] else []), f"--out={out}", "--json"],
                           read_reduced)
    return {"run": run, "pair": None}


async def explore_pair(base: str, t: dict[str, Any], args: list[str]) -> dict[str, Any]:
    """A pair the person picked, drawn by show (no claim), as explore views."""
    def read(r: dict[str, Any], out: str, produced: set[str]) -> dict[str, Any]:
        got = read_show_run(r, out, produced)
        ex = explore_from_show(got["raw"], got["spec"])
        return {"kind": "explore", "input": {"focus": "", "by": "", "where": [], "x": "", "y": "", "series": "", "view": "", "picked": args}, "explore": ex,
                "files": [v["file"] for v in ex["views"] if v["file"]]}

    return await cached_run(base, t, run_key(t, ["pair", *args]), lambda staged, out: ["show", staged["csv"], *args, "--top=2", f"--out={out}", "--json"], read)


def render_url(slug: str, key: str, f: str) -> str:
    from urllib.parse import quote
    return f"/api/nb/{quote(slug, safe='')}/figures/render/{key}/{quote(f, safe='')}"


def present(slug: str, run: dict[str, Any]) -> dict[str, Any]:
    """A run as the app sees it: the spec, and where each produced file can be fetched."""
    return {"key": run["key"], "at": run["at"], "table": run["table"], "input": run["input"],
            "spec": {**run["spec"], "options": [{**o, "urls": {k: render_url(slug, run["key"], f) for k, f in o["files"].items()}} for o in run["spec"]["options"]]}}


def present_explore(slug: str, run: dict[str, Any] | None) -> dict[str, Any] | None:
    if not run:
        return None
    return {"key": run["key"], "at": run["at"], "table": run["table"], "input": run["input"],
            "explore": {**run["explore"], "views": [{**v, "url": render_url(slug, run["key"], v["file"]) if v["file"] else None} for v in run["explore"]["views"]]}}


# ---- the exploration log --------------------------------------------------------------------
#
# story/explorations.jsonl, owned by this feature: each view a person opened large or acted on, so
# a published package can say how a finding was first seen and how many views were looked at on
# the way. Thumbnails drawn are not logged.


def exploration_log(root: str) -> Any:
    return journal(os.path.join(story_dir(root), "explorations.jsonl"))


def run_of(base: str, key: Any) -> dict[str, Any]:
    if not RUN_KEY.match(js.to_string("" if key is None else key)):
        raise Refused(400, "Name the run: give its key.")
    try:
        run = read_json(os.path.join(base, "runs", key, "result.json"), None)
    except ValueError:
        run = None
    if not run:
        raise Refused(404, "That run is no longer cached. Look again, then act on the view.")
    return run


def view_of(run: dict[str, Any], id_: str) -> dict[str, Any] | None:
    if run.get("kind") != "explore":
        return None
    v = next((x for x in run["explore"]["views"] if x.get("id") == id_), None)
    if not v:
        raise Refused(404, f'The run has no view "{id_}".')
    return v


def log_exploration(root: str, base: str, actor: str, *, key: Any, view: Any, act_: Any, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    if act_ not in ACTS:
        raise Refused(400, f"Log one of: {', '.join(ACTS)}.")
    run = run_of(base, key)
    v = view_of(run, js.to_string(view)) if view else None
    return exploration_log(root).append(actor, act_, {
        "table": run["table"]["id"], "key": run["key"], "mode": run["explore"]["mode"] if run.get("kind") == "explore" else "show", "input": run["input"],
        "view": {"id": v["id"], "kind": v["kind"], "title": v["title"], "fields": v["fields"], "n": v["n"], "stat": v["stat"]} if v else None,
        "examined": run["explore"]["comparisons_examined"] if run.get("kind") == "explore" else None, **(detail or {})})


def explorations(root: str) -> dict[str, Any]:
    """The log and its counts: rows, distinct views looked at, tables, notes and questions made."""
    rows = exploration_log(root).read()
    views = {f"{r.get('key')}:{r['view']['id']}" for r in rows if isinstance(r.get("view"), dict) and r["view"].get("id")}
    return {"rows": rows, "counts": {"rows": len(rows), "views": len(views), "tables": len({js.to_string(r.get("table")) for r in rows}),
                                     "noted": sum(1 for r in rows if r.get("event") == "noted"), "questions": sum(1 for r in rows if r.get("event") == "question")}}


def _num_words(v: Any) -> str:
    return "—" if v is None else js.to_string(v)


def how_found(run: dict[str, Any], view: dict[str, Any] | None) -> str:
    """How a view was found, for the record a note or question leaves: how many comparisons the
    exploration examined and, where the view has a statistic, its n and what its most extreme rows
    do to it. A later claim built on the note carries this."""
    parts: list[str] = []
    ex = run.get("explore") if run.get("kind") == "explore" else None
    examined = (ex or {}).get("comparisons_examined") or {}
    pairs, breakdowns = examined.get("pairs"), examined.get("breakdowns")
    if pairs is not None or breakdowns is not None:
        counted = [f"{pairs} pair{'' if pairs == 1 else 's'}" if pairs is not None else None,
                   f"{breakdowns} breakdown{'' if breakdowns == 1 else 's'}" if breakdowns is not None else None]
        parts.append(f"one of {' and '.join(x for x in counted if x)} examined in this exploration")
    elif ex is not None:
        parts.append("comparisons examined were not counted (a reduced look)")
    else:
        parts.append("seen among the options drawn for a chart, not in an exploration")
    stat = (view or {}).get("stat") or None
    if view and view.get("kind") == "conditioned":
        parts.append(f"a conditioned view ({view.get('title')})")
    if stat and stat.get("name"):
        parts.append(f"{stat['name']} {_num_words(stat.get('value'))} on n={_num_words(stat.get('n') if stat.get('n') is not None else view.get('n'))}")
        w = stat.get("without_top_rows")
        if isinstance(w, dict) and w.get("dropped") is not None:
            dropped = w["dropped"]
            parts.append(f"without its {dropped} most extreme row{'' if dropped == 1 else 's'} the {stat['name']} is "
                         + ("not computable" if w.get("value") is None else js.to_string(w["value"])))
    elif view and view.get("n") is not None:
        parts.append(f"n={view['n']}")
    return f"[how it was found: {'; '.join(parts)}]"


# ---- keeping one ----------------------------------------------------------------------------


def kept_charts(root: str) -> list[dict[str, Any]]:
    """The kept charts in the index: [{id, title, form, claims}], for the picture. Unreadable ones say so."""
    out = []
    for f in figure_index(root)["items"]:
        if f.get("kind") != "chart":
            continue
        try:
            with open(os.path.join(root, "analysis", "figures", f["id"], "chart.json"), encoding="utf-8") as fh:
                c = check_chart(loads_js(fh.read()))
            out.append({"id": f["id"], "title": js.to_string(f.get("title") if f.get("title") is not None else c["title"]), "form": c["form"], "claims": c["claims"]})
        except (OSError, ValueError) as error:
            out.append({"id": f["id"], "title": js.to_string(f.get("title") if f.get("title") is not None else f["id"]), "form": None, "claims": [], "error": str(error)})
    return out


def dataset_caveats(root: str, snap: Any, dataset: Any) -> list[dict[str, Any]]:
    """The caveats in force for the pinned dataset a chart draws on: its known issues and the uses
    its rights prohibit, as ``logic.data.caveats_for`` says them."""
    if not isinstance(dataset, dict) or not dataset.get("id"):
        return []
    from . import data as data_feature

    datasets = data_feature.picture(root, snap)["datasets"]
    return caveats_for([dataset["id"]], {"datasets": datasets})


def kept_title(b: dict[str, Any]) -> str:
    """The title a person gave a chart they keep, as ``keep`` records it ("" when none)."""
    return js.u16slice(js.trim(re.sub(r"\s+", " ", js.to_string(b.get("title") or ""))), 0, 200)


def tool_title(o: dict[str, Any]) -> str:
    return (o.get("words") or {}).get("title") or o.get("title") or ""


async def retitle(root: str, base: str, snap: Any, b: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """When a person keeps a drawn chart under a title of their own, the chart's SVG should carry
    it too, not the tool's. If the chart tool accepts ``--title``, the option is drawn again with
    it (a cached run like any other) and the keep is pointed at that drawing. Answers the body to
    keep with, and what happened to the title in the drawing: ``{in_chart: "yours" | "tool's",
    tool_title, why?}``, or None when there is nothing to reconcile."""
    title = kept_title(b)
    try:
        run = read_json(os.path.join(base, "runs", js.to_string(b.get("key") or ""), "result.json"), None) if RUN_KEY.match(js.to_string(b.get("key") or "")) else None
    except ValueError:
        run = None
    if not title or not run or run.get("kind") == "explore" or not run.get("spec"):
        return b, None
    rank = js.to_number(b.get("rank"))
    o = next((x for x in run["spec"]["options"] if x.get("rank") == rank), None)
    if not o or not (o.get("files") or {}).get("svg") or title == tool_title(o):
        return b, None
    said = {"in_chart": "tool's", "tool_title": tool_title(o)}
    if not (await readiness()).get("accepts_title"):
        return b, {**said, "why": "The chart tool does not take a title, so the drawing keeps its own; yours is the figure's title everywhere else."}
    try:
        t = await asyncio.to_thread(materialise, root, snap, run["table"]["id"])
        inp = run.get("input") or {}
        again = await suggest(base, t, [*show_args(inp, t["columns"]), f"--title={title}"], inp)
    except (Refused, ValueError) as error:
        return b, {**said, "why": f"The chart could not be drawn again with your title ({getattr(error, 'message', None) or error}), so the drawing keeps its own."}
    match = next((x for x in again["spec"]["options"] if x.get("form") == o.get("form") and x.get("variant") == o.get("variant") and (x.get("files") or {}).get("svg")), None)
    if not match:
        return b, {**said, "why": "Drawn again with your title, the chart tool no longer offered this form, so the drawing keeps its own title."}
    return {**b, "key": again["key"], "rank": match["rank"]}, {"in_chart": "yours", "tool_title": tool_title(o)}


def keep(root: str, base: str, snap: Any, actor: str, b: dict[str, Any]) -> dict[str, Any]:
    key = js.to_string(b.get("key") or "")
    if not RUN_KEY.match(key):
        raise Refused(400, "Keep an option from a run: give its key.")
    d = os.path.join(base, "runs", key)
    try:
        run = read_json(os.path.join(d, "result.json"), None)
    except ValueError:
        run = None
    if not run:
        raise Refused(404, 'That run is no longer cached. Ask "Show me how" again, then keep the option.')
    if run.get("kind") == "explore" or not run.get("spec"):
        raise Refused(409, 'That is an exploration. Use "Show this for the story" to get options to keep.')
    rank = js.to_number(b.get("rank"))
    o = next((x for x in run["spec"]["options"] if x.get("rank") == rank), None)
    if not o:
        raise Refused(404, f"The run has no option {js.to_string(b.get('rank'))}.")
    if not o.get("rendered"):
        raise Refused(409, f"Option {o['rank']} ({o['title']}) has not been drawn yet. Draw it first, then keep it.")
    known = {c.get("id") for c in (snap or {}).get("claims") or []}
    claims = list(dict.fromkeys(js.to_string(x) for x in (b.get("claims") if isinstance(b.get("claims"), list) else [])))
    unknown = [i for i in claims if not CLAIM_ID.match(i) or i not in known]
    if unknown:
        raise Refused(400, f"The notebook has no claim {', '.join(unknown)}.")

    figs = os.path.join(root, "analysis", "figures")
    index_file = os.path.join(figs, "index.json")
    index: Any = {"version": 1, "figures": []}
    if os.path.exists(index_file):
        try:
            with open(index_file, encoding="utf-8") as fh:
                index = loads_js(fh.read())
        except ValueError:
            raise Refused(409, "analysis/figures/index.json is not readable JSON, so nothing was added to it. Fix the index first.") from None
        if not isinstance(index, dict) or index.get("version") != 1 or not isinstance(index.get("figures"), list):
            raise Refused(409, "analysis/figures/index.json is not a version 1 figure index, so nothing was added to it.")
    title = kept_title(b) or (o.get("words") or {}).get("title") or o["title"]
    taken = [*[f.get("id") if isinstance(f, dict) else None for f in index["figures"]], *(os.listdir(figs) if os.path.exists(figs) else [])]
    id_ = chart_id(title, o["form"], taken)
    serves = b.get("serves") if isinstance(b.get("serves"), dict) else {}
    serves_claim = serves.get("claim") if isinstance(serves.get("claim"), str) and CLAIM_ID.match(serves["claim"]) and serves["claim"] in known else None
    serves_question = serves.get("reader_question") if isinstance(serves.get("reader_question"), str) and re.fullmatch(r"RQ\d+", serves["reader_question"]) else None
    chart = {
        "format": CHART_FORMAT, "id": id_, "title": title, "form": o["form"], "variant": o.get("variant"), "rank": o["rank"], "reason": o.get("reason"),
        "shows": o.get("shows"), "hides": o.get("hides"), "mistakes": o.get("mistakes"), "words": {**(o.get("words") or {}), "title": title},
        "notes": o.get("notes"), "roles": o.get("roles"), "fields": run["spec"].get("fields"),
        "serves": {"text": js.to_string(run["input"].get("for") or ""), "claim": serves_claim, "reader_question": serves_question},
        "claims": claims, "sources": run["table"].get("sources") or [], "dataset": run["table"].get("dataset"),
        "from": {"id": run["table"]["id"], "title": run["table"]["title"], "rows": run["table"]["rows"], "sha256": run["table"]["sha256"]},
        "rendering": "chart.svg" if o["files"].get("svg") else None, "rows": "rows.csv",
        **({"table": "table.csv"} if o["files"].get("csv") else {}), **({"text": o["text"]} if o.get("text") else {}),
        "caveats": run["spec"].get("caveats"), "dataset_caveats": dataset_caveats(root, snap, run["table"].get("dataset")),
        "datawrapper": o.get("datawrapper"),
        "tool": {"name": "vizier", "version": run["spec"].get("vizier_version"), "schema": run["spec"].get("schema"), "input": run["input"]},
        "kept_by": actor, "kept_at": now_iso(),
    }
    check_chart(chart)
    out = os.path.join(figs, id_)
    os.makedirs(out, exist_ok=True)
    if o["files"].get("svg"):
        shutil.copyfile(os.path.join(d, o["files"]["svg"]), os.path.join(out, "chart.svg"))
    if o["files"].get("csv"):
        shutil.copyfile(os.path.join(d, o["files"]["csv"]), os.path.join(out, "table.csv"))
    if o.get("text"):
        with open(os.path.join(out, "chart.txt"), "w", encoding="utf-8") as fh:
            fh.write(o["text"] + "\n")
    shutil.copyfile(os.path.join(d, "input.csv"), os.path.join(out, "rows.csv"))
    write_json(os.path.join(out, "chart.json"), chart)
    index["figures"].append({"id": id_, "title": title, "kind": "chart"})
    write_json(index_file, index)
    story_journal(root).append(actor, "figure.kept", {"figure": id_, "form": o["form"], "rank": o["rank"], "claims": claims, "table": run["table"]["id"]})
    return {"id": id_, "title": title, "chart": {**check_chart(chart), "dataset_caveats": chart["dataset_caveats"]}}


# ---- Datawrapper ----------------------------------------------------------------------------


def clip(v: Any) -> Any:
    return f"{v[:4000]}\n… ({len(v) - 4000} more characters)" if isinstance(v, str) and len(v) > 4000 else v


async def datawrapper(base: str, t: dict[str, Any], args: list[str], b: dict[str, Any]) -> dict[str, Any]:
    token = bool(settings.env.get("DATAWRAPPER_API_TOKEN"))
    tmp = os.path.join(base, f"dw-{secrets.token_hex(6)}")
    try:
        staged = stage(os.path.join(tmp, "table"), t)
        r = await runner()(["show", staged["csv"], *args, *([f"--caveats={staged['caveats']}"] if staged["caveats"] else []), "--format=datawrapper",
                            *([] if token else ["--dry-run"]), f"--out={os.path.join(tmp, 'out')}", "--json"],
                           timeout=show_timeout(), cwd=tmp, env=settings.env if token else without_token(settings.env))
        if r.get("code") != 0:
            raise refusal(r, "build the Datawrapper chart")
        raw = parse_json(r.get("stdout") or "")
        dw = raw.get("datawrapper") if isinstance(raw, dict) else None
        if not isinstance(dw, dict):
            raise Refused(422, "The chart tool answered without a Datawrapper section.")
        sent = dw.get("sent") is True
        message = js.to_string(dw.get("message") if dw.get("message") is not None else "Created on Datawrapper.") if sent else js.trim(
            f"Nothing was sent to Datawrapper. {js.to_string(dw.get('message') or '') if token else 'The server has no DATAWRAPPER_API_TOKEN, so these are the requests it would make.'}")
        requests = [{"method": q.get("method"), "path": q.get("path"), "content_type": q.get("content_type"),
                     "body": clip(q["body"]) if isinstance(q.get("body"), str) else clip(dumps_js(q.get("body"), 2))} for q in dw["requests"]] if isinstance(dw.get("requests"), list) else []
        return {"sent": sent, "dry_run": not sent, "message": message, "form": dw.get("form"), "variant": dw.get("variant"), "type": dw.get("type"), "why": dw.get("why"),
                "skipped": dw["skipped"] if isinstance(dw.get("skipped"), list) else [], "requests": requests,
                **{k: dw[k] for k in ("id", "edit_url", "public_url", "url") if isinstance(dw.get(k), str)}}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---- serving files --------------------------------------------------------------------------


def serve_file(path: str, name_: str, *, immutable: bool = False, download: bool = False) -> Response:
    headers = {"x-content-type-options": "nosniff", "content-security-policy": CSP, "cache-control": "private, max-age=86400" if immutable else "no-store"}
    if download:
        safe = re.sub(r"[^\w.-]", "_", name_)  # outside the f-string: a backslash there needs Python 3.12
        headers["content-disposition"] = f'attachment; filename="{safe}"'
    with open(path, "rb") as fh:
        body = fh.read()
    return Response(body, media_type=TYPES.get(_ext(name_), "application/octet-stream"), headers=headers)


# ---- the feature ----------------------------------------------------------------------------


def picture(root: str, snap: Any) -> dict[str, Any]:
    """Kept small: sent to every open tab on every change."""
    try:
        counts = explorations(root)["counts"]
    except Exception:  # noqa: BLE001
        counts = None
    return {"charts": kept_charts(root), "explorations": counts}


def register(admin: Any, services: Any) -> None:
    if not settings.configured_env:
        settings.env = dict(services.settings.environ)

    def base_of(hub: Any) -> str:
        return cache_root(services.settings.config_dir, hub.root)

    def fail(e: Refused) -> Exception:
        return admin.AdminError(e.message, e.status)

    async def snap_of(hub: Any) -> Any:
        if hub.snap is None:
            await hub.refresh()
        return hub.snap

    def hub_of(p: dict[str, Any]) -> Any:
        return services.open_hub(admin, p.get("slug"))

    async def gate() -> None:
        role = await readiness()
        if not role["ready"]:
            raise admin.AdminError(f"{role['title']} are not available: {role['detail']} To fix: {role['fix']}.", 409)

    @admin.read("/nb/{slug}/figures/tables")
    async def tables_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        snap = await snap_of(hub)
        role = await readiness()
        listed = await asyncio.to_thread(list_tables, hub.root, snap)
        explores = await explore_ready() if role["ready"] else False
        return {"role": role, "explore": explores, **listed, "charts": kept_charts(hub.root), "datawrapper": {"token": bool(settings.env.get("DATAWRAPPER_API_TOKEN"))}}

    @admin.read("/nb/{slug}/figures/explorations")
    async def explorations_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        return explorations(hub.root)

    @admin.read("/nb/{slug}/figures/render/{key}/{file}")
    async def render_read(ctx: Any) -> Response:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        key, file = ctx.path_params["key"], ctx.path_params["file"]
        if not RUN_KEY.match(key) or not RUN_FILE.match(file) or os.path.basename(file) != file:
            raise admin.NotFound("Not found.")
        d = os.path.join(base_of(hub), "runs", key)
        try:
            run = read_json(os.path.join(d, "result.json"), None)
        except ValueError:
            run = None
        listed = (run.get("files") if run.get("files") is not None else sorted(run_files(run.get("spec")))) if run else []
        if not run or file not in listed or not os.path.exists(os.path.join(d, file)):
            raise admin.NotFound("Not found.")
        return serve_file(os.path.join(d, file), file, immutable=True, download=bool(ctx.query.get("download")))

    def kept_dir(hub: Any, id_: str) -> str:
        if not FIGURE_ID.match(id_) or not any(f["id"] == id_ and f.get("kind") == "chart" for f in figure_index(hub.root)["items"]):
            raise admin.NotFound(f'There is no kept chart "{id_}".')
        return os.path.join(hub.root, "analysis", "figures", id_)

    @admin.read("/nb/{slug}/figures/kept/{id}")
    async def kept_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        id_ = ctx.path_params["id"]
        d = kept_dir(hub, id_)
        try:
            with open(os.path.join(d, "chart.json"), encoding="utf-8") as fh:
                raw = loads_js(fh.read())
        except (OSError, ValueError):
            raise admin.AdminError(f'Kept chart "{id_}" has no readable chart.json.', 422) from None
        try:
            chart = check_chart(raw)
        except ValueError as error:
            raise admin.AdminError(str(error), 422) from None
        return {**chart, "dataset_caveats": raw.get("dataset_caveats") or []}

    @admin.read("/nb/{slug}/figures/kept/{id}/{file}")
    async def kept_file_read(ctx: Any) -> Response:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        d = kept_dir(hub, ctx.path_params["id"])
        file = ctx.path_params["file"]
        if file not in CHART_FILES or not os.path.exists(os.path.join(d, file)):
            raise admin.NotFound("Not found.")
        return serve_file(os.path.join(d, file), file, download=bool(ctx.query.get("download")))

    @admin.command("figures-explore")
    async def figures_explore(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(b)
        await gate()
        snap = await snap_of(hub)
        try:
            t = await asyncio.to_thread(materialise, hub.root, snap, b.get("table"))
            e = explore_input(t, b)
        except Refused as r:
            raise fail(r) from None
        base = base_of(hub)

        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            got = await explore(base, t, b, e)
            return {**present_explore(hub.slug, got["run"]), "pair": present_explore(hub.slug, got["pair"])}

        return services.jobs.start("figures-explore", _plain(work), slug=hub.slug, by=ctx.actor)

    @admin.command("figures-suggest")
    async def figures_suggest(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(b)
        await gate()
        snap = await snap_of(hub)
        try:
            t = await asyncio.to_thread(materialise, hub.root, snap, b.get("table"))
            args = show_args(b, t["columns"])
        except Refused as r:
            raise fail(r) from None
        except ValueError as error:
            raise admin.AdminError(str(error), 400) from None
        base = base_of(hub)

        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            return present(hub.slug, await suggest(base, t, args, b))

        return services.jobs.start("figures-suggest", _plain(work), slug=hub.slug, by=ctx.actor)

    @admin.command("figures-log")
    async def figures_log(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        hub = hub_of(b)
        try:
            async with hub.lock:
                row = log_exploration(hub.root, base_of(hub), ctx.actor, key=b.get("key"), view=b.get("view"), act_=b.get("act"))
        except Refused as r:
            raise fail(r) from None
        hub.poke()
        return row

    async def flip_act(hub: Any, actor: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return await act(services.flip, hub.root, actor, action, params)
        except FlipError as error:
            raise admin.Invalid(error.message) from None
        except ActionError as error:
            raise admin.Invalid(str(error)) from None

    @admin.command("figures-note")
    async def figures_note(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        """"Note what I see": the person's sentence, recorded as a note on a flip question with the
        view cited, and how it was found, so it can be found again. Never a claim."""
        hub = hub_of(b)
        snap = await snap_of(hub)
        try:
            run = run_of(base_of(hub), b.get("key"))
            v = view_of(run, js.to_string(b["view"])) if b.get("view") else None
        except Refused as r:
            raise fail(r) from None
        said = js.trim(js.to_string(b.get("text") or ""))
        if not said:
            raise admin.AdminError("Write what you see, in a sentence.", 400)
        if js.u16len(said) > 2000:
            raise admin.AdminError("Keep the note under 2,000 characters.", 400)
        question = js.to_string(b.get("question") or "")
        if not re.fullmatch(r"Q\d+", question) or not any(q.get("id") == question for q in (snap or {}).get("questions") or []):
            raise admin.AdminError("Choose the notebook question this bears on.", 400)
        need_act(services.person(ctx), "question.note", {"id": question})
        found = how_found(run, v)
        text = f"{said} {view_reference({'table': run['table']['id'], 'view': v, 'input': run['input']})} {found} A lead from looking at the data, not a checked finding."
        async with hub.lock:
            out = await flip_act(hub, ctx.actor, "question.note", {"id": question, "text": text})
            log_exploration(hub.root, base_of(hub), ctx.actor, key=run["key"], view=v["id"] if v else None, act_="noted",
                            detail={"question": question, "text": said, "how_found": found})
        hub.poke()
        return {"ok": True, "question": question, "text": text, "how_found": found, "output": (out or {}).get("output") or ""}

    @admin.command("figures-question")
    async def figures_question(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        """"Make this a question": a new flip question in the person's words, with the view and how
        it was found; the view goes in the log."""
        hub = hub_of(b)
        try:
            run = run_of(base_of(hub), b.get("key"))
            v = view_of(run, js.to_string(b["view"])) if b.get("view") else None
        except Refused as r:
            raise fail(r) from None
        said = js.trim(re.sub(r"\s+", " ", js.to_string(b.get("text") or "")))
        if not said:
            raise admin.AdminError("Write the question.", 400)
        if js.u16len(said) > 600:
            raise admin.AdminError("Keep the question under 600 characters.", 400)
        need_act(services.person(ctx), "question.add", {})
        found = how_found(run, v)
        text = f"{said} {view_reference({'table': run['table']['id'], 'view': v, 'input': run['input']})} {found}"
        async with hub.lock:
            out = await flip_act(hub, ctx.actor, "question.add", {"text": text})
            log_exploration(hub.root, base_of(hub), ctx.actor, key=run["key"], view=v["id"] if v else None, act_="question",
                            detail={"text": said, "how_found": found})
        hub.poke()
        return {"ok": True, "text": said, "recorded": text, "how_found": found, "output": (out or {}).get("output") or ""}

    @admin.command("figures-keep")
    async def figures_keep(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "reporter")
        hub = hub_of(b)
        snap = await snap_of(hub)
        try:
            b, drawn = await retitle(hub.root, base_of(hub), snap, b)
        except Refused as r:
            raise fail(r) from None
        async with hub.lock:
            try:
                out = await asyncio.to_thread(keep, hub.root, base_of(hub), snap, ctx.actor, b)
                if drawn:
                    out = {**out, "title_in_chart": drawn}
            except Refused as r:
                raise fail(r) from None
            except ValueError as error:
                raise admin.AdminError(str(error), 422) from None
        hub.poke()
        return out

    @admin.command("figures-datawrapper")
    async def figures_datawrapper(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "reporter")
        hub = hub_of(b)
        await gate()
        snap = await snap_of(hub)
        token = bool(settings.env.get("DATAWRAPPER_API_TOKEN"))
        if token and b.get("confirm") is not True:
            raise admin.AdminError("Sending creates a chart in your Datawrapper account, an outside service. Confirm it.", 400)
        try:
            t = await asyncio.to_thread(materialise, hub.root, snap, b.get("table"))
            args = show_args(b, t["columns"])
            out = await datawrapper(base_of(hub), t, args, b)
        except Refused as r:
            raise fail(r) from None
        except ValueError as error:
            raise admin.AdminError(str(error), 400) from None
        if out["sent"]:
            async with hub.lock:
                story_journal(hub.root).append(ctx.actor, "figure.datawrapper", {"table": t["id"], "form": out["form"], "type": out["type"], "chart": out.get("id")})
        return out


def _plain(work: Callable[[Callable[[Any], None]], Awaitable[Any]]) -> Callable[[Callable[[Any], None]], Awaitable[Any]]:
    """A job's failure is its message: a refusal reads as the refusal, with its status."""
    async def run(progress: Callable[[Any], None]) -> Any:
        try:
            return await work(progress)
        except Refused as r:
            raise RuntimeError(r.message) from None
    return run
