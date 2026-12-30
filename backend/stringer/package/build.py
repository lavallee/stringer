"""Write a package: one static directory a stranger can read and check.

The plan comes from ``collect()``; this decides nothing about what is true, only how it is laid
out, and refuses to write a release the gate does not allow or to touch a directory that already
holds one. Files are written in the first version's order, because the RO-Crate lists them in the
order written.

| JavaScript        | Python             |
|-------------------|--------------------|
| ``BUNDLE_LIMIT``  | ``BUNDLE_LIMIT``   |
| ``Refused``       | ``Refused``        |
| ``priorReleases`` | ``prior_releases`` |
| ``buildPackage``  | ``build_package``  |
| ``numberCounts``  | ``number_counts``  |
| ``traceWords``    | ``trace_words``    |
| ``excludedWords`` | ``excluded_words`` |

"""

from __future__ import annotations

import functools
import hashlib
import os
import platform
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..logic import js_compat as js
from ..logic.package import (
    PACKAGE_FORMAT,
    TOLERANCE,
    agrees,
    figure_rows,
    figure_table,
    infer_fields,
    markdown_to_html,
    public_url,
    reader_reasons,
    scrub,
    slugify,
    to_csv,
)
from ..logic.package import escape_html as esc
from ..logic.story import ESTABLISHED, SET_ASIDE
from ._js import UNDEF, P, S, dumps, fmt, iso, js_round, loads, locale_compare, locale_number, nn, prop, stringify, truthy
from .charts import write_kept_chart
from .collect import title_of
from .html import chip, dl, link, list_, page, table, when
from .pinned import pinned_out
from .svg import render_figure
from .tables import tables_in

__all__ = ["BUNDLE_LIMIT", "STRINGER_VERSION", "Refused", "prior_releases", "build_package", "number_counts", "trace_words", "excluded_words", "explorations"]

#: Cleared source files larger than this are published as a pointer to their address.
BUNDLE_LIMIT = 32 * 1024 * 1024
CENSUS_SENTINELS = ["-111111111", "-222222222", "-333333333", "-555555555", "-666666666", "-888888888", "-999999999"]


def _stringer_version() -> str | None:
    # The repository's own version when run from a checkout, else the installed distribution's.
    try:
        import tomllib

        with open(Path(__file__).resolve().parents[3] / "pyproject.toml", "rb") as fh:
            project = tomllib.load(fh)["project"]
        if project["name"] == "stringer":
            return project["version"]
    except Exception:  # noqa: BLE001
        pass
    try:
        from importlib.metadata import version

        return version("stringer")
    except Exception:  # noqa: BLE001
        return None


STRINGER_VERSION = _stringer_version()
RUNTIME = ("python", platform.python_version())


def clock() -> datetime:
    """The build's "now". Tests replace it to build at a fixed instant."""
    return datetime.now(timezone.utc)


class Refused(Exception):
    """The package was not built; ``reasons`` says why. The workbench answers 409."""

    def __init__(self, reasons: list[str], message: str = "The package was not built.") -> None:
        super().__init__(message + "\n" + "\n".join(f"  - {r}" for r in reasons))
        self.reasons = reasons
        self.status = 409


def _read_text(path: str) -> str:
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", "replace")


def _basename(p: str, ext: str = "") -> str:
    """``path.basename``."""
    b = p.rstrip("/").rsplit("/", 1)[-1] if p.rstrip("/") else ""
    if ext and b.endswith(ext) and b != ext:
        b = b[: -len(ext)]
    return b


def prior_releases(root: str, extra: list[str] | None = None) -> list[dict[str, Any]]:
    """Releases already written for this notebook, newest last."""
    dirs = [os.path.join(root, "renders", "package"), *(extra or [])]
    out = []
    for d in dirs:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for name in names:
            try:
                m = loads(_read_text(os.path.join(d, name, "package.json")))
                if prop(m, "format") == PACKAGE_FORMAT and P(m, "release", "kind") == "release":
                    out.append({"dir": os.path.join(d, name), "manifest": m})
            except Exception:  # noqa: BLE001
                pass
    seen: set[Any] = set()
    unique = []
    for r in out:
        k = js._zkey(r["manifest"]["release"]["id"])
        if k not in seen:
            seen.add(k)
            unique.append(r)

    def seq(a: dict[str, Any], b: dict[str, Any]) -> int:
        d = js.to_number(prop(a["manifest"]["release"], "sequence")) - js.to_number(prop(b["manifest"]["release"], "sequence"))
        return 0 if d != d or d == 0 else (-1 if d < 0 else 1)

    return sorted(unique, key=functools.cmp_to_key(seq))


def _encode(content: Any) -> bytes:
    if isinstance(content, bytes):
        return content
    s = S(content)
    try:
        return s.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate is written as U+FFFD, as Node writes it
        return "".join("�" if 0xD800 <= ord(c) <= 0xDFFF else c for c in s).encode("utf-8")


def _sha(data: Any) -> str:
    return hashlib.sha256(_encode(data)).hexdigest()


