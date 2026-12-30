"""Charts kept from "How to show this", in the package.

A kept chart is a figure like any other to the gate and the rights firewall: it draws on sources,
and its rows are published unless a person withholds them. It is not recomputed: the rendering is
the chart tool's, carried as it was kept, with the notes that say how to read it.

| JavaScript        | Python              |
|-------------------|---------------------|
| ``readKeptChart`` | ``read_kept_chart`` |
| ``writeKeptChart``| ``write_kept_chart``|
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable

from ..logic.figures import chart_notes, check_chart
from ..logic.package import infer_fields, parse_delimited, scrub
from ._js import S, loads, nn, prop, stringify, truthy

__all__ = ["read_kept_chart", "write_kept_chart"]

_FILES = ["chart.svg", "rows.csv", "table.csv", "chart.txt"]


def _text(path: str) -> str:
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", "replace")


def _rows(text: str) -> list[list[str]]:
    return [r for r in parse_delimited(text) if len(r) > 1 or truthy(r[0])]


def _dashes(s: Any) -> str:
    return S(s).replace("-", " ")


def read_kept_chart(dir: str, item: dict[str, Any]) -> dict[str, Any]:  # noqa: A002
    """A kept chart as a plan figure, or a figure with an error saying why it could not be read."""
    iid = item["id"]
    try:
        raw = loads(_text(os.path.join(dir, iid, "chart.json")))
        chart = check_chart(raw)

        def at(f: str) -> str:
            return os.path.join(dir, iid, f)

        if truthy(chart["rendering"]) and not os.path.exists(at("chart.svg")):
            raise ValueError("its chart.svg is missing")
        if not os.path.exists(at("rows.csv")):
            raise ValueError("its rows.csv is missing")
        rows = _rows(_text(at("rows.csv")))
        notes = chart_notes(chart)
        variant = f" ({S(chart['variant'])})" if truthy(chart["variant"]) else ""
        frm_title = nn(prop(chart["from"], "title"), "its table")
        method = " ".join([f'{_dashes(chart["form"])}{variant}, chosen by a person from the ranked options for "{S(frm_title)}".', *[S(n) for n in notes]])
        kept = {
            "id": iid,
            "kind": "chart",
            "title": S(nn(prop(item, "title"), chart["title"])),
            "chart": chart,
            "files": {f: at(f) for f in _FILES if os.path.exists(at(f))},
            "method": method,
            "sources": chart["sources"],
            "hashes": {},
            "metrics": [],
            "rows": [],
            "rowCount": max(0, len(rows) - 1),
            "stats": [],
        }
        # Not in the Node reader: the caveats in force when the chart was kept, only when some were
        # recorded (an empty list, like a chart kept by the first version, adds nothing).
        caveats = [c for c in raw.get("dataset_caveats") or [] if isinstance(c, dict)] if isinstance(raw, dict) and isinstance(raw.get("dataset_caveats"), list) else []
        if caveats:
            kept["dataset_caveats"] = caveats
        return kept
    except Exception as e:  # noqa: BLE001 - the Node code turns any failure into the figure's error
        msg = re.sub(r"\.\Z", "", re.sub(r"\AInvalid kept chart: ", "", _message(e), count=1), count=1)
        return {"id": iid, "kind": "chart", "title": prop(item, "title"), "error": f"This kept chart could not be read: {msg}.", "sources": [], "metrics": [], "rows": [], "stats": []}


def _message(e: BaseException) -> str:
    """The JavaScript error's message for the same failure, where it can be told."""
    if isinstance(e, FileNotFoundError):
        return f"ENOENT: no such file or directory, open '{e.filename}'"
    if isinstance(e, ValueError) and type(e).__name__ == "JSONDecodeError":
        return str(e)
    return str(e)


def write_kept_chart(f: dict[str, Any], *, put: Callable[[str, Any], str], copy: Callable[[str, str], str], include: bool) -> dict[str, Any]:
    """Write a kept chart into the package. ``put``/``copy`` are the builder's, so the manifest lists every file."""
    base = f"figures/{f['id']}"
    c = f["chart"]
    files = f["files"]
    svgs = [copy(f"{base}/chart.svg", files["chart.svg"])] if files.get("chart.svg") else []
    if files.get("chart.txt"):
        copy(f"{base}/chart.txt", files["chart.txt"])
    if files.get("table.csv"):
        copy(f"{base}/table.csv", files["table.csv"])
    rows_path = None
    if include:
        rows_path = copy(f"{base}/rows.csv", files["rows.csv"])
        allrows = _rows(_text(files["rows.csv"]))
        header, rows = (allrows[0] if allrows else []), allrows[1:]
        copy(f"data/figure-{f['id']}/rows.csv", files["rows.csv"])
        dp = {"name": f"figure-{f['id']}", "title": f"Rows of the chart “{S(f['title'])}”", "resources": [{"name": "rows", "path": "rows.csv", "format": "csv", "schema": {"fields": infer_fields(header, rows), "missingValues": [""]}}]}
        put(f"data/figure-{f['id']}/datapackage.json", stringify(dp) + "\n")
        put(f"data/figure-{f['id']}/README.md", _readme(f, len(rows)))
    words = c["words"]
    definition = {**c, "words": {**words, "notes": [scrub(n) for n in words["notes"]]}, "rows": "rows.csv" if include else None, "renderings": [p.split("/")[-1] for p in svgs]}
    if "dataset_caveats" in f:
        definition["dataset_caveats"] = f["dataset_caveats"]
    put(f"{base}/chart.json", stringify(definition) + "\n")
    put(f"{base}/README.md", _readme(f, f["rowCount"], here=True))
    return {"id": f["id"], "title": f["title"], "kind": "chart", "svgs": svgs, "rowsPath": rows_path, "include": include, "definition": definition, "figure": f, "text": c["text"], "alt": _alt(c)}


