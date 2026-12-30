"""How to show a table.

| JavaScript         | Python               |
|--------------------|----------------------|
| ``CHART_FORMAT``   | ``CHART_FORMAT``     |
| ``FIGURE_ID``      | ``FIGURE_ID``        |
| ``CLAIM_ID``       | ``CLAIM_ID``         |
| ``CHART_FILES``    | ``CHART_FILES``      |
| ``RUN_FILE``       | ``RUN_FILE``         |
| ``RUN_KEY``        | ``RUN_KEY``          |
| ``TOP_MAX``        | ``TOP_MAX``          |
| ``vizierCommand``  | ``vizier_command``   |
| ``splitCommand``   | ``split_command``    |
| ``normalizeSpec``  | ``normalize_spec``   |
| ``runFiles``       | ``run_files``        |
| ``showArgs``       | ``show_args``        |
| ``caveatsFrom``    | ``caveats_from``     |
| ``figureAsTable``  | ``figure_as_table``  |
| ``chartId``        | ``chart_id``         |
| ``checkChart``     | ``check_chart``      |
| ``chartNotes``     | ``chart_notes``      |
| ``VIEW_KINDS``     | ``VIEW_KINDS``       |
| ``VIEW_ID``        | ``VIEW_ID``          |
| ``normalizeExplore``| ``normalize_explore``|
| ``exploreFromShow``| ``explore_from_show``|
| ``whereArgs``      | ``where_args``       |
| ``viewReference``  | ``view_reference``   |

The id patterns are compiled with ``\\Z`` for the JavaScript's ``$``; test with ``.match``.
Lengths and truncation count UTF-16 code units, as the JavaScript's ``slice`` does. ``runFiles``
returns a ``set``. Errors the JavaScript throws are ``js_compat.JSError`` (a ``ValueError``).
"""

from __future__ import annotations

import re
from typing import Any

from . import js_compat as js
from .js_compat import S, UNDEF, JSError, get, includes, is_finite, is_integer, is_plain_object, nullish, obj, prop, to_string, trim, truthy, typeof, u16len, u16slice

CHART_FORMAT = "stringer/kept-chart/v1"
FIGURE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
CLAIM_ID = re.compile(r"C[0-9]+\Z")
#: The files a kept chart's directory may hold, and so the only ones served or packaged.
CHART_FILES = ["chart.json", "chart.svg", "rows.csv", "table.csv", "chart.txt"]
#: A file a vizier run produced: a plain name, no path.
RUN_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(svg|csv|txt)\Z")
RUN_KEY = re.compile(r"[0-9a-f]{32}\Z")
TOP_MAX = 8


def _test(pattern: re.Pattern[str], v: Any) -> bool:
    """``pattern.test(v)``: the value is read as a string."""
    return bool(pattern.match(to_string(v)))


def vizier_command(env: Any = UNDEF) -> list[str]:
    """STRINGER_VIZIER (a command line, default ``vizier``) as argv."""
    if env is UNDEF:
        env = {}
    line = get(env, "STRINGER_VIZIER")
    argv = split_command(line if truthy(line) else "vizier")
    return argv if argv else ["vizier"]


_IS_WS = re.compile(S)


def split_command(line: Any) -> list[str]:
    """A configured command line into argv: whitespace splits, quotes group, no shell."""
    out: list[str] = []
    cur = ""
    quote = None
    any_ = False
    for ch in to_string("" if nullish(line) else line):
        if quote:
            if ch == quote:
                quote = None
            else:
                cur += ch
        elif ch == '"' or ch == "'":
            quote = ch
            any_ = True
        elif _IS_WS.match(ch):
            if cur or any_:
                out.append(cur)
            cur = ""
            any_ = False
        else:
            cur += ch
    if cur or any_:
        out.append(cur)
    return out


def _str(v: Any, max_: int = 2000) -> str:
    return u16slice(v, 0, max_) if isinstance(v, str) else ""


def _strs(v: Any, max_: int = 40) -> list[str]:
    return [x for x in v if isinstance(x, str)][:max_] if isinstance(v, list) else []