def build_package(
    plan: dict[str, Any],
    *,
    out: str | None = None,
    draft: bool = False,
    actor: Any = None,
    correct: Any = None,
    previous: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the package into ``out``. ``draft`` builds a marked preview whatever the gate says;
    otherwise every block is a refusal. ``correct`` says what changed since the previous release.
    Returns ``{"out", "manifest"}``."""
    now = now or clock()
    stamp = iso(now)
    reasons: list[str] = []
    verdict = plan["verdict"]
    if not draft and not verdict["ok"]:
        raise Refused([b["text"] for b in verdict["blocks"]], "The release was refused. Fix these, or build a preview with --draft:")
    if previous:
        pdir = os.path.abspath(previous)
        prior = [{"dir": pdir, "manifest": loads(_read_text(os.path.join(pdir, "package.json")))}]
    else:
        prior = prior_releases(plan["root"], [os.path.dirname(os.path.abspath(out))] if out else [])
    last = prior[-1] if prior else None
    if not draft and last and not js.trim(S(nn(correct, ""))):
        reasons.append(f'Release {S(last["manifest"]["release"]["id"])} already exists. A new release is a correction: say what changed with --correct "<what changed>".')
    if truthy(correct) and not last:
        reasons.append("There is no earlier release to correct.")
    if reasons:
        raise Refused(reasons)

    date = stamp[:10]
    sequence = None if draft else nn(P(last, "manifest", "release", "sequence") if last else UNDEF, 0) + 1
    projection = plan["projection"]
    signoff = nn(prop(projection, "signoff"), None)
    preview_id = "preview-" + re.sub(r"\.[0-9]+Z\Z", "Z", re.sub(r"[-:]", "", stamp))
    release: dict[str, Any] = {
        "id": preview_id if draft else f"r{S(sequence)}-{date}",
        "kind": "preview" if draft else "release",
        "sequence": sequence,
        "date": date,
        "built_at": stamp,
        "by": nn(actor, None),
        "previous": nn(P(last, "manifest", "release", "id"), None) if last else None,
        "signoff": signoff,
        "unsigned": not truthy(prop(projection, "signoff")),
        "refused_because": [b["text"] for b in verdict["blocks"]] if draft else [],
    }
    out = os.path.abspath(out) if out else os.path.join(plan["root"], "renders", "package", release["id"])
    if os.path.exists(out) and os.listdir(out):
        raise Refused([f"{out} is not empty. A package is never rewritten in place; name a new directory."])
    release["banner"] = "Preview: not a release." if draft else ("Unsigned draft: no editor signed off this piece." if release["unsigned"] else None)

    os.makedirs(out, exist_ok=True)
    files: list[str] = []

    def put(rel: str, content: Any) -> str:
        path = os.path.join(out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(_encode(content))
        files.append(rel)
        return rel

    def copy(rel: str, frm: str) -> str:
        path = os.path.join(out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copyfile(frm, path)
        files.append(rel)
        return rel

    snap = plan["snap"]
    included_sources = {s["id"] for s in plan["sources"]}
    included_claims = {c["id"] for c in plan["claims"]}
    questions = {q["id"] for q in snap["questions"]}
    decisions = {d["id"] for d in snap["decisions"]}

    def href_for(depth: int) -> Callable[[Any], Any]:
        up = "../" * depth

        def href(i: Any) -> Any:
            if i in included_claims or i in included_sources:
                return f"{up}evidence.html#{S(i)}"
            if i in questions or i in decisions:
                return f"{up}method.html#{S(i)}"
            return None

        return href

    # ---- sources: bytes in, or a pointer and the reason ------------------------------------------
    published: dict[str, dict[str, Any]] = {}
    for s in plan["sources"]:
        r = s["rights"]
        if truthy(r["publish"]) and truthy(s["heldPath"]):
            if s["heldBytes"] <= BUNDLE_LIMIT:
                published[s["id"]] = {"path": copy(f"sources/{S(s['id'])}/{_basename(s['heldPath'])}", s["heldPath"])}
            else:
                published[s["id"]] = {"path": None, "reason": f"cleared, but {S(js_round(s['heldBytes'] / 1e6))} MB is too large to bundle; fetch it from its address and check the hash"}
        else:
            published[s["id"]] = {"path": None, "reason": "cleared, but the notebook holds no copy" if truthy(r["publish"]) else r["reason"]}

    # ---- figures -------------------------------------------------------------------------------
    figure_out: list[dict[str, Any]] = []
    for f in plan["figures"]:
        if truthy(f.get("error")):
            figure_out.append({"id": f["id"], "title": prop(f, "title"), "error": f["error"], "svgs": []})
            continue
        include = figure_rows(plan["rights"], f["id"])
        if f.get("kind") == "chart":
            figure_out.append(write_kept_chart(f, put=put, copy=copy, include=include))
            continue
        base = f"figures/{f['id']}"
        spearman = next((s["value"] for s in f["stats"] if P(s, "op", "op") == "spearman"), UNDEF)
        svgs = [put(f"{base}/{name}", svg) for name, svg in render_figure(f, f["rows"], {"spearman": spearman}).items()]
        definition = {
            "id": f["id"], "title": f["title"], "geography": f["geography"], "regionLabel": f["regionLabel"], "width": f["width"], "height": f["height"],
            "metrics": f["metrics"], "method": scrub(f["method"]), "sources": f["sources"], "hashes": f["hashes"], "rows": "rows.csv" if include else None,
            "renderings": [_basename(p) for p in svgs],
        }
        put(f"{base}/figure.json", stringify(definition) + "\n")
        rows_path = None
        if include:
            t = figure_table(f, f["rows"])
            csv = to_csv(t["header"], t["rows"])
            rows_path = put(f"{base}/rows.csv", csv)
            put(f"data/figure-{f['id']}/rows.csv", csv)
            put(f"data/figure-{f['id']}/datapackage.json", stringify(_figure_datapackage(f, csv)) + "\n")
            put(f"data/figure-{f['id']}/README.md", _figure_readme(f, plan))
        figure_out.append({"id": f["id"], "title": f["title"], "svgs": svgs, "rowsPath": rows_path, "include": include, "definition": definition, "figure": f})

    # ---- datasets ------------------------------------------------------------------------------
    dataset_out: list[dict[str, Any]] = []
    for s in plan["datasets"]:
        d = f"data/{S(s['id'])}"
        tables = tables_in(s["heldPath"])
        dictionary = _dictionary_from(tables)
        resources: list[dict[str, Any]] = []
        cleared = s["rights"]["publish"]
        for t in tables:
            if re.search("dictionary", t["name"], re.I) and dictionary and len(tables) > 1 and not truthy(cleared):
                continue
            name = re.sub(r"-+", "-", slugify(t["name"])) or "table"
            missing = ["", *[v for v in CENSUS_SENTINELS if any(v in r for r in t["rows"])]]
            fields = []
            for fd in infer_fields(t["header"], t["rows"], missing):
                desc = prop(dictionary, fd["name"]) if dictionary else UNDEF
                fields.append({**fd, "description": desc} if truthy(desc) else fd)
            resource: dict[str, Any] = {
                "name": name, "title": nn(t.get("entry"), t["name"]), "format": "csv", "mediatype": "text/csv", "encoding": "utf-8",
                "schema": {"fields": fields, "missingValues": missing}, "stringer:rows": len(t["rows"]),
            }
            if truthy(cleared):
                csv = to_csv(t["header"], t["rows"])
                rel = put(f"{d}/{name}.csv", csv)
                resource.update({"path": _basename(rel), "bytes": len(_encode(csv)), "hash": f"sha256:{_sha(csv)}"})
            else:
                url = public_url(prop(s, "url"))
                resource.update({"path": nn(url, f"{name}.csv"), "stringer:included": False, "stringer:reason": s["rights"]["reason"]})
            resources.append({"resource": resource, "sentinels": missing[1:]})
        if not resources:
            continue
        url = public_url(prop(s, "url"))
        pkg: dict[str, Any] = {
            "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
            "name": slugify(f"{S(s['id'])}-{S(prop(s, 'title'))}"),
            "title": scrub(prop(s, "title")),
            "description": scrub(nn(prop(s, "description"), "")),
        }
        if truthy(cleared) and truthy(prop(s["rights"], "licence")):
            pkg["licenses"] = [{"title": s["rights"]["licence"]}]
        pkg["sources"] = [{"title": scrub(prop(s, "title")), **({"path": url} if truthy(url) else {})}]
        pkg["resources"] = [r["resource"] for r in resources]
        pkg["stringer:source"] = s["id"]
        pkg["stringer:held_sha256"] = s["heldSha"]
        pkg["stringer:included"] = cleared
        put(f"{d}/datapackage.json", stringify(pkg) + "\n")
        put(f"{d}/README.md", _dataset_readme(s, resources, plan, cleared))
        dataset_out.append({"id": s["id"], "dir": d, "title": prop(s, "title"), "cleared": cleared, "resources": [r["resource"] for r in resources]})

    # ---- datasets pinned through pallet ----------------------------------------------------------
    pins_out = pinned_out(plan, put=put, copy=copy)

    # ---- evidence ------------------------------------------------------------------------------
    evidence = _evidence_record(plan, published)
    put("evidence/claims.json", stringify(evidence) + "\n")

    # ---- derivations ---------------------------------------------------------------------------
    numbers = []
    for n in plan["numbers"]:
        trace = []
        for t in n["trace"]:
            if t["kind"] == "file":
                pub = published.get(t["source"])
                trace.append({**t, "in_package": truthy(prop(pub, "path")), "file": nn(prop(pub, "path"), None)})
            else:
                trace.append(t)
        numbers.append({"id": n["id"], "text": n["text"], "value": n["value"], "digits": n["digits"], "context": scrub(n["context"]), "refs": n["refs"], "claims": n["claims"], "status": n["status"], "trace": trace})
    tolerance = f"printed precision ± {S(TOLERANCE)}"
    put("derivations/numbers.json", stringify({"tolerance": tolerance, "numbers": numbers}) + "\n")
    figure_stats = [
        {"figure": f["id"], "rows": f["rowsPath"], "renderings": f["svgs"], "method": scrub(f["figure"]["method"]), "statistics": f["figure"]["stats"]}
        for f in figure_out
        if not truthy(f.get("error")) and f.get("kind") != "chart"
    ]
    put("derivations/figures.json", stringify({"tolerance": tolerance, "figures": figure_stats}) + "\n")
    claim_derivations = [
        {"claim": d["claim"], "stated": d["statedText"], "digits": d["digits"], "spec": d["spec"], "recomputed": d["recomputed"], "rows": d["rows"], "used": d["used"], "excluded": d["excluded"], "error": d["error"], "agrees": d["agrees"]}
        for d in nn(plan.get("claimDerivations"), [])
    ]
    if claim_derivations:
        put("derivations/claims.json", stringify({"tolerance": f"stated precision ± {S(TOLERANCE)}", "derivations": claim_derivations}) + "\n")
    ledger = _ledger_rows(plan)
    put("derivations/ledger.jsonl", "\n".join(dumps(r) for r in ledger) + ("\n" if ledger else ""))

    # ---- corrections ---------------------------------------------------------------------------
    corrections = list(_read_corrections(last["dir"]) if last else [])
    if truthy(correct):
        row: dict[str, Any] = {"release": release["id"], "previous": nn(P(last, "manifest", "release", "id"), None) if last else None, "at": stamp, "by": nn(actor, None), "what": js.trim(S(correct))}
        if draft:
            row["preview"] = True
        corrections.append(row)
    put("corrections.jsonl", "\n".join(dumps(c) for c in corrections) + ("\n" if corrections else ""))

    # ---- pages ---------------------------------------------------------------------------------
    story = scrub(plan["piece"]["text"])
    put("story.md", story)
    banners: list[dict[str, Any]] = []
    if draft:
        if verdict["blocks"]:
            html = f"It is shared for review. It could not be released yet because:{list_([esc(x) for x in reader_reasons(verdict['blocks'])])}"
        else:
            html = "It passes the release checks, but nobody has released it."
        banners.append({"stop": True, "title": "Preview: this is not a release", "html": html})
    if release["unsigned"]:
        banners.append({"title": "Unsigned draft", "text": "No editor has signed off this piece. Treat it as a draft."})
    ctx = {"plan": plan, "release": release, "banners": banners, "hrefFor": href_for, "published": published, "figureOut": figure_out, "datasetOut": dataset_out, "pinsOut": pins_out, "numbers": numbers, "corrections": corrections, "evidence": evidence, "story": story}
    put("index.html", _index_page(ctx))
    put("evidence.html", _evidence_page(ctx))
    put("data.html", _data_page(ctx))
    put("derivations.html", _derivations_page(ctx))
    put("method.html", _method_page(ctx))

    # ---- manifest ------------------------------------------------------------------------------
    rights: dict[str, Any] = {}
    for s in plan["sources"]:
        r = s["rights"]
        rights[s["id"]] = {
            "decision": ("redistribute" if truthy(r["publish"]) else "do-not-redistribute") if truthy(r["decided"]) else "undecided",
            "published": published[s["id"]]["path"],
            "reason": nn(published[s["id"]].get("reason"), None),
            "licence": nn(prop(r, "licence"), None),
            "basis": nn(prop(r, "basis"), None),
            "by": nn(prop(r, "by"), None),
            "at": nn(prop(r, "at"), None),
        }
    rights = js.obj_order(rights)
    counts = number_counts(numbers)
    nbk = snap["notebook"]
    describe: dict[str, Any] = {
        "format": PACKAGE_FORMAT,
        "release": release,
        "notebook": {"uid": nn(prop(nbk, "uid"), nn(prop(plan["nb"], "uid"), None)), "slug": prop(nbk, "slug"), "title": prop(nbk, "title"), "kind": prop(nbk, "kind")},
        "piece": {"kind": plan["piece"]["kind"], "path": plan["piece"]["path"], "version": plan["piece"]["version"], "projection": nn(prop(projection, "id"), None), "title": title_of(plan)},
        "tools": {"flip": plan["flipVersion"], "stringer": STRINGER_VERSION, RUNTIME[0]: RUNTIME[1]},
        "tolerance": tolerance,
        "counts": {"claims": len(plan["claims"]), "sources": len(plan["sources"]), "datasets": len(dataset_out) + len(pins_out), "figures": len(figure_out), "numbers": counts, "left_out": plan["leftOut"]},
        "rights": rights,
    }
    if pins_out:
        describe["pins"] = [{k: v for k, v in p.items() if k != "caveats"} for p in pins_out]
    describe["warnings"] = [w["text"] for w in verdict["warnings"]]
    crate_files = [_file_entry(out, p) for p in files]
    put("ro-crate-metadata.json", stringify(_ro_crate(describe, crate_files)) + "\n")
    entries = sorted((_file_entry(out, p) for p in files), key=functools.cmp_to_key(lambda a, b: locale_compare(a["path"], b["path"])))
    manifest = {**describe, "files": entries}
    with open(os.path.join(out, "package.json"), "wb") as fh:
        fh.write(_encode(stringify(manifest) + "\n"))
    return {"out": out, "manifest": manifest}


def _file_entry(out: str, rel: str) -> dict[str, Any]:
    with open(os.path.join(out, rel), "rb") as fh:
        buf = fh.read()
    return {"path": rel, "sha256": hashlib.sha256(buf).hexdigest(), "bytes": len(buf)}


def _read_corrections(d: str) -> list[Any]:
    try:
        return [loads(line) for line in _read_text(os.path.join(d, "corrections.jsonl")).split("\n") if line]
    except Exception:  # noqa: BLE001
        return []


_COUNT_KEY = {"derivation": "reproduced", "file": "traced_to_file", "claim": "traced_to_claim", "ambiguous": "ambiguous", "none": "untraced"}


def number_counts(numbers: list[dict[str, Any]]) -> dict[str, int]:
    c = {"total": len(numbers), "reproduced": 0, "traced_to_file": 0, "traced_to_claim": 0, "ambiguous": 0, "untraced": 0}
    for n in numbers:
        c[_COUNT_KEY[n["status"]]] += 1
    return c


# ---- records ----------------------------------------------------------------------------------


def _decision(r: dict[str, Any]) -> str:
    return ("redistribute" if truthy(r["publish"]) else "do-not-redistribute") if truthy(r["decided"]) else "undecided"


def _evidence_record(plan: dict[str, Any], published: dict[str, Any]) -> dict[str, Any]:
    cited = plan["piece"]["cited"]
    claims = []
    for c in plan["claims"]:
        citations = prop(c, "citations")
        if truthy(prop(citations, "length")):
            srcs = [{"id": prop(x, "ref"), "role": prop(x, "role")} for x in citations]
        else:
            srcs = [{"id": i, "role": "evidence"} for i in nn(prop(c, "sources"), [])]
        srcs += [{"id": i, "role": "about"} for i in nn(prop(c, "about"), [])]
        verified = []
        for v in nn(prop(c, "verified"), []):
            note = scrub(nn(prop(v, "note"), nn(prop(v, "method"), "")))
            verified.append({"by": nn(prop(v, "by"), nn(prop(v, "actor"), None)), "at": nn(prop(v, "at"), nn(prop(v, "ts"), None)), "note": note or None})
        claims.append(
            {
                "id": c["id"],
                "text": scrub(prop(c, "text")),
                "status": prop(c, "status"),
                "established": js.includes(ESTABLISHED, prop(c, "status")),
                "cited_by_piece": c["id"] in cited,
                "load_bearing": truthy(prop(c, "load_bearing")),
                "value": nn(prop(c, "value"), None),
                "unit": nn(prop(c, "unit"), None),
                "notes": scrub(c["notes"]) if truthy(prop(c, "notes")) else None,
                "sources": srcs,
                "derives_from": nn(prop(c, "derives_from"), []),
                "corroboration": nn(prop(c, "corroboration"), None),
                "verified": verified,
                "tests": len(nn(prop(c, "tests"), [])),
                "asserted_by": nn(prop(c, "by"), None),
                "asserted_at": nn(prop(c, "at"), None),
            }
        )
    sources = []
    for s in plan["sources"]:
        url = public_url(prop(s, "url"))
        support = prop(s, "support")
        custody = prop(s, "custody")
        r = s["rights"]
        sources.append(
            {
                "id": s["id"],
                "title": scrub(prop(s, "title")),
                "description": scrub(s["description"]) if truthy(prop(s, "description")) else None,
                "kind": nn(prop(s, "kind"), None),
                "url": url,
                "local_file": scrub(s["url"]) if (not truthy(url) and truthy(prop(s, "url"))) else None,
                "grade": prop(s, "grade"),
                "judgment": {
                    "grade_reason": scrub(s["grade_reason"]) if truthy(prop(s, "grade_reason")) else None,
                    "independence": nn(prop(s, "independence"), None),
                    "basis": nn(prop(support, "basis"), None),
                    "method": scrub(support["method"]) if truthy(prop(support, "method")) else None,
                    "vintage": nn(prop(support, "vintage"), None),
                    "freshness": nn(prop(s, "freshness"), None),
                    "notes": scrub(s["notes"]) if truthy(prop(s, "notes")) else None,
                },
                "retrieved": nn(prop(custody, "ts"), nn(prop(s, "at"), None)),
                "sha256": nn(prop(custody, "sha256"), nn(s["heldSha"], None)),
                "bytes": nn(prop(custody, "bytes"), nn(s["heldBytes"], None)),
                "mime": nn(prop(custody, "mime"), None),
                "capture": {"strategy": nn(prop(custody, "strategy"), None), "status": nn(prop(custody, "status"), None), "fidelity": nn(prop(s, "capture_fidelity"), None)},
                "held_copy_matches": s["custodyOk"],
                "rights": {"decision": _decision(r), "licence": nn(prop(r, "licence"), None), "basis": nn(prop(r, "basis"), None), "by": nn(prop(r, "by"), None), "at": nn(prop(r, "at"), None)},
                "published": published[s["id"]]["path"],
                "pointer_reason": nn(published[s["id"]].get("reason"), None),
                "cited_directly": s["id"] in cited,
                "claims": [c["id"] for c in plan["claims"] if s["id"] in nn(prop(c, "sources"), []) or s["id"] in nn(prop(c, "about"), [])],
                "figures": [f["id"] for f in plan["figures"] if s["id"] in f["sources"]],
            }
        )
    left = plan["leftOut"]
    return {"claims": claims, "sources": sources, "left_out": {"claims": left["claims"], "sources": left["sources"], "note": "The notebook holds more than the piece relies on. Only the claims the piece cites, what they derive from, and the sources under them are listed here."}}


def _ledger_rows(plan: dict[str, Any]) -> list[dict[str, Any]]:
    ids = {s["id"] for s in plan["sources"]}
    rows: list[Any] = []
    try:
        rows = [loads(line) for line in _read_text(os.path.join(plan["root"], "derived", "_derivations.jsonl")).split("\n") if line]
    except Exception:  # noqa: BLE001
        pass
    out = []
    for r in rows:
        if prop(r, "source_id") not in ids:
            continue
        tool = prop(r, "tool")
        if truthy(tool) and "/" not in S(tool):
            tool_out = tool
        elif truthy(tool):
            tool_out = _basename(S(tool))
        else:
            tool_out = None
        out.append(
            {
                "ts": prop(r, "ts"),
                "source": prop(r, "source_id"),
                "kind": prop(r, "kind"),
                "method": nn(prop(r, "method"), None),
                "tool": tool_out,
                "tool_version": nn(prop(r, "tool_version"), None),
                "cmd": scrub(r["cmd"]) if truthy(prop(r, "cmd")) else None,
                "inputs": [{"path": prop(i, "path"), "sha256": prop(i, "sha256")} for i in nn(prop(r, "inputs"), [])],
                "outputs": [{"path": prop(o, "path"), "sha256": prop(o, "sha256")} for o in nn(prop(r, "outputs"), [])],
                "by": nn(prop(r, "actor"), None),
            }
        )
    return out


_DICT = re.compile("dictionary|codebook|metadata", re.I)
_DICT_NAME = re.compile(r"(variable|field|column|name|variable name|field name)")
_DICT_DESC = re.compile("description|label|definition")


def _dictionary_from(tables: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Field descriptions from a data dictionary shipped beside a table (a common zip layout)."""
    d = next((t for t in tables if _DICT.search(t["name"])), None)
    if not d:
        return None
    lower = [h.lower() for h in d["header"]]
    name = next((i for i, h in enumerate(lower) if _DICT_NAME.match(h)), -1)
    desc = next((i for i, h in enumerate(lower) if _DICT_DESC.search(h)), -1)
    if name < 0 or desc < 0:
        return None
    pairs = []
    for r in d["rows"]:
        nv = r[name] if name < len(r) else UNDEF
        if not truthy(nv):
            continue
        dv = r[desc] if desc < len(r) else UNDEF
        pairs.append((js.trim(nv), js.trim(scrub(dv))))
    return js.from_entries(pairs)


def _figure_datapackage(f: dict[str, Any], csv: str) -> dict[str, Any]:
    fields = [
        {"name": "id", "type": "string", "description": f"Area identifier ({S(f['geography'])})"},
        {"name": "label", "type": "string", "description": "Place label shown on the figure"},
        {"name": "region", "type": "string", "description": f["regionLabel"]},
        *[{"name": prop(m, "id"), "type": "number", "description": f"{S(prop(m, 'label'))} ({S(prop(m, 'period'))})", "unit": prop(m, "unit"), "stringer:digits": prop(m, "digits")} for m in f["metrics"]],
        {"name": "detail", "type": "string", "description": "Notes on the area recorded with the figure"},
        {"name": "path", "type": "string", "description": f"SVG path of the area, projected into a {S(f['width'])} × {S(f['height'])} frame; empty for non-geographic figures"},
    ]
    return {
        "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
        "name": f"figure-{f['id']}",
        "title": f["title"],
        "description": scrub(f["method"]),
        "sources": [{"title": i} for i in f["sources"]],
        "resources": [{"name": "rows", "path": "rows.csv", "format": "csv", "mediatype": "text/csv", "encoding": "utf-8", "bytes": len(_encode(csv)), "hash": f"sha256:{_sha(csv)}", "schema": {"fields": fields, "missingValues": [""], "primaryKey": ["id"]}}],
    }


def _figure_readme(f: dict[str, Any], plan: dict[str, Any]) -> str:
    src = []
    for i in f["sources"]:
        s = next((x for x in plan["sources"] if x["id"] == i), None)
        extra = f" (grade {S(prop(s, 'grade'))}; {'published in this package' if truthy(s['rights']['publish']) else S(s['rights']['reason'])})" if s else ""
        src.append(f"- {S(i)}: {scrub(prop(s, 'title')) if s else 'not in this package'}{extra}")
    method = scrub(f["method"]).replace("\n", "\n> ")
    geography = f["geography"] if truthy(f["geography"]) else "the figure"
    metrics = "\n".join(f"| `{S(prop(m, 'id'))}` | {S(prop(m, 'label'))} | {S(prop(m, 'unit'))} | {S(prop(m, 'period'))} |" for m in f["metrics"])
    return (
        f"# {S(f['title'])}: the rows the figure draws\n\n"
        f'**What it is.** One row per area of {S(geography)}, exactly as the figure "{S(f["title"])}" draws it. {len(f["rows"])} rows.\n\n'
        "**Where it came from.** The notebook's analysis built these rows from the sources below. The figure records how:\n\n"
        f"> {method}\n\n"
        f"{chr(10).join(src)}\n\n"
        "**How to read it.** `rows.csv` has one column per measure:\n\n"
        "| Column | Measure | Unit | Period |\n"
        "|---|---|---|---|\n"
        f"{metrics}\n\n"
        "An empty cell means the area has no value; it is not a zero. `path` is the area's outline as drawn, in the figure's own projected coordinates.\n\n"
        "**Known issues.** Whatever the method note above says limits the figure limits these rows. The values are the notebook's derived estimates, not a copy of any source.\n\n"
        "**Licence and rights.** These rows are derived values. The rights in their sources are listed above; the package does not state a licence for the derived rows unless the notebook records one.\n"
    )


def _md_cell(v: Any) -> str:
    return S(v).replace("|", "\\|")


def _dataset_readme(s: dict[str, Any], resources: list[dict[str, Any]], plan: dict[str, Any], cleared: Any) -> str:
    url = public_url(prop(s, "url"))
    claims = [c for c in plan["claims"] if s["id"] in nn(prop(c, "sources"), [])]
    issues_raw = [
        truthy(prop(s, "notes")) and scrub(s["notes"]),
        truthy(prop(s, "grade_reason")) and f"Grade {S(prop(s, 'grade'))}: {scrub(s['grade_reason'])}",
        *[f"{S(c['id'])} notes: {scrub(c['notes'])}" for c in claims if truthy(prop(c, "notes"))],
        *[
            f"`{S(r['resource']['name'])}` uses {', '.join(r['sentinels'])} as markers for values the publisher did not estimate. They are listed as missing values; do not read them as numbers."
            for r in resources
            if r["sentinels"]
        ],
    ]
    issues = [x for x in issues_raw if truthy(x)]
    custody = prop(s, "custody")
    where = f"<{S(url)}>" if truthy(url) else "A file the notebook holds; its original location is not published."
    retrieved = S(nn(prop(custody, "ts"), nn(prop(s, "at"), "on an unrecorded date")))
    sha = S(nn(prop(custody, "sha256"), nn(s["heldSha"], "unknown")))
    size = f" ({S(custody['bytes'])} bytes)" if truthy(prop(custody, "bytes")) else ""
    method = f" Method: {scrub(P(s, 'support', 'method'))}." if truthy(P(s, "support", "method")) else ""
    if truthy(cleared):
        here = f"The table{'s are' if len(resources) > 1 else ' is'} written here as CSV, converted from the held copy without changing a value."
    else:
        here = f"The data is not included: {S(s['rights']['reason'])}. Fetch it from its address and check it against the hash above. The column list below is what the held copy contains."
    blocks = []
    for item in resources:
        r = item["resource"]
        missing = ", ".join("empty cell" if v == "" else f"`{v}`" for v in r["schema"]["missingValues"])
        fields = r["schema"]["fields"]
        lines = "\n".join(f"| `{_md_cell(fd['name'])}` | {S(fd['type'])} | {_md_cell(nn(fd.get('description', UNDEF), '')).replace(chr(10), ' ')} |" for fd in fields[:400])
        more = f"\n\n…and {len(fields) - 400} more columns, listed in datapackage.json." if len(fields) > 400 else ""
        blocks.append(f"### {S(r['title'])}\n\n{S(r['stringer:rows'])} rows. Missing-value markers: {missing}.\n\n| Column | Type | Description |\n|---|---|---|\n{lines}{more}")
    known = "\n".join(f"- {S(i)}" for i in issues) if issues else "- None recorded in the notebook. That is not the same as none existing."
    r = s["rights"]
    if truthy(cleared):
        licence = f"{S(nn(prop(r, 'licence'), 'No licence named'))}. {S(nn(prop(r, 'basis'), ''))} Decided by {S(prop(r, 'by'))} on {S(prop(r, 'at'))[:10]}."
    elif truthy(r["decided"]):
        licence = "A person decided it may not be redistributed" + (f": {S(r['basis'])}" if truthy(prop(r, "basis")) else ".")
    else:
        licence = "Redistribution has not been cleared, so only this description and a pointer are published."
    return (
        f"# {scrub(prop(s, 'title'))} ({S(s['id'])})\n\n"
        f"**What it is.** {scrub(nn(prop(s, 'description'), '')) or 'A dataset the piece relies on.'}\n\n"
        f"**Where it came from.** {where} Retrieved {retrieved}. The held copy has SHA-256 `{sha}`{size}.{method}\n\n"
        f"**{'In this package' if truthy(cleared) else 'Not in this package'}.** {here}\n\n"
        + "**How to read it.**\n\n"
        + "\n\n".join(blocks)
        + "\n\n"
        + "**Known issues.**\n\n"
        + f"{known}\n\n"
        + f"**Licence and rights.** {licence}\n"
    )


_MIME = {"html": "text/html", "md": "text/markdown", "json": "application/json", "jsonl": "application/x-ndjson", "csv": "text/csv", "svg": "image/svg+xml", "pdf": "application/pdf", "zip": "application/zip", "txt": "text/plain"}


def _mime(p: str) -> str:
    return _MIME.get(p.split(".")[-1], "application/octet-stream")


def _ro_crate(m: dict[str, Any], files: list[dict[str, Any]]) -> dict[str, Any]:
    rel = m["release"]
    kind = "Preview, not a release." if rel["kind"] == "preview" else f"Release {S(rel['id'])}."
    return {
        "@context": "https://w3id.org/ro/crate/1.1/context",
        "@graph": [
            {"@id": "ro-crate-metadata.json", "@type": "CreativeWork", "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"}, "about": {"@id": "./"}},
            {
                "@id": "./",
                "@type": "Dataset",
                "name": m["piece"]["title"],
                "description": f"A reported piece, the evidence and data it rests on, and how to check it. {kind}",
                "datePublished": rel["date"],
                "identifier": f"{S(m['notebook']['uid'])}/{S(rel['id'])}",
                "version": rel["id"],
                "hasPart": [*[{"@id": f["path"]} for f in files], {"@id": "package.json"}],
            },
            *[{"@id": f["path"], "@type": "File", "contentSize": S(f["bytes"]), "sha256": f["sha256"], "encodingFormat": _mime(f["path"])} for f in files],
            {"@id": "package.json", "@type": "File", "name": "Manifest: every file with its SHA-256", "encodingFormat": "application/json"},
        ],
    }


