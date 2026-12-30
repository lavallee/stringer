"""Check a package using nothing but the package.

Every file against the manifest's hashes, every number that has a mechanical derivation
recomputed from the published rows, every figure re-rendered from its rows, and every reference in
the story resolved. The result is a table of what reproduced, what could only be traced, and what
did not match. It needs no flip, no pallet and no network; ``pallet verify`` is run in addition
when pallet happens to be installed.

| JavaScript     | Python          |
|----------------|-----------------|
| ``FAILING``    | ``FAILING``     |
| ``reproduce``  | ``reproduce``   |
| ``formatReport``| ``format_report``|
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any

from ..logic import js_compat as js
from ..logic.package import PACKAGE_FORMAT, agrees, cited_ids, dataset_rows, derive, figure_rows_from_csv, numbers_in_claim, prints_as, run_derivation, stated_number
from ..logic.story import ESTABLISHED
from ._js import UNDEF, P, S, loads, nn, precision, prop, truthy
from .pins import pallet_available, pallet_sync, verify_pin_files
from .svg import render_figure

__all__ = ["RESULTS", "FAILING", "reproduce", "format_report"]

RESULTS = ["reproduced", "verified", "traced", "not derivable", "warning", "MISMATCH", "HASH FAIL", "MISSING"]
FAILING = {"MISMATCH", "HASH FAIL", "MISSING"}

_ANCHOR = re.compile(r'id="([A-Z]{1,2}[0-9]+)"')
_EVIDENCE_LINK = re.compile(r'href="evidence\.html#([^"]+)"')


def _round(v: Any) -> Any:
    return precision(v, 6) if js.is_finite(v) else v


def _sum(xs: list[Any]) -> Any:
    total: Any = 0
    for x in xs:
        total = total + x if js.is_num(total) and js.is_num(x) else js.to_number(total) + js.to_number(x)
    return total


def _walk(d: str):
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if os.path.isdir(p):
            yield from _walk(p)
        else:
            yield p


def _lookup(doc: Any, path: Any) -> Any:
    v = doc
    for part in re.findall(r"[^.\[\]]+", S(path)):
        if js.nullish(v):
            return UNDEF
        v = prop(v, part)
    return v


def reproduce(dir: str, *, pallet: bool | None = None) -> dict[str, Any]:  # noqa: A002
    """``pallet`` decides whether pinned datasets are also checked with ``pallet verify`` (True when
    it is installed); the plain check of every pinned hash runs either way."""
    if pallet is None:
        pallet = pallet_available()
    dir = os.path.abspath(dir)  # noqa: A001
    rows: list[dict[str, Any]] = []

    def add(check: str, item: Any, result: str, detail: str = "") -> None:
        rows.append({"check": check, "item": item, "result": result, "detail": detail})

    def inside(rel: Any) -> str | None:
        p = os.path.abspath(os.path.join(dir, S(rel)))
        return p if p.startswith(dir + os.sep) else None

    try:
        with open(os.path.join(dir, "package.json"), "rb") as fh:
            manifest = loads(fh.read().decode("utf-8", "replace"))
    except FileNotFoundError:
        add("manifest", "package.json", "MISSING", f"no readable manifest: ENOENT: no such file or directory, open '{os.path.join(dir, 'package.json')}'")
        return _finish(rows, None)
    except Exception as e:  # noqa: BLE001
        add("manifest", "package.json", "MISSING", f"no readable manifest: {e}")
        return _finish(rows, None)
    if prop(manifest, "format") != PACKAGE_FORMAT:
        add("manifest", "package.json", "MISMATCH", f"format is {S(prop(manifest, 'format'))}, expected {PACKAGE_FORMAT}")

    # 1. Every file against the manifest.
    listed: set[str] = set()
    for f in nn(prop(manifest, "files"), []):
        path = prop(f, "path")
        listed.add(path)
        p = inside(path)
        if not p or not os.path.exists(p):
            add("file", path, "MISSING", "listed in the manifest but not present")
            continue
        with open(p, "rb") as fh:
            buf = fh.read()
        sha = hashlib.sha256(buf).hexdigest()
        want = prop(f, "sha256")
        if sha != want or not js.strict_eq(len(buf), prop(f, "bytes")):
            add("file", path, "HASH FAIL", f"expected {S(want)[:12]}… ({S(prop(f, 'bytes'))} bytes), found {sha[:12]}… ({len(buf)} bytes)")
        else:
            add("file", path, "verified", "")
    for p in _walk(dir):
        rel = os.path.relpath(p, dir).replace(os.sep, "/")
        if rel != "package.json" and rel not in listed:
            add("file", rel, "MISMATCH", "present but not listed in the manifest")

    def read(rel: Any) -> str | None:
        p = inside(rel)
        if p and os.path.exists(p):
            with open(p, "rb") as fh:
                return fh.read().decode("utf-8", "replace")
        return None

    def json(rel: Any) -> Any:
        try:
            text = read(rel)
            return None if text is None else loads(text)
        except Exception:  # noqa: BLE001
            return None

    # 2. Figures: statistics from their rows, and renderings from the same rows.
    figures = nn(prop(json("derivations/figures.json"), "figures"), [])
    rows_of: dict[Any, Any] = {}
    for f in figures:
        fid = prop(f, "figure")
        definition = json(f"figures/{S(fid)}/figure.json")
        csv = read(prop(f, "rows")) if truthy(prop(f, "rows")) else None
        stats = prop(f, "statistics")
        if not truthy(definition) or not truthy(csv):
            why = "the rows file is missing" if truthy(prop(f, "rows")) else "the figure’s rows are withheld from this package"
            for s in stats:
                add("figure statistic", f"{S(fid)} {S(prop(s, 'id'))}", "not derivable", why)
            continue
        frows = figure_rows_from_csv(definition, csv)
        rows_of[fid] = frows
        for s in stats:
            item = f"{S(fid)} {S(prop(s, 'id'))}"
            try:
                got = derive(prop(s, "op"), frows)
            except Exception as e:  # noqa: BLE001
                add("figure statistic", item, "not derivable", str(e))
                continue
            value = prop(s, "value")
            if value is None:
                same = js.nullish(got)
            else:
                same = js.is_finite(got) and abs(js.num(got) - js.to_number(value)) <= 1e-9 * max(1, abs(js.to_number(value)))
            label = S(prop(s, "label"))
            add("figure statistic", item, "reproduced" if same else "MISMATCH", f"{label} = {S(_round(got))}" if same else f"{label}: published {S(value)}, recomputed {S(got)}")
        spearman = next((prop(s, "value") for s in stats if P(s, "op", "op") == "spearman"), UNDEF)
        renders = render_figure(definition, frows, {"spearman": spearman})
        for path in nn(prop(f, "renderings"), []):
            name = S(path).split("/")[-1]
            now = renders.get(name, UNDEF)
            before = read(path)
            same = now is not UNDEF and now == before
            add("figure rendering", path, "reproduced" if same else "MISMATCH", "redrawn from rows.csv, byte for byte" if now == before else "redrawing from rows.csv gives a different picture")

    # 2b. Datasets pinned through pallet: every pinned file against the pin, and with pallet itself when installed.
    dataset_rows_of: dict[Any, Any] = {}
    for p in nn(prop(manifest, "pins"), []):
        item = f"{S(prop(p, 'dataset'))} {S(prop(p, 'release_id'))}"
        if not truthy(prop(p, "included")):
            add("dataset pin", item, "not derivable", f"the rows are not in this package: {S(nn(prop(p, 'reason'), 'not included'))}")
            continue
        base = inside(prop(p, "dir"))
        if not base:
            add("dataset pin", item, "MISSING", "the manifest names a directory outside the package")
            continue
        v = verify_pin_files(base, prop(p, "pin"), rewritten=nn(prop(p, "rewritten"), {}))
        bad = [r for r in v["rows"] if r["result"] not in ("verified", "rewritten")]
        rewrote = [r["path"] for r in v["rows"] if r["result"] == "rewritten"]
        if v["ok"]:
            n_ok = sum(1 for r in v["rows"] if r["result"] == "verified")
            extra = f"; {', '.join(rewrote)} rewritten to remove local file addresses, checked against the package manifest instead" if rewrote else ""
            add("dataset pin", item, "verified", f"{n_ok} pinned files match{extra}")
        else:
            add("dataset pin", item, "MISSING" if any(r["result"] == "MISSING" for r in bad) else "HASH FAIL", "; ".join(f"{r['path']}: {r['detail']}" for r in bad))
        if pallet and v["ok"] and not rewrote:
            r = pallet_sync(["verify", "--pin", os.path.join(base, "pin.json"), "--dir", base, "--json"])
            if r["code"] == 0:
                add("pallet verify", item, "verified", f"pallet checked {S(nn(P(r, 'json', 'checked'), 'the'))} files against the pin")
            elif r["code"] is None:
                add("pallet verify", item, "warning", f"pallet did not run: {js.trim(r['stderr']).split(chr(10))[-1]}")
            else:
                problems = P(r, "json", "problems")
                said = nn(P(r, "json", "error", "message"), "; ".join(S(x) for x in problems) if isinstance(problems, list) else UNDEF)
                add("pallet verify", item, "HASH FAIL", S(nn(said, f"pallet verify exited {S(r['code'])}")))
        elif pallet and rewrote:
            add("pallet verify", item, "not derivable", "not run: files rewritten for publication no longer carry their pinned hashes; the plain check above covers the rest")
        csv = read(f"{S(prop(p, 'dir'))}/data.csv")
        if csv is not None and v["ok"]:
            dataset_rows_of[prop(p, "dataset")] = dataset_rows(csv)["rows"]
    sources = {"figure": lambda i: rows_of.get(i), "dataset": lambda i: dataset_rows_of.get(i)}

    def available(src: dict[str, str]) -> bool:
        return (src["id"] in rows_of) if src["kind"] == "figure" else (src["id"] in dataset_rows_of)

    # 3. The piece's numbers.
    evidence = nn(json("evidence/claims.json"), {"claims": [], "sources": []})
    claim_by_id = {prop(c, "id"): c for c in nn(prop(evidence, "claims"), [])}
    numbers = nn(prop(json("derivations/numbers.json"), "numbers"), [])
    coverage = {"total": len(numbers), "reproduced": 0, "traced": 0, "notDerivable": 0, "mismatched": 0}
    for n in numbers:
        item = f"{S(prop(n, 'id'))} {S(prop(n, 'text'))}"
        trace = nn(prop(n, "trace"), [])
        digits, value, text = prop(n, "digits"), prop(n, "value"), prop(n, "text")
        done = False
        for t in [t for t in trace if prop(t, "kind") == "derivation"]:
            where = f"dataset {S(t['dataset'])}" if truthy(prop(t, "dataset")) else f"figure {S(prop(t, 'figure'))}"
            r = run_derivation(prop(t, "spec"), sources)
            if not r["source"] or not available(r["source"]):
                add("number", item, "not derivable", f"{S(prop(t, 'claim'))} names a derivation over {where}, whose rows are not in this package")
                coverage["notDerivable"] += 1
                done = True
                break
            if truthy(r["error"]):
                add("number", item, "MISMATCH", f"{S(prop(t, 'claim'))}'s derivation failed: {S(r['error'])}")
                coverage["mismatched"] += 1
                done = True
                break
            got = r["value"]
            published = stated_number(nn(prop(claim_by_id.get(prop(t, "claim"), UNDEF), "value"), prop(t, "published")))
            ok = agrees(got, published, digits) and prints_as(got, value, digits)
            left = _sum(js.values(r["excluded"]))
            if ok:
                more = f" ({S(left)} rows without a value left out)" if truthy(left) else ""
                detail = f"{S(prop(t, 'claim'))}: {S(P(t, 'spec', 'op'))} over {where} = {S(_round(got))}{more}"
            else:
                detail = f"{S(prop(t, 'claim'))}: published {S(published)} (printed {S(text)}), recomputed {S(got)}"
            add("number", item, "reproduced" if ok else "MISMATCH", detail)
            coverage["reproduced" if ok else "mismatched"] += 1
            done = True
            break
        if done:
            continue
        file = next((t for t in trace if prop(t, "kind") == "file" and js.to_number(prop(t, "matches")) <= 3), None)
        if file is not None and truthy(prop(file, "in_package")):
            v = _lookup(json(prop(file, "file")), prop(file, "path"))
            ok = js.is_finite(v) and prints_as(v, value, digits, {"magnitude": prop(file, "magnitude")})
            if ok:
                one_of = f" (one of {S(file['matches'])} matching values)" if js.to_number(prop(file, "matches")) > 1 else ""
                detail = f"found in {S(prop(file, 'source'))} at {S(prop(file, 'path'))} = {S(v)}{one_of}; no recorded derivation to recompute"
            else:
                detail = f"{S(prop(file, 'source'))} at {S(prop(file, 'path'))} no longer holds a value printing as {S(text)}"
            add("number", item, "traced" if ok else "MISMATCH", detail)
            coverage["traced" if ok else "mismatched"] += 1
            continue
        claim = next((t for t in trace if prop(t, "kind") == "claim"), None)
        if file is not None or claim is not None:
            words = []
            if file is not None:
                one_of = f" (one of {S(file['matches'])} matching values)" if js.to_number(prop(file, "matches")) > 1 else ""
                words.append(f"found in {S(prop(file, 'source'))} at {S(prop(file, 'path'))}{one_of}, which is not in this package")
            if claim is not None:
                c = claim_by_id.get(prop(claim, "claim"))
                ok = truthy(c) and any(prints_as(x["value"], value, digits) for x in numbers_in_claim(prop(c, "text")))
                if not ok:
                    add("number", item, "MISMATCH", f"{S(prop(claim, 'claim'))}'s wording no longer carries {S(text)}")
                    coverage["mismatched"] += 1
                    continue
                words.append(f"stated by {S(prop(claim, 'claim'))}")
            add("number", item, "traced", f"{'; '.join(words)}; no recorded derivation")
            coverage["traced"] += 1
            continue
        add("number", item, "not derivable", "no unique trace and no recorded derivation" if trace else "no recorded derivation, and no cited claim or held file carries it")
        coverage["notDerivable"] += 1

    # 3b. Every recorded derivation on a claim in the package, whether or not the piece prints it.
    for d in nn(prop(json("derivations/claims.json"), "derivations"), []):
        item = f"{S(prop(d, 'claim'))} {S(prop(d, 'stated'))}"
        r = run_derivation(prop(d, "spec"), sources)
        src = f"{r['source']['kind']} {r['source']['id']}" if r["source"] else S(P(d, "spec", "from"))
        if r["source"] and not available(r["source"]):
            add("claim derivation", item, "not derivable", f"over {src}, whose rows are not in this package")
            continue
        stated = stated_number(prop(d, "stated"))
        ok = not truthy(r["error"]) and agrees(r["value"], stated, prop(d, "digits"))
        left = ", ".join(f"{S(v)} {k.replace('_', ' ')}" for k, v in js.entries(r["excluded"]))
        if ok:
            detail = f"{S(P(d, 'spec', 'op'))} over {src} = {S(_round(r['value']))}{('; left out: ' + left) if left else ''}"
        elif truthy(r["error"]):
            detail = f"could not run: {S(r['error'])}"
        else:
            detail = f"states {S(prop(d, 'stated'))}, recomputed {S(r['value'])}"
        add("claim derivation", item, "reproduced" if ok else "MISMATCH", detail)

    # 4. References in the story, and the standing of every cited claim.
    story = nn(read("story.md"), "")
    evidence_html = nn(read("evidence.html"), "")
    method_html = nn(read("method.html"), "")
    known = {*claim_by_id.keys(), *(prop(s, "id") for s in nn(prop(evidence, "sources"), []))}
    anchors = set(_ANCHOR.findall(evidence_html + method_html))
    refs = cited_ids(story, lambda i: i in known or i in anchors)
    preview = P(manifest, "release", "kind") != "release"
    for i in refs:
        if i not in anchors:
            add("reference", i, "MISMATCH", "the story cites it, but no page of the package has its entry")
            continue
        c = claim_by_id.get(i)
        if not truthy(c):
            add("reference", i, "verified", "resolves to its entry")
            continue
        status = prop(c, "status")
        if js.includes(ESTABLISHED, status):
            add("reference", i, "verified", f"resolves; {S(status)}")
        else:
            add("reference", i, "warning" if preview else "MISMATCH", f"resolves, but it was {S(status)} at {'this preview' if preview else 'release'}, not established")
    index = nn(read("index.html"), "")
    for target in _EVIDENCE_LINK.findall(index):
        if target not in anchors:
            add("link", f"index.html → {target}", "MISMATCH", "the link has no target")
    return _finish(rows, manifest, coverage)


def _finish(rows: list[dict[str, Any]], manifest: Any, coverage: Any = None) -> dict[str, Any]:
    counts = {r: sum(1 for x in rows if x["result"] == r) for r in RESULTS}
    return {"ok": not any(r["result"] in FAILING for r in rows), "manifest": manifest, "rows": rows, "counts": counts, "coverage": coverage}


def format_report(result: dict[str, Any], *, all: bool = False) -> str:  # noqa: A002
    """The result as the table ``stringer reproduce`` prints. Files that verified are summarised."""
    lines = []
    m = result["manifest"]
    if m:
        lines.append(js.trim(f"Package {S(P(m, 'release', 'id'))} ({S(P(m, 'release', 'kind'))}) of notebook {S(P(m, 'notebook', 'uid'))} · {S(nn(P(m, 'piece', 'title'), ''))}"))
    files = [r for r in result["rows"] if r["check"] == "file"]
    shown = result["rows"] if all else [r for r in result["rows"] if r["check"] != "file" or r["result"] != "verified"]
    ok_files = sum(1 for r in files if r["result"] == "verified")
    lines.append(f"Files: {ok_files} of {len(files)} match the manifest{'.' if ok_files == len(files) else '; see below.'}")
    lines.append("")
    head = ["Check", "Item", "Result", "Detail"]
    tab = [[r["check"], r["item"], r["result"], r["detail"]] for r in shown]
    width = [min(34 if k == 1 else 18, max([js.u16len(head[k]), *[js.u16len(S(r[k])) for r in tab]])) for k in range(3)]

    def cut(s: Any, w: int) -> str:
        s = S(s)
        n = js.u16len(s)
        return js.u16slice(s, 0, w - 1) + "…" if n > w else s + " " * (w - n)

    lines.append("  ".join(cut(h, width[k]) if k < 3 else h for k, h in enumerate(head)))
    lines.append("  ".join("-" * w for w in width) + "  " + "-" * 30)
    for r in tab:
        lines.append("  ".join(cut(c, width[k]) if k < 3 else S(c) for k, c in enumerate(r)))
    lines.append("")
    c = result["coverage"]
    if c:
        lines.append(f"Numbers in the piece: {c['total']}. Mechanically reproduced: {c['reproduced']}. Traced to a source or claim only: {c['traced']}. Not mechanically derivable: {c['notDerivable']}. Mismatched: {c['mismatched']}.")
    rows = result["rows"]
    stats = [r for r in rows if r["check"] == "figure statistic"]
    if stats:
        drawn = [r for r in rows if r["check"] == "figure rendering"]
        lines.append(f"Figure statistics: {sum(1 for r in stats if r['result'] == 'reproduced')} of {len(stats)} reproduced from the published rows. Renderings: {sum(1 for r in drawn if r['result'] == 'reproduced')} of {len(drawn)} redrawn identically.")
    recorded = [r for r in rows if r["check"] == "claim derivation"]
    if recorded:
        lines.append(f"Recorded derivations on claims: {sum(1 for r in recorded if r['result'] == 'reproduced')} of {len(recorded)} reproduced from the data in this package.")
    pins = [r for r in rows if r["check"] == "dataset pin"]
    if pins:
        again = ", checked again with pallet" if any(r["check"] == "pallet verify" and r["result"] == "verified" for r in rows) else ""
        lines.append(f"Pinned datasets: {sum(1 for r in pins if r['result'] == 'verified')} of {len(pins)} match their pins{again}.")
    failures = [r for r in rows if r["result"] in FAILING]
    if result["ok"]:
        lines.append("Result: every check passed.")
    else:
        kinds = ", ".join(dict.fromkeys(f["result"] for f in failures))
        lines.append(f"Result: {len(failures)} failure{'' if len(failures) == 1 else 's'} ({kinds}).")
    return "\n".join(lines)