def _alt(c: dict[str, Any]) -> str:
    w = c["words"]
    parts = [w.get("title") if truthy(w.get("title")) else c["title"], w.get("subtitle"), f"A {_dashes(c['form'])}.", "The rows it draws are in the rows file."]
    return " ".join(S(p) for p in parts if truthy(p))


def _readme(f: dict[str, Any], n: int, *, here: bool = False) -> str:
    c = f["chart"]
    notes = chart_notes(c)
    honesty = []
    for x in c["notes"]:
        fix = prop(x, "fix")
        detail = prop(x, "detail")
        honesty.append(f"- {S(prop(x, 'misread'))}" + (f" {'Done: ' if truthy(prop(x, 'applied')) else 'What to do: '}{S(fix)}" if truthy(fix) else "") + (f" ({S(detail)})" if truthy(detail) else ""))
    variant = f" ({S(c['variant'])})" if truthy(c["variant"]) else ""
    serves = f", chosen to show: “{scrub(c['serves']['text'])}”" if truthy(prop(c["serves"], "text")) else ""
    supports = f" and supports {', '.join(S(x) for x in c['claims'])}" if c["claims"] else ""
    tool = f", from the options vizier {S(prop(c['tool'], 'version'))} ranked" if truthy(prop(c["tool"], "version")) else ""
    head = (
        f"# {S(f['title'])}\n\n"
        f"**What it is.** A {_dashes(c['form'])}{variant}{serves}. It was drawn from {S(n)} rows of “{scrub(nn(prop(c['from'], 'title'), 'its table'))}”{supports}. "
        f"{S(c['kept_by'])} kept it on {S(c['kept_at'])[:10]}{tool}.\n\n"
    )
    files_part = ""
    if here:
        parts = [
            "`chart.svg` is the drawing" if truthy(c["rendering"]) else "",
            "`chart.txt` is the sentence" if truthy(c["text"]) else "",
            "`table.csv` is the summary table" if truthy(c["table"]) else "",
            "`rows.csv` is the exact rows it was drawn from (unless they are withheld)",
            "`chart.json` records the form, its words and notes, and what it draws on",
        ]
        files_part = f"**Files.** {'; '.join(p for p in parts if p)}.\n\n"
    shows = f" It shows well: {scrub(c['shows'])}" if truthy(c["shows"]) else ""
    hides = f" It hides: {scrub(c['hides'])}" if truthy(c["hides"]) else ""
    read = "\n".join(f"- {scrub(x)}" for x in notes) if notes else "- Nothing recorded beyond the drawing itself."
    misread = "\n".join(honesty) if honesty else "- The chart tool raised no honesty notes for this form."
    mistakes = ("\n**Mistakes this form invites.**\n" + "\n".join(f"- {scrub(m)}" for m in c["mistakes"]) + "\n") if c["mistakes"] else ""
    ds = c["dataset"]
    dataset = f"; pinned dataset {S(prop(ds, 'id'))}, release {S(prop(ds, 'release_id'))}" if truthy(ds) else ""
    sources = ", ".join(S(s) for s in c["sources"]) if c["sources"] else "None recorded"
    return (
        head
        + files_part
        + f"**Why this form.** {scrub(c['reason'])}{shows}{hides}\n\n"
        + f"**How to read it.**\n{read}\n\n"
        + f"**What a reader could misread.**\n{misread}\n"
        + f"{mistakes}\n"
        + f"**Sources.** {sources}{dataset}.\n"
        + (_caveats(f["dataset_caveats"]) if here and "dataset_caveats" in f else "")
    )


def _caveats(caveats: list[dict[str, Any]]) -> str:
    """"Caveats in force": the known issues and prohibited uses of the pinned data the chart draws
    on, as recorded when it was kept (``logic.data.caveats_for``)."""
    lines = []
    for c in caveats:
        name = scrub(S(nn(prop(c, "title"), prop(c, "id"))))
        release = f", release {S(prop(c, 'release'))}" if truthy(prop(c, "release")) else ""
        head = f"- **{name}** ({S(prop(c, 'id'))}{release})"
        words = prop(c, "words")
        lines.append(head + (f": {scrub(S(words))}." if truthy(words) else ""))
        for i in nn(prop(c, "issues"), []) or []:
            sev = f" [{S(prop(i, 'severity'))}]" if truthy(prop(i, "severity")) else ""
            parts = [S(prop(i, "effect")) if truthy(prop(i, "effect")) else "", f"Misuse: {S(prop(i, 'misuse'))}" if truthy(prop(i, "misuse")) else "",
                     f"Instead: {S(prop(i, 'instead'))}" if truthy(prop(i, "instead")) else ""]
            detail = " ".join(scrub(p) for p in parts if p)
            lines.append(f"  - Known issue{sev}: {scrub(S(nn(prop(i, 'title'), prop(i, 'id'))))}." + (f" {detail}" if detail else ""))
        for u in nn(prop(c, "prohibited"), []) or []:
            lines.append(f"  - Prohibited use: {scrub(S(u))}")
    return "\n**Caveats in force.**\n" + "\n".join(lines) + "\n"