# ---- explorations (the counts the method page reads) --------


def explorations(root: str) -> dict[str, Any]:
    """The exploration log and its counts: rows, distinct views looked at, tables, notes and questions made."""
    rows: list[Any] = []
    path = os.path.join(root, "story", "explorations.jsonl")
    if os.path.exists(path):
        for line in _read_text(path).split("\n"):
            if not line:
                continue
            try:
                rows.append(loads(line))
            except ValueError:
                pass  # a torn last line from an interrupted write is skipped, not fatal
    views = js.JSSet(f"{S(prop(r, 'key'))}:{S(P(r, 'view', 'id'))}" for r in rows if truthy(P(r, "view", "id")))
    return {
        "rows": rows,
        "counts": {
            "rows": len(rows),
            "views": len(views),
            "tables": len(js.JSSet(prop(r, "table") for r in rows)),
            "noted": sum(1 for r in rows if prop(r, "event") == "noted"),
            "questions": sum(1 for r in rows if prop(r, "event") == "question"),
        },
    }


# ---- pages ------------------------------------------------------------------------------------

_H1_BLOCK = re.compile(js.BOL_M + "#" + js.S + "+(" + js.DOT + "+)\n?")


def _plural(n: int, one: str = "", many: str = "s") -> str:
    return one if n == 1 else many