def _note(n: Any) -> dict[str, Any]:
    return {
        "check": _str(prop(n, "check"), 80),
        "severity": _str(prop(n, "severity"), 20) or "info",
        "misread": _str(prop(n, "misread")),
        "fix": _str(prop(n, "fix")),
        "applied": prop(n, "applied") is True,
        "detail": _str(prop(n, "detail")),
    }


def _words(w: Any) -> dict[str, Any]:
    a = prop(w, "annotations")
    ann = js.from_entries([(k, v) for k, v in js.entries(a) if isinstance(v, str)][:40]) if truthy(a) and is_plain_object(a) else {}
    return {
        "title": _str(prop(w, "title"), 400),
        "subtitle": _str(prop(w, "subtitle"), 800),
        "x_label": _str(prop(w, "x_label"), 200),
        "y_label": _str(prop(w, "y_label"), 200),
        "source": _str(prop(w, "source"), 600),
        "notes": _strs(prop(w, "notes")),
        "annotations": ann,
    }


def _files(f: Any) -> dict[str, str]:
    out = {}
    for k in ("svg", "csv", "text"):
        v = prop(f, k)
        if isinstance(v, str) and RUN_FILE.match(v):
            out[k] = v
    return out


def _option(o: Any) -> dict[str, Any]:
    roles = prop(o, "roles")
    roles = roles if truthy(roles) and is_plain_object(roles) else {}
    variant = prop(o, "variant")
    needs = prop(o, "needs")
    notes = prop(o, "notes")
    dw = prop(o, "datawrapper")
    text = prop(o, "text")
    form = prop(o, "form")
    out = {
        "rank": prop(o, "rank") if is_integer(prop(o, "rank")) else None,
        "form": _str(form, 80),
        "variant": u16slice(variant, 0, 80) if isinstance(variant, str) else None,
        "title": _str(prop(o, "title"), 200),
        "reason": _str(prop(o, "reason")),
        "roles": roles,
        "shows": _str(prop(o, "shows")),
        "hides": _str(prop(o, "hides")),
        "mistakes": _strs(prop(o, "mistakes")),
        "drawable": prop(o, "drawable") is not False,
        "needs": u16slice(needs, 0, 1000) if isinstance(needs, str) else None,
        "is_chart": prop(o, "is_chart") is not False and not includes(["sentence", "table", "stat-tile"], form),
        "words": _words(prop(o, "words")) if truthy(prop(o, "words")) else None,
        "notes": [_note(n) for n in notes[:40]] if isinstance(notes, list) else [],
        "datawrapper": {"type": prop(dw, "type") if isinstance(prop(dw, "type"), str) else None, "why": _str(prop(dw, "why"), 600)} if truthy(dw) and typeof(dw) == "object" else None,
        "text": u16slice(text, 0, 4000) if isinstance(text, str) else None,
        "files": _files(prop(o, "files")),
    }
    out["rendered"] = len(out["files"]) > 0
    return out


_SHOW_SCHEMA = re.compile(r"vizier/show-spec/")


def normalize_spec(raw: Any) -> dict[str, Any]:
    """What a ``vizier show`` run said, in one shape whichever way it said it."""
    if not truthy(raw) or not is_plain_object(raw):
        raise JSError("the chart tool did not return a JSON object")
    schema = prop(raw, "schema")
    if isinstance(schema, str) and not _SHOW_SCHEMA.match(schema):
        raise JSError(f"the chart tool returned {schema}, not a show spec")
    raw_chosen = prop(raw, "chosen")
    if isinstance(prop(raw, "options"), list):
        lst = prop(raw, "options")
        if is_integer(raw_chosen):
            chosen = raw_chosen
        else:
            r = prop(raw_chosen, "rank")
            chosen = None if nullish(r) else r
    elif truthy(raw_chosen) and typeof(raw_chosen) == "object":
        alts = prop(raw, "alternatives")
        lst = [raw_chosen, *(alts if isinstance(alts, list) else [])]
        r = get(raw_chosen, "rank")
        chosen = 1 if nullish(r) else r
    else:
        raise JSError("the chart tool returned no options")
    options = [_option(o) for o in lst if truthy(o) and typeof(o) == "object"]
    for i, o in enumerate(options):
        if nullish(o["rank"]):
            o["rank"] = i + 1
    options.sort(key=lambda o: js.num(o["rank"]))
    if not options:
        raise JSError("the chart tool returned no options")
    fields = prop(raw, "fields")
    fields = fields if truthy(fields) and typeof(fields) == "object" else {}
    source = prop(raw, "source")
    claim = prop(raw, "claim")
    caveats = prop(raw, "caveats")

    def _nn(v: Any) -> Any:
        return None if nullish(v) else v

    return {
        "schema": _str(schema, 80) or None,
        "vizier_version": _str(prop(raw, "vizier_version"), 40) or None,
        "claim": claim if isinstance(claim, str) else None,
        "source": {"name": _str(prop(source, "name"), 400), "rows": prop(source, "rows") if is_integer(prop(source, "rows")) else None, "datapackage": prop(source, "datapackage") is True},
        "fields": {"time": _nn(prop(fields, "time")), "measures": _strs(prop(fields, "measures")), "dimensions": _strs(prop(fields, "dimensions")), "label": _nn(prop(fields, "label")), "geometry": _nn(prop(fields, "geometry"))},
        "chosen": chosen if any(js.strict_eq(o["rank"], chosen) for o in options) else options[0]["rank"],
        "options": options,
        "caveats": caveats[:40] if isinstance(caveats, list) else [],
    }


def run_files(spec: Any) -> set[Any]:
    """The files a normalised run produced, so a render route serves only those."""
    out: set[Any] = set()
    options = prop(spec, "options")
    options = [] if nullish(options) else options
    if not isinstance(options, list):
        raise js.JSTypeError("(spec?.options ?? []).flatMap is not a function")
    for o in options:
        f = get(o, "files")
        for v in js.values({} if nullish(f) else f):
            out.add(v)
    return out


_WS_RUN = re.compile(S + "+")


def show_args(input: Any = UNDEF, columns: Any = UNDEF) -> list[str]:  # noqa: A002
    """A request to show a table, checked, as the argv after ``show``'s table argument."""
    if input is UNDEF:
        input = {}  # noqa: A001
    if columns is UNDEF:
        columns = []
    known = js.JSSet(columns)
    args: list[str] = []
    f = get(input, "for")
    said = trim(_WS_RUN.sub(" ", to_string("" if nullish(f) else f)))
    if u16len(said) > 600:
        raise JSError("Say what the figure should show in under 600 characters.")
    if said:
        args.append(f"--for={said}")

    def col(name: str, value: Any) -> None:
        v = trim(to_string("" if nullish(value) else value))
        if not v:
            return
        names = [s for s in (trim(x) for x in v.split(",")) if s] if name == "y" else [v]
        for n in names:
            if not known.has(n):
                raise JSError(f'The table has no column "{n}".')
        args.append(f"--{name}={','.join(names)}")

    col("x", get(input, "x"))
    col("y", get(input, "y"))
    col("series", get(input, "series"))
    top_raw = get(input, "top")
    if top_raw is not UNDEF and top_raw is not None and not js.strict_eq(top_raw, ""):
        top = js.to_number(top_raw)
        if not is_integer(top) or top < 1 or top > TOP_MAX:
            raise JSError(f"Draw between 1 and {TOP_MAX} options.")
        args.append(f"--top={js.num_str(top)}")
    return args


def caveats_from(issues: Any) -> list[dict[str, str]]:
    """Dataset issues (pallet's {id, title, effect, misuse, instead}) as vizier's caveats."""
    if isinstance(issues, list):
        lst = issues
    elif isinstance(prop(issues, "issues"), list):
        lst = prop(issues, "issues")
    else:
        lst = []
    out = []
    for i in lst:
        if not (truthy(i) and typeof(i) == "object"):
            continue
        c = {"effect": _str(prop(i, "effect")) or _str(prop(i, "title")) or _str(prop(i, "description")), "misuse": _str(prop(i, "misuse")), "instead": _str(prop(i, "instead"))}
        if c["effect"]:
            out.append(c)
    return out


# ---- notebook figures as tables -----------------------------------------------------------------

_NOT_ALNUM = re.compile(r"[^a-z0-9]+")
_UNDERSCORE_EDGE = re.compile(r"\A_+|_+\Z")


def _slug_col(s: Any, fallback: str) -> str:
    return _UNDERSCORE_EDGE.sub("", _NOT_ALNUM.sub("_", to_string("" if nullish(s) else s).lower())) or fallback