def _story_body(ctx: dict[str, Any]) -> str:
    md = ctx["story"]
    m = _H1_BLOCK.search(md)
    if m and not js.trim(md[: m.start()]):
        md = md[m.end() :]
    return markdown_to_html(md, {"link": ctx["hrefFor"](0)})


def _alt_of(f: dict[str, Any], path: str) -> Any:
    if f.get("kind") == "chart":
        return f["alt"]
    name = _basename(path, ".svg")
    fig = f["figure"]
    m = next((x for x in fig["metrics"] if f"map-{S(prop(x, 'id'))}" == name), None)
    if m:
        return f"Map of {S(prop(m, 'label'))} ({S(prop(m, 'unit'))}, {S(prop(m, 'period'))}) across {S(fig['geography'])}, shaded in five equal-count groups. The values are in the rows file."
    m1 = fig["metrics"][1] if len(fig["metrics"]) > 1 else UNDEF
    m0 = fig["metrics"][0] if fig["metrics"] else UNDEF
    return f"Scatterplot of {S(prop(m1, 'label'))} against {S(prop(m0, 'label'))}, one dot per area. The values are in the rows file."


def _ref_link(href: Callable[[Any], Any], i: Any) -> str:
    h = href(i)
    return f'<a class="ref" href="{S(h)}">{esc(i)}</a>' if truthy(h) else esc(i)