def figure_as_table(figure: Any, rows: list[Any], options: Any = UNDEF) -> dict[str, Any]:
    """An explorer figure's rows as one flat table, with a datapackage describing each column."""
    if options is UNDEF:
        options = {}
    source_title = prop(options, "sourceTitle")
    if source_title is UNDEF:
        source_title = ""
    metrics = prop(figure, "metrics")
    metrics = metrics if isinstance(metrics, list) else []
    region = _slug_col(prop(figure, "regionLabel"), "region")
    taken = {"area", "place"}
    region_col = f"{region}_group" if region in taken else region
    taken.add(region_col)
    metric_col = js.JSMap()
    for m in metrics:
        c = _slug_col(get(m, "id"), "measure")
        while c in taken:
            c += "_"
        taken.add(c)
        metric_col.set(get(m, "id"), c)
    geographic = any(isinstance(get(r, "path"), str) and get(r, "path") for r in rows)
    header = ["area", "place", region_col, *[metric_col.get(get(m, "id")) for m in metrics], *(["path"] if geographic else [])]

    def line(r: Any) -> list[Any]:
        cells = [get(r, "id"), get(r, "label"), get(r, "region")]
        for m in metrics:
            v = prop(prop(r, "values"), get(m, "id"))
            cells.append(v if is_finite(v) else None)
        if geographic:
            p = get(r, "path")
            cells.append(None if nullish(p) else p)
        return [None if c is UNDEF else c for c in cells]

    body = [line(r) for r in rows]
    geography = prop(figure, "geography")
    region_label = prop(figure, "regionLabel")
    fields: list[dict[str, Any]] = [
        {"name": "area", "type": "string", "title": f"Area ({to_string(geography)})" if truthy(geography) else "Area", "description": "The area code the figure uses"},
        {"name": "place", "type": "string", "title": "Place", "description": "The place name recorded with the area"},
        {"name": region_col, "type": "string", "title": to_string(region_label if truthy(region_label) else "Region")},
    ]
    for m in metrics:
        label, unit, period = get(m, "label"), get(m, "unit"), get(m, "period")
        fields.append({"name": metric_col.get(get(m, "id")), "type": "number", "title": to_string(get(m, "id") if nullish(label) else label), "unit": to_string("" if nullish(unit) else unit), "description": to_string("" if nullish(period) else period)})
    if geographic:
        fields.append({"name": "path", "type": "string", "title": f"Outline (pre-projected SVG path in a {to_string(get(figure, 'width'))} × {to_string(get(figure, 'height'))} frame)"})
    fid = prop(figure, "id")
    title = prop(figure, "title")
    method = prop(figure, "method")
    datapackage: dict[str, Any] = {"name": _slug_col(title if nullish(fid) else fid, "figure").replace("_", "-"), "title": to_string("" if nullish(title) else title)}
    if truthy(method):
        datapackage["description"] = to_string(method)
    if truthy(source_title):
        datapackage["sources"] = [{"title": source_title}]
    datapackage["resources"] = [{"name": "rows", "path": "rows.csv", "schema": {"fields": fields, "missingValues": [""]}}]
    return {"header": header, "rows": body, "datapackage": datapackage}


# ---- kept charts --------------------------------------------------------------------------------

_DASH_RUN = re.compile(r"[^a-z0-9]+")
_DASH_EDGE = re.compile(r"\A-+|-+\Z")
_DASH_TAIL = re.compile(r"-+\Z")
_LEAD_LETTER = re.compile(r"[a-z]")


def chart_id(title: Any, form: Any, taken: Any) -> str:
    """A short, unused figure id for a kept chart."""
    if nullish(taken):
        used = js.JSSet()
    elif isinstance(taken, (list, str)):
        used = js.JSSet(taken)
    else:
        raise js.JSTypeError("object is not iterable (cannot read property Symbol(Symbol.iterator))")
    base = _DASH_TAIL.sub("", u16slice(_DASH_EDGE.sub("", _DASH_RUN.sub("-", to_string("" if nullish(title) else title).lower())), 0, 40), count=1) or to_string(form if truthy(form) else "chart")
    stem = base if _LEAD_LETTER.match(base) else u16slice(f"chart-{base}", 0, 48)
    if not used.has(stem) and FIGURE_ID.match(stem):
        return stem
    n = 2
    while True:
        if not used.has(f"{stem}-{n}"):
            return f"{stem}-{n}"
        n += 1