def _index_page(ctx: dict[str, Any]) -> str:
    plan, release, figure_out, numbers, corrections = ctx["plan"], ctx["release"], ctx["figureOut"], ctx["numbers"], ctx["corrections"]
    title = title_of(plan)
    c = number_counts(numbers)
    stats_reproducible = sum(len(f["figure"]["stats"]) for f in figure_out if truthy(f.get("rowsPath")))
    so = P(plan, "projection", "signoff")
    signed = f"Signed off by {esc(prop(so, 'by'))} on {when(prop(so, 'at'))}." if truthy(so) else "Not signed off."
    href0 = ctx["hrefFor"](0)
    parts = []
    for f in figure_out:
        if truthy(f.get("error")):
            parts.append(f'<p class="meta">Figure {esc(f["id"])} could not be drawn: {esc(f["error"])}</p>')
            continue

        def img(p: str, f: dict[str, Any] = f) -> str:
            return f'<figure><img src="{esc(p)}" alt="{esc(_alt_of(f, p))}"></figure>'

        maps = [p for p in f["svgs"] if _basename(p).startswith("map-")]
        pictures = (f'<div class="grid">{"".join(img(p) for p in maps)}</div>' if maps else "") + "".join(img(p) for p in f["svgs"] if p not in maps)
        quote = f"<blockquote>{esc(f['text'])}</blockquote>" if truthy(f.get("text")) else ""
        sources = " ".join(_ref_link(href0, i) for i in f["figure"]["sources"])
        if truthy(f.get("rowsPath")):
            rows_words = link(f["rowsPath"], "the rows it draws (CSV)") + " · " + link("data/figure-" + S(f["id"]) + "/README.md", "how to read them")
        else:
            rows_words = "its rows are withheld"
        definition = link(f"figures/{S(f['id'])}/{'chart.json' if f.get('kind') == 'chart' else 'figure.json'}", "definition")
        parts.append(
            f'<section id="figure-{esc(f["id"])}"><h3>{esc(f["title"])}</h3>{pictures}'
            + quote
            + f'<p class="meta">{esc(scrub(f["figure"]["method"]))}</p><p class="meta">Sources: {sources} · {rows_words} · {definition}</p></section>'
        )
    figures = "\n".join(parts)
    n_claims, n_sources = len(plan["claims"]), len(plan["sources"])
    release_word = "Preview" if release["kind"] == "preview" else f"Release {esc(release['id'])}"
    stats_words = f"The figures' {stats_reproducible} statistics are recomputed from their rows." if stats_reproducible else ""
    if corrections:
        corr = list_([f"{esc(js.u16slice(S(prop(x, 'at')), 0, 10))}, release {esc(prop(x, 'release'))}{' (preview)' if truthy(prop(x, 'preview')) else ''}: {esc(prop(x, 'what'))}" for x in corrections])
    else:
        corr = "<p>No corrections. A correction would be published as a new release, never as an edit to this one, and listed here.</p>"
    body = (
        f"<h1>{esc(title)}</h1>\n"
        f'<p class="meta">{release_word} · {esc(release["date"])} · {signed}</p>\n'
        f"<article>{_story_body(ctx)}</article>\n"
        f"{('<h2 id=' + chr(34) + 'figures' + chr(34) + '>Figures</h2>' + figures) if figure_out else ''}\n"
        '<h2 id="checking">How to check this</h2>\n'
        f'<p>Every bracketed reference, like <a class="ref" href="evidence.html">C1</a>, opens the claim or source it points to. The <a href="evidence.html">evidence</a> lists {n_claims} claim{_plural(n_claims)} and {n_sources} source{_plural(n_sources)} with their grades and hashes; <a href="data.html">data</a> has the tables; <a href="derivations.html">numbers</a> says where each figure in the text comes from; <a href="method.html">how it was reported</a> says what was asked, ruled out and left unknown.</p>\n'
        f"<p>The piece prints {c['total']} number{_plural(c['total'])}. {c['reproduced']} can be recomputed from the data in this package. {c['traced_to_file']} trace to a value in a held source file, {c['traced_to_claim']} only to the wording of a claim, and {c['untraced'] + c['ambiguous']} to neither. {stats_words} Run <code>stringer reproduce</code> on this directory to check every file and recompute what can be recomputed.</p>\n"
        '<h2 id="corrections">Corrections</h2>\n'
        f"{corr}"
    )
    return page(title=title, current="index.html", body=body, banners=ctx["banners"], release=release)


STATUS = {"verified": ("established", "ok"), "asserted": ("stated, not yet verified", "warn"), "needs-2nd": ("needs a second source", "warn"), "unconfirmed": ("unconfirmed", "warn")}


def _evidence_page(ctx: dict[str, Any]) -> str:
    evidence, release = ctx["evidence"], ctx["release"]
    href0 = ctx["hrefFor"](0)

    def ref(i: Any) -> str:
        return _ref_link(href0, i)

    claim_parts = []
    for c in evidence["claims"]:
        st = c.get("status", UNDEF)
        if isinstance(st, str) and st in STATUS:
            label, tone = STATUS[st]
        else:
            label, tone = st, ("bad" if js.includes(SET_ASIDE, st) else "warn")
        rests = " · ".join(f'{ref(s["id"] if "id" in s else UNDEF)} <span class="meta">{esc(s.get("role", UNDEF))}</span>' for s in c["sources"]) or "no source"
        verified = "<br>".join(f"{esc(nn(v['by'], ''))} {when(v['at'])}{(': ' + esc(v['note'])) if truthy(v['note']) else ''}" for v in c["verified"]) if c["verified"] else "not verified"
        pairs = [
            ("Rests on", rests),
            ("Value", f"{esc(c['value'])} {esc(nn(c['unit'], ''))}" if c["value"] is not None else None),
            ("Derives from", " ".join(ref(x) for x in c["derives_from"]) if c["derives_from"] else None),
            ("Notes", esc(c["notes"]) if truthy(c["notes"]) else None),
            ("Verified", verified),
            ("Stated by", f"{esc(nn(c['asserted_by'], ''))} {when(c['asserted_at'])}"),
            ("Cited by the piece", "yes" if c["cited_by_piece"] else "no; another cited claim derives from it"),
        ]
        bearing = " " + chip("load-bearing") if c["load_bearing"] else ""
        claim_parts.append(f'<div class="entry" id="{esc(c["id"])}"><h3>{esc(c["id"])} {chip(label, tone)}{bearing}</h3><p>{esc(c["text"])}</p>{dl(pairs)}</div>')
    claims = "\n".join(claim_parts)
    source_parts = []
    for s in evidence["sources"]:
        decision = chip("published", "ok") if s["rights"]["decision"] == "redistribute" else chip("pointer only", "warn")
        g = s["grade"]
        tone = "ok" if g in ("A", "B") else ("bad" if g == "D" else "")
        j = s["judgment"]
        judgment = [
            j["grade_reason"],
            truthy(j["independence"]) and f"Independence: {S(j['independence'])}.",
            truthy(j["basis"]) and f"Basis: {S(j['basis'])}.",
            truthy(j["method"]) and f"Method: {S(j['method'])}.",
            truthy(j["vintage"]) and f"Vintage: {S(j['vintage'])}.",
        ]
        judgment_words = " ".join(esc(x) for x in judgment if truthy(x)) or "not recorded"
        if truthy(s["sha256"]):
            sha = f'<span class="hash">{esc(s["sha256"])}</span>' + (" " + chip("held copy no longer matches", "bad") if s["held_copy_matches"] is False else "")
        else:
            sha = "no held copy"
        size = f"{locale_number(s['bytes'])} bytes{(' · ' + esc(s['mime'])) if truthy(s['mime']) else ''}" if truthy(s["bytes"]) else None
        r = s["rights"]
        if r["decision"] == "undecided":
            rights = "undecided"
        else:
            rights = f"{esc(r['decision'])}{(', ' + esc(r['licence'])) if truthy(r['licence']) else ''}{('. ' + esc(r['basis'])) if truthy(r['basis']) else ''} ({esc(nn(r['by'], ''))}, {when(r['at'])})"
        supports = [*[ref(x) for x in s["claims"]], *[link(f"index.html#figure-{S(x)}", f"figure {S(x)}") for x in s["figures"]], "cited directly in the piece" if s["cited_directly"] else ""]
        pairs = [
            ("Judgment", judgment_words),
            ("Notes", esc(j["notes"]) if truthy(j["notes"]) else None),
            ("Retrieved", when(s["retrieved"]) or "not recorded"),
            ("SHA-256", sha),
            ("Size", size),
            ("In this package", link(s["published"], s["published"]) if truthy(s["published"]) else esc(f"No: {S(s['pointer_reason'])}")),
            ("Rights", rights),
            ("Supports", " ".join(x for x in supports if x)),
        ]
        head = link(s["url"], s["title"]) if truthy(s["url"]) else esc(s["title"])
        local = f' <span class="meta">({esc(s["local_file"])})</span>' if truthy(s["local_file"]) else ""
        desc = f'<p class="meta">{esc(s["description"])}</p>' if truthy(s["description"]) else ""
        source_parts.append(f'<div class="entry" id="{esc(s["id"])}"><h3>{esc(s["id"])} {chip("grade " + S(g), tone)} {decision}</h3><p>{head}{local}</p>{desc}{dl(pairs)}</div>')
    sources = "\n".join(source_parts)
    lo = evidence["left_out"]
    body = (
        "<h1>Evidence</h1>\n"
        "<p>The claims the piece cites, what they derive from, and the sources under them. A claim is only <em>established</em> once a person has verified it in the notebook. A source's grade is the notebook's judgment of how far it can be relied on; the hash identifies the exact copy that was read.</p>\n"
        f'<p class="meta">Left out: {S(lo["claims"])} other claim{_plural(lo["claims"])} and {S(lo["sources"])} other source{_plural(lo["sources"])} in the notebook that the piece does not rely on. Machine-readable: {link("evidence/claims.json", "evidence/claims.json")}.</p>\n'
        f'<h2 id="claims">Claims</h2>{claims or "<p>The piece cites no claims.</p>"}\n'
        f'<h2 id="sources">Sources</h2>{sources or "<p>No sources.</p>"}'
    )
    return page(title="Evidence", current="evidence.html", body=body, banners=ctx["banners"], release=release)


def _data_page(ctx: dict[str, Any]) -> str:
    dataset_out, figure_out, release, plan = ctx["datasetOut"], ctx["figureOut"], ctx["release"], ctx["plan"]
    rows: list[list[str]] = []
    for f in figure_out:
        if not truthy(f.get("rowsPath")):
            continue
        fid = S(f["id"])
        rows.append([link(f"data/figure-{fid}/README.md", f"Rows of figure “{S(f['title'])}”"), "derived by the notebook", chip("included", "ok"), link(f"data/figure-{fid}/rows.csv", "rows.csv") + " · " + link(f"data/figure-{fid}/datapackage.json", "datapackage.json")])
    for p in ctx["pinsOut"]:
        d = p["dir"]
        first = link(f"{d}/README.md", f"{esc(p['dataset'])}: {esc(scrub(p['title']))}") + f'<br><span class="meta">pallet release {esc(p["release_id"])}</span>{p["caveats"]}'
        if p["included"]:
            files = f"{link(d + '/data.csv', 'data.csv')} · {link(d + '/datapackage.json', 'datapackage.json')} · {link(d + '/pin.json', 'pin.json')}"
        else:
            files = f"{esc(nn(p['reason'], ''))} · {link(d + '/pin.json', 'pin.json')}"
        rows.append([first, "pinned release", chip("included", "ok") if p["included"] else chip("pointer only", "warn"), files])
    for d in dataset_out:
        src = next((s for s in plan["sources"] if s["id"] == d["id"]), None)
        grade = prop(src, "grade")
        standing = esc(f"grade {S(grade)}" if truthy(grade) else "")
        listed = "<br>".join(link(f"{d['dir']}/{S(r['path'])}", r["path"]) if truthy(d["cleared"]) else esc(r["title"]) for r in d["resources"])
        rows.append([link(f"{d['dir']}/README.md", f"{S(d['id'])}: {scrub(d['title'])}"), standing, chip("included", "ok") if truthy(d["cleared"]) else chip("pointer only", "warn"), listed + " · " + link(f"{d['dir']}/datapackage.json", "datapackage.json")])
    pointers = [s for s in plan["sources"] if not truthy(s["rights"]["publish"])]
    if pointers:
        n = len(pointers)
        ptable = f"<p>{n} source{' is' if n == 1 else 's are'} not included, only described:</p>" + table(
            ["Source", "Why not included"], [[f'<a class="ref" href="evidence.html#{esc(s["id"])}">{esc(s["id"])}</a> {esc(scrub(prop(s, "title")))}', esc(s["rights"]["reason"])] for s in pointers]
        )
    else:
        ptable = "<p>Every source the piece rests on is included.</p>"
    body = (
        "<h1>Data</h1>\n"
        '<p>Each dataset has a plain-language README (what it is, where it came from, how to read it, known issues, rights) and a <a href="https://datapackage.org/">Frictionless Data Package</a> descriptor with its columns and missing-value markers. A dataset whose redistribution has not been cleared is described and pointed to, with the hash of the copy the notebook read, but its rows are not published.</p>\n'
        f"{table(['Dataset', 'Standing', 'Rows', 'Files'], rows) if rows else '<p>The piece rests on no tabular data.</p>'}\n"
        '<h2 id="pointers">Published as pointers</h2>\n'
        f"{ptable}"
    )
    return page(title="Data", current="data.html", body=body, banners=ctx["banners"], release=release)