def check_chart(c: Any) -> dict[str, Any]:
    """Check a chart.json: the chart with only the fields a reader uses, or JSError saying what is wrong."""

    def bad(why: str) -> None:
        raise JSError(f"Invalid kept chart: {why}.")

    if not truthy(c) or not is_plain_object(c):
        bad("not an object")
    if not js.strict_eq(get(c, "format"), CHART_FORMAT):
        bad(f"format is not {CHART_FORMAT}")
    cid = get(c, "id")
    if not _test(FIGURE_ID, "" if nullish(cid) else cid):
        bad("no usable id")
    title = get(c, "title")
    if not isinstance(title, str) or not trim(title):
        bad("no title")
    form = get(c, "form")
    if not isinstance(form, str) or not form:
        bad("no form")
    claims = get(c, "claims")
    if not isinstance(claims, list) or not all(_test(CLAIM_ID, x) for x in claims):
        bad("claims must be claim ids")
    sources = get(c, "sources")
    if not isinstance(sources, list) or not all(isinstance(x, str) for x in sources):
        bad("sources must be ids")
    rendering = get(c, "rendering")
    if rendering is not None and not js.strict_eq(rendering, "chart.svg"):
        bad("rendering must be chart.svg or null")
    if not js.strict_eq(get(c, "rows"), "rows.csv"):
        bad("rows must be rows.csv")
    if not isinstance(get(c, "kept_by"), str) or not isinstance(get(c, "kept_at"), str):
        bad("no record of who kept it")
    if rendering is None and not isinstance(get(c, "text"), str) and not js.strict_eq(get(c, "table"), "table.csv"):
        bad("nothing to show: no rendering, text or table")

    def nn(v: Any) -> Any:
        return None if nullish(v) else v

    serves = get(c, "serves")
    frm = get(c, "from")
    roles = get(c, "roles")
    notes = get(c, "notes")
    words = get(c, "words")
    text = get(c, "text")
    return {
        "format": get(c, "format"),
        "id": cid,
        "title": title,
        "form": form,
        "variant": nn(get(c, "variant")),
        "rank": get(c, "rank") if is_integer(get(c, "rank")) else None,
        "reason": _str(get(c, "reason")),
        "shows": _str(get(c, "shows")),
        "hides": _str(get(c, "hides")),
        "mistakes": _strs(get(c, "mistakes")),
        "words": _words({} if nullish(words) else words),
        "notes": [_note(n) for n in notes] if isinstance(notes, list) else [],
        "roles": roles if truthy(roles) and typeof(roles) == "object" else {},
        "serves": {"text": _str(get(serves, "text")), "claim": nn(get(serves, "claim")), "reader_question": nn(get(serves, "reader_question"))} if truthy(serves) and typeof(serves) == "object" else {"text": "", "claim": None, "reader_question": None},
        "claims": claims,
        "sources": sources,
        "dataset": nn(get(c, "dataset")),
        "table": "table.csv" if js.strict_eq(get(c, "table"), "table.csv") else None,
        "from": {"id": _str(get(frm, "id"), 200), "title": _str(get(frm, "title"), 400), "rows": get(frm, "rows") if is_integer(get(frm, "rows")) else None, "sha256": _str(get(frm, "sha256"), 64)} if truthy(frm) and typeof(frm) == "object" else None,
        "rendering": rendering,
        "rows": get(c, "rows"),
        "text": text if isinstance(text, str) else None,
        "datawrapper": nn(get(c, "datawrapper")),
        "tool": nn(get(c, "tool")),
        "kept_by": get(c, "kept_by"),
        "kept_at": get(c, "kept_at"),
    }


def _iter(v: Any) -> list[Any]:
    if nullish(v):
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return list(v)
    raise js.JSTypeError(f"{typeof(v)} is not iterable")