STATUS_WORDS = {"derivation": ("recomputed", "ok"), "file": ("traced to a held file", ""), "claim": ("traced to a claim only", "warn"), "ambiguous": ("no unique trace", "bad"), "none": ("no recorded derivation", "bad")}


def trace_words(n: dict[str, Any], href_for: Callable[[Any], Any]) -> str:
    def ref(i: Any) -> str:
        return _ref_link(href_for, i)

    parts = []
    for t in n["trace"]:
        kind = t["kind"]
        if kind == "derivation":
            if truthy(t["error"]):
                parts.append(f"The recorded derivation on {ref(t['claim'])} could not run: {esc(t['error'])}.")
            else:
                spec = t["spec"]
                over = f"dataset {esc(t['dataset'])}" if truthy(t["dataset"]) else f"figure {esc(t['figure'])}"
                where = prop(spec, "where")
                where_words = f" where {esc(', '.join(f'{k} = {S(v)}' for k, v in js.entries(where)))}" if truthy(where) else ""
                agree = "" if agrees(t["recomputed"], t["published"], n["digits"]) else " <strong>which does not agree</strong>"
                parts.append(f"{ref(t['claim'])} records it as <code>{esc(prop(spec, 'op'))}</code> over {over}{where_words}; recomputed {esc(fmt(t['recomputed'], n['digits'] + 2))}{agree}.{excluded_words(t['excluded'])}")
        if kind == "claim":
            parts.append(f"The wording of {ref(t['claim'])} carries it.")
        if kind == "file":
            found = f"Appears {S(t['matches'])} times in" if t["matches"] > 3 else "Found in"
            mag = " (in magnitude; the sign is in the wording)" if truthy(t["magnitude"]) else ""
            outside = ", a file not in this package" if t.get("in_package", UNDEF) is False else ""
            parts.append(f"{found} {ref(t['source'])} at <code>{esc(t['path'])}</code> = {esc(S(t['value']))}{mag}{outside}.")
    if n["status"] != "derivation":
        parts.append("The notebook did not record how this number was computed." if n["trace"] else "No recorded derivation, and no cited claim or held file carries this number. It rests on the prose and the sources named beside it.")
    return " ".join(parts)


def excluded_words(excluded: Any) -> str:
    """ " 3 rows had no value and were left out (2 suppressed, 1 not collected)." or "". """
    parts = [(k, n) for k, n in js.entries(nn(excluded, {})) if n > 0]
    total = 0
    for _, n in parts:
        total = total + n
    if not total:
        return ""
    words = ", ".join(f"{S(n)} {k.replace('_', ' ')}" for k, n in parts)
    return f" {S(total)} row{'' if total == 1 else 's'} had no value and {'was' if total == 1 else 'were'} left out ({words})."


def _derivations_page(ctx: dict[str, Any]) -> str:
    numbers, figure_out, release = ctx["numbers"], ctx["figureOut"], ctx["release"]
    c = number_counts(numbers)
    href0 = ctx["hrefFor"](0)
    rows = []
    for n in numbers:
        label, tone = STATUS_WORDS[n["status"]]
        rows.append([f'<strong class="sans">{esc(n["text"])}</strong>', f'<span class="meta">{esc(n["context"])}</span>', chip(label, tone), trace_words(n, href0)])
    stat_parts = []
    for f in figure_out:
        if truthy(f.get("error")) or f.get("kind") == "chart":
            continue
        where = f"Recomputed from {link(f['rowsPath'], f['rowsPath'])}." if truthy(f["rowsPath"]) else "The rows are withheld, so these cannot be recomputed from the package."
        stat_rows = [[esc(s["label"]), esc(fmt(s["value"], s["digits"])), f"<code>{esc(dumps(s['op']))}</code>"] for s in f["figure"]["stats"]]
        stat_parts.append(f'<h3 id="stats-{esc(f["id"])}">{esc(f["title"])}</h3><p class="meta">{where} {esc(scrub(f["figure"]["method"]))}</p>' + table(["Statistic", "Value", "How"], stat_rows, [None, "right", None]))
    stats = "\n".join(stat_parts)
    body = (
        "<h1>Where the numbers come from</h1>\n"
        "<p>Every number printed in the piece, and what holds it up. <strong>Recomputed</strong> means the notebook recorded how the number is derived and the same computation over the data in this package gives the same value at the printed precision. <strong>Traced to a held file</strong> means the value appears in a source file the notebook holds, but the computation that produced it was not recorded. <strong>Traced to a claim only</strong> means a cited claim states it and nothing more. Anything else is said plainly.</p>\n"
        f"<p>Of {c['total']} numbers: {c['reproduced']} recomputed, {c['traced_to_file']} traced to a held file, {c['traced_to_claim']} traced to a claim only, {c['ambiguous']} without a unique trace and {c['untraced']} with no recorded derivation.</p>\n"
        f"{table(['Number', 'Where', 'Standing', 'Trace'], rows) if rows else '<p>The piece prints no numbers.</p>'}\n"
        '<h2 id="figure-statistics">Figure statistics</h2>\n'
        "<p>What each figure shows (its map breaks, medians and correlations), computed from the rows it draws with the same code the workbench uses.</p>\n"
        f"{stats or '<p>No figures.</p>'}\n"
        f'<p class="meta">Machine-readable: {link("derivations/numbers.json", "numbers.json")}, {link("derivations/figures.json", "figures.json")}, and the notebook\'s own derivation ledger for these sources, {link("derivations/ledger.jsonl", "ledger.jsonl")}.</p>'
    )
    return page(title="Numbers", current="derivations.html", body=body, banners=ctx["banners"], release=release)


def _utf16_key(v: Any) -> bytes:
    return S(v).encode("utf-16-be", "surrogatepass")


#: The standing words of the desk's vocabulary, as the method page prints them.
_STANDING_WORDS = {"established": "Established", "probable": "Probable", "contested": "Contested", "not established": "Not established"}


def _settled_section(plan: dict[str, Any], href: Callable[[Any], Any]) -> str:
    """"How each fact was settled": one row per claim the piece relies on, from ``plan["settled"]``.
    Present only when the plan carries that key (the workbench, and ``stringer package`` with
    ``--how-settled``); a plan without it gets no section."""
    if "settled" not in plan:
        return ""
    rows = [r for r in plan["settled"] or [] if isinstance(r, dict)]
    rows.sort(key=lambda r: (not r.get("cited"), [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", S(r.get("id")))]))
    intro = ("<p>For every claim the piece relies on: its standing in the desk's terms (established, probable, contested, not established), "
             "and the written standard, sampled audit or person that settled it. A claim nothing settled says so. "
             "Standards are checked mechanically against the held copies and the pinned data; a person rules on what no standard can settle.</p>")
    if not rows:
        return f'<h2 id="settled">How each fact was settled</h2>{intro}<p>The piece relies on no claims.</p>\n'
    body = []
    for r in rows:
        standing = _STANDING_WORDS.get(S(r.get("standing")), "Not assessed") if r.get("standing") is not None else "Not assessed"
        cited = "" if r.get("cited") else ' <span class="meta">(relied on indirectly)</span>'
        body.append([_ref_link(href, r.get("id")) + cited, esc(standing), esc(scrub(S(nn(r.get("how"), "")))) + (f' <span class="meta">{when(r["at"])}</span>' if truthy(r.get("at")) else "")])
    return f'<h2 id="settled">How each fact was settled</h2>{intro}{table(["Claim", "Standing", "How it was settled"], body)}\n'


def _method_page(ctx: dict[str, Any]) -> str:
    plan, release = ctx["plan"], ctx["release"]
    s = plan["snap"]
    href0 = ctx["hrefFor"](0)
    cited = set(plan["piece"]["cited"])
    relied = {c["id"] for c in plan["claims"]}
    answers = prop(s, "answers")
    qparts = []
    for q in s["questions"]:
        status = prop(q, "status")
        if status == "answered":
            ended = f"Answered{(' ' + when(q['answered_at'])) if truthy(prop(q, 'answered_at')) else ''}."
        elif status == "open":
            ended = "Still open."
        else:
            ended = f"{esc(status)}{(': ' + esc(scrub(q['closed_reason']))) if truthy(prop(q, 'closed_reason')) else ''}."
        answer = prop(answers, q["id"])
        ev = prop(q, "evidence")
        landed = ""
        if truthy(prop(ev, "length")):
            landed = f" {len(ev)} piece{_plural(len(ev))} of evidence landed on it."
        quote = f"<blockquote>{markdown_to_html(scrub(answer), {'link': href0})}</blockquote>" if truthy(answer) else ""
        qparts.append(
            f'<div class="entry" id="{esc(q["id"])}"><h3>{esc(q["id"])} {chip(status, "ok" if status == "answered" else "warn")}</h3><p>{esc(scrub(prop(q, "text")))}</p>'
            f'<p class="meta">{ended} Asked by {esc(nn(prop(q, "by"), "unrecorded"))} {when(prop(q, "at"))}.{landed}</p>{quote}</div>'
        )
    passed = [
        f"{esc(scrub(prop(p, 'text')))}{(' <span class=' + chr(34) + 'meta' + chr(34) + '>— ' + esc(scrub(p['reason'])) + '</span>') if truthy(prop(p, 'reason')) else ''} <span class=\"meta\">({esc(nn(prop(p, 'by'), ''))}, {when(prop(p, 'at'))})</span>"
        for p in s["passed"]
    ]
    unknown = [
        *[f"Open question {esc(q['id'])}: {esc(js.u16slice(scrub(prop(q, 'text')), 0, 300))}" for q in s["questions"] if prop(q, "status") == "open"],
        *[
            f"{esc(c['id'])} ({esc(prop(c, 'status'))}, not relied on by the piece): {esc(scrub(prop(c, 'text')))}"
            for c in s["claims"]
            if c["id"] not in relied and not js.includes(ESTABLISHED, prop(c, "status")) and not js.includes(SET_ASIDE, prop(c, "status"))
        ],
        *[f"{esc(c['id'])} is cited{'' if c['id'] in cited else ' indirectly'} but is {esc(prop(c, 'status'))}, not verified." for c in plan["claims"] if not js.includes(ESTABLISHED, prop(c, "status"))],
    ]
    aside = [f"{esc(c['id'])} ({esc(prop(c, 'status'))}): {esc(scrub(prop(c, 'text')))}" for c in s["claims"] if js.includes(SET_ASIDE, prop(c, "status"))]
    # Who did what: every write names a person or an agent.
    actors: dict[Any, dict[str, int]] = {}
    order: list[Any] = []

    def tally(by: Any, what: str) -> None:
        if not truthy(by):
            return
        k = js._zkey(by)
        if k not in actors:
            actors[k] = {}
            order.append((k, by))
        a = actors[k]
        a[what] = a.get(what, 0) + 1

    for x in s["sources"]:
        tally(prop(x, "by"), "sources captured")
    for x in s["claims"]:
        tally(prop(x, "by"), "claims asserted")
    for x in s["claims"]:
        for v in nn(prop(x, "verified"), []):
            tally(nn(prop(v, "by"), prop(v, "actor")), "verifications")
    for x in s["questions"]:
        tally(prop(x, "by"), "questions asked")
    for x in s["passed"]:
        tally(prop(x, "by"), "leads ruled out")
    for x in s["sessions"]:
        tally(prop(x, "actor"), "work sessions")
    for _, r in js.entries(plan["rights"]["sources"]):
        tally(prop(r, "by"), "rights decisions")
    who = []
    for k, by in order:
        b = S(by)
        kind = "agent" if b.startswith("agent:") else ("person" if b.startswith("human:") else "unrecorded")
        who.append([esc(by), kind, esc(", ".join(f"{v} {w}" for w, v in js.obj_order(actors[k]).items()))])
    models = js.unique(x for x in (" using ".join(S(v) for v in (prop(se, "actor"), prop(se, "model")) if truthy(v)) for se in s["sessions"]) if x)
    strategies = js.unique(x for x in (P(src, "custody", "strategy") for src in plan["sources"]) if truthy(x))
    extraction = js.unique(x for x in (" · ".join(S(v) for v in (r["tool"], r["method"]) if truthy(v)) for r in _ledger_rows(plan)) if x)
    times = sorted((v for v in [prop(s["notebook"], "created"), *[prop(x, "started") for x in s["sessions"]], *[prop(x, "ended") for x in s["sessions"]]] if truthy(v)), key=_utf16_key)
    try:
        looked = explorations(plan["root"])["counts"]
    except Exception:  # noqa: BLE001
        looked = None
    nbk = s["notebook"]
    piece = plan["piece"]
    if piece["kind"] == "projection":
        piece_words = f"projection {esc(plan['projection']['id'])} of the story outline"
    elif piece["kind"] == "draft":
        piece_words = f"the notebook's current draft{(' (' + esc(piece['version']) + ')') if truthy(piece['version']) else ''}"
    else:
        piece_words = "the recorded answers to its questions"
    explored = ""
    if looked and truthy(looked["views"]):
        v, t, no, qn = looked["views"], looked["tables"], looked["noted"], looked["questions"]
        explored = (
            f'<h2 id="explored">How the data was looked at</h2><p>{v} exploratory view{" was" if v == 1 else "s were"} opened across {t} table{_plural(t)}; '
            f'{no} observation{" was" if no == 1 else "s were"} noted on questions as leads and {qn} became questions. A pattern found by looking at many views is a lead to test, not a finding. The log is <code>story/explorations.jsonl</code>.</p>'
        )
    package_words = f"stringer {esc(nn(STRINGER_VERSION, ''))}, built {when(release['built_at'])}{(' by ' + esc(release['by'])) if truthy(release['by']) else ''}"
    tools = dl(
        [
            ("Reporting", f"{when(times[0])} to {when(times[-1])}" if times else "not recorded"),
            ("Agents and models", "<br>".join(esc(m) for m in models) if models else "none recorded"),
            ("Capture", ", ".join(esc(x) for x in strategies) if strategies else "not recorded"),
            ("Text extraction", "<br>".join(esc(x) for x in extraction) if extraction else "none recorded"),
            ("Notebook", f"flip {esc(plan['flipVersion'])}" if truthy(plan["flipVersion"]) else "flip"),
            ("Package", package_words),
        ]
    )
    body = (
        "<h1>How it was reported</h1>\n"
        f"<p>Generated from the notebook the reporting was done in ({esc(prop(nbk, 'kind'))} notebook <code>{esc(nn(prop(nbk, 'uid'), nn(prop(plan['nb'], 'uid'), '')))}</code>). The piece is {piece_words}.</p>\n"
        f'<h2 id="questions">Questions asked, and how each ended</h2>{chr(10).join(qparts) or "<p>No questions were recorded.</p>"}\n'
        f'<h2 id="ruled-out">What was ruled out</h2>{list_(passed) if passed else "<p>Nothing was recorded as ruled out.</p>"}\n'
        f"{explored}\n"
        f'<h2 id="unknown">What is not known</h2>{list_(unknown) if unknown else "<p>The notebook records no open questions or unverified claims.</p>"}\n'
        f"{('<h2 id=' + chr(34) + 'set-aside' + chr(34) + '>Claims set aside</h2>' + list_(aside)) if aside else ''}\n"
        f"{_settled_section(plan, href0)}"
        '<h2 id="who">Who did what</h2>\n'
        "<p>Every write in the notebook names a person or an agent. Agents propose and do the legwork; verifying a claim, answering a question and releasing are a person's acts.</p>\n"
        f"{table(['Actor', 'Kind', 'Did'], who) if who else '<p>No attribution recorded.</p>'}\n"
        '<h2 id="tools">Tools and dates</h2>\n'
        f"{tools}"
    )
    return page(title="How it was reported", current="method.html", body=body, banners=ctx["banners"], release=release)