def chart_notes(chart: Any) -> list[Any]:
    """What a kept chart says about how to read it, as plain lines."""
    lines: list[Any] = []
    words = get(chart, "words")
    if truthy(prop(words, "subtitle")):
        lines.append(get(words, "subtitle"))
    for n in _iter(prop(words, "notes")):
        lines.append(n)
    for n in _iter(get(chart, "notes")):
        if truthy(get(n, "applied")):
            continue
        fix = get(n, "fix")
        lines.append(trim(f"{to_string(get(n, 'misread'))}{(' ' + to_string(fix)) if truthy(fix) else ''}"))
    return js.unique(x for x in lines if truthy(x))


# ---- exploring ----------------------------------------------------------------------------------

VIEW_KINDS = ["distribution", "missingness", "relationship", "conditioned", "breakdown", "trend", "outliers"]
VIEW_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,120}\Z")


def _num(v: Any) -> Any:
    return v if is_finite(v) else None


def _or(v: Any, d: Any) -> Any:
    return d if nullish(v) else v


def _field(f: Any) -> dict[str, Any]:
    s = prop(f, "summary")
    s = s if truthy(s) and typeof(s) == "object" else None
    unit = prop(f, "unit")
    description = prop(f, "description")
    states = prop(f, "states")
    if _num(states) is not None:
        states_v = _num(states)
    elif truthy(states) and typeof(states) == "object":
        acc: Any = 0
        for b in js.values(states):
            x = js.to_number(b)
            acc = acc + (x if truthy(x) else 0)
        states_v = acc
    else:
        states_v = 0
    top = prop(f, "top")

    def top_entry(t: Any) -> dict[str, Any]:
        if isinstance(t, list):
            return {"value": to_string(t[0] if t else UNDEF), "n": _num(t[1] if len(t) > 1 else UNDEF)}
        return {"value": to_string(_or(prop(t, "value"), "")), "n": _num(prop(t, "n"))}

    return {
        "name": _str(prop(f, "name"), 200),
        "label": _str(prop(f, "label"), 200) or _str(prop(f, "name"), 200),
        "role": _str(prop(f, "role"), 20) or "dimension",
        "type": _str(prop(f, "type"), 40),
        "unit": unit if isinstance(unit, str) and unit else None,
        "description": u16slice(description, 0, 600) if isinstance(description, str) and description else None,
        "n": _num(prop(f, "n")),
        "missing": _or(_num(prop(f, "missing")), 0),
        "states": states_v,
        "distinct": _num(prop(f, "distinct")),
        "summary": {"min": _num(get(s, "min")), "max": _num(get(s, "max")), "median": _num(get(s, "median")), "q1": _num(get(s, "q1")), "q3": _num(get(s, "q3")), "mean": _num(get(s, "mean"))} if s is not None else None,
        "top": [top_entry(t) for t in top[:12]] if isinstance(top, list) else [],
        "oddities": _strs(prop(f, "oddities"), 20),
    }


def _view(v: Any) -> dict[str, Any]:
    st = prop(v, "stat")
    st = st if truthy(st) and typeof(st) == "object" else None
    args = prop(v, "show_args")
    args = args if truthy(args) and typeof(args) == "object" else {}
    vid = prop(v, "id")
    file = prop(v, "file")
    caution = prop(v, "caution")
    stat = None
    if st is not None:
        w = get(st, "without_top_rows")
        stat = {"name": _str(get(st, "name"), 80), "value": _num(get(st, "value")), "n": _num(get(st, "n")), "without_top_rows": {"dropped": _num(get(w, "dropped")), "value": _num(get(w, "value"))} if truthy(w) and typeof(w) == "object" else None}
    return {
        "id": vid if isinstance(vid, str) and VIEW_ID.match(vid) else None,
        "kind": prop(v, "kind") if includes(VIEW_KINDS, prop(v, "kind")) else "distribution",
        "title": _str(prop(v, "title"), 300),
        "what": _str(prop(v, "what"), 1000),
        "fields": _strs(prop(v, "fields"), 12),
        "form": _str(prop(v, "form"), 80),
        "file": file if isinstance(file, str) and RUN_FILE.match(file) else None,
        "n": _num(prop(v, "n")),
        "stat": stat,
        "caution": u16slice(caution, 0, 1000) if isinstance(caution, str) and caution else None,
        "show_args": js.from_entries((k, get(args, k)) for k in ("x", "y", "series") if isinstance(get(args, k), str)),
    }


_EXPLORE_SCHEMA = re.compile(r"vizier/explore/")


def normalize_explore(raw: Any) -> dict[str, Any]:
    """``vizier explore`` output, checked, with local paths dropped."""
    if not truthy(raw) or not is_plain_object(raw):
        raise JSError("the chart tool did not return a JSON object")
    schema = prop(raw, "schema")
    if isinstance(schema, str) and not _EXPLORE_SCHEMA.match(schema):
        raise JSError(f"the chart tool returned {schema}, not an exploration")
    if not isinstance(prop(raw, "fields"), list) or not isinstance(prop(raw, "views"), list):
        raise JSError("the exploration has no fields or views")
    sub = prop(raw, "subset")
    sub = sub if truthy(sub) and typeof(sub) == "object" else {}
    ce = prop(raw, "comparisons_examined")
    ce = ce if truthy(ce) and typeof(ce) == "object" else {}
    source = prop(raw, "source")
    focus, by = get(sub, "focus"), get(sub, "by")
    views = [_view(v) for v in get(raw, "views") if truthy(v) and typeof(v) == "object"]
    return {
        "mode": "explore",
        "schema": _str(schema, 80) or None,
        "vizier_version": _str(prop(raw, "vizier_version"), 40) or None,
        "source": {"name": _str(prop(source, "name"), 400), "rows": _num(prop(source, "rows")), "datapackage": prop(source, "datapackage") is True},
        "subset": {"focus": focus if isinstance(focus, str) else None, "by": by if isinstance(by, str) else None, "where": _strs(get(sub, "where"))},
        "fields": [_field(f) for f in get(raw, "fields") if truthy(f) and typeof(f) == "object"],
        "views": [v for v in views if truthy(v["id"])],
        "comparisons_examined": {"pairs": _num(get(ce, "pairs")), "breakdowns": _num(get(ce, "breakdowns"))},
        "notes": _strs(prop(raw, "notes"), 60),
    }


KIND_OF_FORM = {"scatterplot": "relationship", "strip-plot": "breakdown", "bar-chart": "breakdown", "grouped-bar": "breakdown", "stacked-bar": "breakdown", "dot-plot": "breakdown", "heatmap": "breakdown", "small-multiples": "conditioned", "histogram": "distribution", "line-chart": "trend", "stacked-area": "trend", "slope": "trend", "choropleth": "breakdown"}


def _flat(xs: list[Any]) -> list[Any]:
    out: list[Any] = []
    for x in xs:
        if isinstance(x, list):
            out.extend(x)
        else:
            out.append(x)
    return out


def explore_from_show(raw: Any, spec: Any, subset: Any = UNDEF) -> dict[str, Any]:
    """The reduced exploration from a ``show`` run: the column profile as fields, drawn options as views."""
    if subset is UNDEF:
        subset = {}
    cols = prop(prop(raw, "profile"), "columns")
    cols = cols if isinstance(cols, list) else []

    def role(c: Any) -> str:
        r, k = get(c, "role"), get(c, "kind")
        if js.strict_eq(r, "measure"):
            return "measure"
        if js.strict_eq(r, "geography"):
            return "geography"
        if js.strict_eq(r, "label"):
            return "label"
        if js.strict_eq(k, "identifier"):
            return "id"
        if js.strict_eq(k, "date") or js.strict_eq(r, "time"):
            return "time"
        return "dimension"

    fields = []
    for c in cols:
        summary = {"min": get(c, "min"), "max": get(c, "max"), "median": get(c, "median"), "mean": get(c, "mean")} if is_finite(get(c, "min")) else None
        fields.append(_field({"name": get(c, "name"), "label": get(c, "label"), "role": role(c), "type": get(c, "kind"), "unit": get(c, "unit"), "description": get(c, "description"), "n": get(c, "n"), "missing": get(c, "n_missing"), "states": get(c, "n_suppressed"), "distinct": get(c, "n_distinct"), "summary": summary, "top": get(c, "top"), "oddities": []}))
    options = get(spec, "options")
    drawn = [o for o in options if truthy(get(o, "rendered")) and truthy(get(get(o, "files"), "svg"))]
    views = []
    for o in drawn:
        variant = get(o, "variant")
        roles = get(o, "roles")
        kind = prop(KIND_OF_FORM, get(o, "form"))
        caution = " ".join(to_string(get(n, "misread")) if not nullish(get(n, "misread")) else "" for n in get(o, "notes") if not truthy(get(n, "applied")))
        views.append(
            obj(
                ("id", f"show-{to_string(get(o, 'rank'))}-{to_string(get(o, 'form'))}{('-' + to_string(variant)) if truthy(variant) else ''}"),
                ("kind", "distribution" if nullish(kind) else kind),
                ("title", to_string(get(o, "title")) + (f" ({to_string(variant)})" if truthy(variant) else "")),
                ("what", get(o, "reason")),
                ("fields", js.unique(x for x in _flat(js.values(roles)) if isinstance(x, str))),
                ("form", get(o, "form")),
                ("file", get(get(o, "files"), "svg")),
                ("n", get(get(spec, "source"), "rows")),
                ("stat", None),
                ("caution", caution or None),
                ("show_args", js.from_entries((k, get(roles, k)) for k in ("x", "y", "series") if isinstance(get(roles, k), str))),
            )
        )
    notes: list[Any] = []
    for o in options:
        ns = prop(get(o, "words"), "notes")
        ns = [] if nullish(ns) else ns
        notes.extend(ns if isinstance(ns, list) else [ns])
    where = get(subset, "where")
    return obj(
        ("mode", "reduced"),
        ("schema", None),
        ("vizier_version", get(spec, "vizier_version")),
        ("source", get(spec, "source")),
        ("subset", {"focus": _or(get(subset, "focus"), None), "by": _or(get(subset, "by"), None), "where": [f"{to_string(get(w, 'column'))}={to_string(get(w, 'value'))}" for w in _or(where, [])]}),
        ("fields", fields),
        ("views", views),
        ("comparisons_examined", {"pairs": None, "breakdowns": None}),
        ("notes", js.unique(notes)),
    )


_NEWLINE = re.compile(r"[\n\r]")


def where_args(where: Any, columns: Any) -> list[dict[str, str]]:
    """Filters as {column, value}, checked against the table. Accepts "COL=VALUE" strings too."""
    known = js.JSSet(columns)
    lst = where if isinstance(where, list) else []
    if len(lst) > 8:
        raise JSError("Use at most eight filters.")
    out = []
    for w in lst:
        if isinstance(w, str):
            eq = js.u16index(w, "=")
            column, value = u16slice(w, 0, eq), u16slice(w, eq + 1)
        else:
            c, v = prop(w, "column"), prop(w, "value")
            column, value = to_string(_or(c, "")), to_string(_or(v, ""))
        if not known.has(column):
            raise JSError(f'The table has no column "{column}" to filter on.')
        if u16len(value) > 200 or _NEWLINE.search(value):
            raise JSError("A filter value is one short line.")
        out.append({"column": column, "value": value})
    return out


def view_reference(args: Any) -> str:
    """How a view is cited in a note: table, view, subset, n and statistic. ``args`` is ``{table, view, input}``."""
    table, view = get(args, "table"), get(args, "view")
    inp = get(args, "input")
    if inp is UNDEF:
        inp = {}
    parts = [f"table {to_string(table)}"]
    if truthy(prop(view, "id")):
        parts.append(f"view {to_string(get(view, 'id'))}")

    def part(k: str, label: str) -> Any:
        v = get(inp, k)
        return f"{label}={to_string(v)}" if truthy(v) else v

    sub = [part("focus", "focus"), part("by", "by"), *[f"where {to_string(get(w, 'column'))}={to_string(get(w, 'value'))}" for w in _or(get(inp, "where"), [])], part("x", "x"), part("y", "y"), part("series", "series")]
    sub = [s for s in sub if truthy(s)]
    if sub:
        parts.append(", ".join(sub))
    n = prop(view, "n")
    if not nullish(n):
        parts.append(f"n={to_string(get(view, 'n'))}")
    stat = prop(view, "stat")
    if truthy(prop(stat, "name")):
        value = get(stat, "value")
        sn = get(stat, "n")
        parts.append(f"{to_string(get(stat, 'name'))} {to_string('—' if nullish(value) else value)}{f' (n={to_string(sn)})' if not nullish(sn) else ''}")
    return f"[seen in Visuals, Look at the data: {' · '.join(parts)}]"
