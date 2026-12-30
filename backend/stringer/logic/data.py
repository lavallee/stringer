"""Datasets with custody.

| JavaScript             | Python                  |
|------------------------|-------------------------|
| ``REDISTRIBUTION``     | ``REDISTRIBUTION``      |
| ``FIELD_TYPES``        | ``FIELD_TYPES``         |
| ``MISSING``            | ``MISSING``             |
| ``MISSING_WORDS``      | ``MISSING_WORDS``       |
| ``DATASET_ID``         | ``DATASET_ID``          |
| ``redistributionWords``| ``redistribution_words``|
| ``caveatsFor``         | ``caveats_for``         |
| ``claimNumbers``       | ``claim_numbers``       |
| ``argsFor``            | ``args_for``            |
| ``draftForm``          | ``draft_form``          |
| ``specProblems``       | ``spec_problems``       |
| ``specToml``           | ``spec_toml``           |
| ``parseTokens``        | ``parse_tokens``        |

Options objects (``draftForm``'s ``{id, url, title, delimiter, held}``, ``specToml``'s
``{editionUrl}``) are passed as dicts; ``editionUrl`` is a callable. ``DATASET_ID`` is a compiled
pattern; use ``.match`` (it is anchored with ``\\Z``, as the JavaScript's ``$`` is).
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import js_compat as js
from .js_compat import B, UNDEF, get, includes, nullish, obj, prop, to_number, to_string, trim, truthy, u16len
from .package import OPERATION_ARGS, digits_of, numbers_in_claim, stated_number

REDISTRIBUTION = ["allowed", "restricted", "prohibited", "unknown"]
FIELD_TYPES = ["string", "integer", "number", "boolean", "date"]
MISSING = ["suppressed", "not_collected", "not_applicable", "unknown"]
MISSING_WORDS = {"suppressed": "withheld by the publisher (not a zero)", "not_collected": "not collected", "not_applicable": "cannot exist for this row", "unknown": "meaning unknown"}
DATASET_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
_FIELD_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}\Z")


def _length(v: Any) -> Any:
    return prop(v, "length")


def redistribution_words(r: Any, to: Any = UNDEF) -> str:
    """Redistribution in plain words."""
    if to is UNDEF:
        to = []
    if js.strict_eq(r, "allowed"):
        return "may be republished"
    if js.strict_eq(r, "restricted"):
        if truthy(_length(to)):
            if not isinstance(to, list):
                raise js.JSTypeError("to.join is not a function")
            return f"may be shared only with {js.join(to, ', ')}"
        return "restricted"
    if js.strict_eq(r, "prohibited"):
        return "may not be republished"
    return "not known whether it may be republished"


_DATASET_PREFIX = re.compile(r"\Adataset:")


def _or(v: Any, d: Any) -> Any:
    return d if nullish(v) else v


def caveats_for(ids: Any, data: Any) -> list[dict[str, Any]]:
    """What must be said wherever these datasets are used, one entry per distinct id."""
    by_id = js.JSMap((get(d, "id"), d) for d in _or(prop(data, "datasets"), []))
    out = []
    for raw in js.unique(_DATASET_PREFIX.sub("", to_string(x), count=1) for x in _or(ids, [])):
        d = by_id.get(raw)
        if d is UNDEF:
            out.append({"id": raw, "known": False, "title": raw, "prohibited": [], "issues": [], "redistribution": None, "words": "not a dataset pinned in this notebook"})
            continue
        issues = [
            obj(
                ("id", get(i, "id")),
                ("title", get(i, "title")),
                ("severity", _or(get(i, "severity"), None)),
                ("effect", _or(get(i, "effect"), "")),
                ("misuse", _or(get(i, "misuse"), "")),
                ("instead", _or(get(i, "instead"), "")),
                ("fields", _or(get(i, "fields"), [])),
            )
            for i in _or(get(d, "issues"), [])
        ]
        out.append(
            obj(
                ("id", get(d, "id")),
                ("known", True),
                ("title", get(d, "title")),
                ("release", get(d, "release_id")),
                ("redistribution", _or(get(d, "redistribution"), None)),
                ("words", redistribution_words(get(d, "redistribution"), get(d, "redistribute_to"))),
                ("prohibited", _or(get(d, "prohibited_uses"), [])),
                ("issues", issues),
            )
        )
    return out


def claim_numbers(claim: Any) -> list[dict[str, Any]]:
    """The numbers a claim states: its recorded value, else every number in its words."""
    value = prop(claim, "value")
    if not nullish(value) and trim(to_string(value)) != "":
        v = stated_number(value)
        return [] if v is None else [{"value": v, "digits": digits_of(value), "text": to_string(value), "recorded": True}]
    return [{"value": n["value"], "digits": n["digits"], "text": js.to_fixed(n["value"], n["digits"]), "recorded": False} for n in numbers_in_claim(_or(prop(claim, "text"), ""))]


def args_for(op: Any) -> list[dict[str, Any]]:
    """What a derivation form needs for an operation: which of metric, x, y, control and p."""
    spec = prop(OPERATION_ARGS, op)
    spec = [] if nullish(spec) else spec
    if not isinstance(spec, list):
        raise js.JSTypeError("(OPERATION_ARGS[op] ?? []).map is not a function")
    return [{"name": a.replace("?", "", 1), "optional": a.endswith("?")} for a in spec]


# ---- the reviewed spec --------------------------------------------------------------------------


def _clean(s: Any) -> str:
    return trim(to_string(_or(s, "")))


def _list(v: Any) -> list[str]:
    xs = v if isinstance(v, list) else to_string(_or(v, "")).split("\n")
    return [c for c in (_clean(x) for x in xs) if c]


def _tokens(v: Any) -> list[str]:
    xs = v if isinstance(v, list) else to_string(_or(v, "")).split(",")
    return [trim(to_string(t)) for t in xs]


_REVIEW_IN = re.compile("REVIEW")


def _spread_iter(v: Any) -> list[Any]:
    if isinstance(v, list):
        return list(v)
    if isinstance(v, str):
        return list(v)
    raise js.JSTypeError(f"{to_string(v)} is not iterable")


def draft_form(adopt: Any, options: Any = UNDEF) -> dict[str, Any]:
    """The form a person reviews, from ``pallet adopt --json`` and the draft it wrote."""
    if options is UNDEF:
        options = {}
    if options is None:
        raise js.JSTypeError("Cannot destructure property 'id' of 'object null' as it is null.")
    id_, url = prop(options, "id"), prop(options, "url")
    title = prop(options, "title")
    title = "" if title is UNDEF else title
    delimiter = prop(options, "delimiter")
    delimiter = None if delimiter is UNDEF else delimiter
    held = prop(options, "held")
    held = None if held is UNDEF else held
    inferred_title = "" if _REVIEW_IN.search(to_string(title)) else title
    fields = []
    for f in _or(prop(adopt, "fields"), []):
        fields.append(obj(("keep", True), ("name", get(f, "name")), ("source", get(f, "source")), ("type", get(f, "type")), ("unit", ""), ("description", ""), ("tokens", _or(get(f, "tokens"), {}))))
    missing = js.from_entries((k, _spread_iter(_or(prop(prop(adopt, "missing"), k), []))) for k in MISSING)
    return {
        "id": _or(id_, _or(prop(adopt, "dataset_id"), "")),
        "title": inferred_title,
        "description": "",
        "publisher": "",
        "cadence": "",
        "grain": "",
        "geography": "",
        "time_basis": "",
        "rights": {"license": "", "license_url": "", "redistribution": "", "redistribute_to": [], "attribution": "", "allowed_uses": [], "prohibited_uses": []},
        "source": {
            "format": _or(prop(adopt, "format"), "csv"),
            "encoding": _or(prop(adopt, "encoding"), "utf-8"),
            "delimiter": _or(delimiter, ""),
            "skip_rows": _or(prop(adopt, "skip_rows"), 0),
            "editions": [{"label": "", "url": _or(url, _or(prop(adopt, "url"), ""))}],
        },
        "shape": {
            "key": [get(adopt, "key")] if truthy(prop(adopt, "key")) else [],
            "thousands": "," if truthy(prop(adopt, "thousands")) else "",
            "missing": missing,
            "fields": fields,
        },
        "rows": _or(prop(adopt, "rows"), None),
        "review_tokens": _or(prop(adopt, "review_tokens"), []),
        "held": held,
    }


_REVIEW = re.compile(r"REVIEW" + B, re.I | re.A)


def _review(s: Any) -> bool:
    return bool(_REVIEW.match(_clean(s)))


def spec_problems(form: Any) -> list[str]:
    """Every problem with a reviewed spec, in the person's words. Empty means pallet may describe it."""
    p: list[str] = []
    if not DATASET_ID.match(_clean(prop(form, "id"))):
        p.append("The dataset id must be lowercase letters, digits, dots, dashes or underscores, starting with a letter or digit.")
    for k, label in [("title", "a title"), ("description", "what the table is and what one row means"), ("publisher", "who publishes it"), ("cadence", 'how often it is published (or "one-off")')]:
        if not _clean(prop(form, k)) or _review(get(form, k)):
            p.append(f"Say {label}.")
    r = _or(prop(form, "rights"), {})
    if not _clean(prop(r, "license")) or _review(prop(r, "license")):
        p.append("Name the licence or terms of use (or say they are unknown).")
    if not includes(REDISTRIBUTION, prop(r, "redistribution")):
        p.append("Choose whether it may be redistributed. Nothing is assumed.")
    if js.strict_eq(prop(r, "redistribution"), "restricted") and not _list(prop(r, "redistribute_to")):
        p.append("Say who it may be shared with, since redistribution is restricted.")
    s = _or(prop(form, "source"), {})
    if not includes(["csv", "tsv", "jsonl"], prop(s, "format")):
        p.append("The format must be csv, tsv or jsonl.")
    if truthy(prop(s, "delimiter")) and u16len(to_string(prop(s, "delimiter"))) != 1:
        p.append("The delimiter is one character.")
    editions = [e for e in _or(prop(s, "editions"), []) if _clean(get(e, "url"))]
    if not editions:
        p.append("Give at least one edition with its address.")
    for e in editions:
        if not _clean(get(e, "label")):
            p.append(f"Label the edition at {to_string(get(e, 'url'))} (the year or period it covers).")
    fields = [f for f in _or(prop(prop(form, "shape"), "fields"), []) if not js.strict_eq(get(f, "keep"), False)]
    if not fields:
        p.append("Keep at least one field.")
    names = js.JSSet()
    for f in fields:
        name = get(f, "name")
        if not _FIELD_NAME.match(_clean(name)):
            p.append(f'"{to_string(name)}" is not a usable field name: lowercase letters, digits and underscores.')
        elif names.has(name):
            p.append(f"Two fields are named {to_string(name)}.")
        names.add(name)
        if not includes(FIELD_TYPES, get(f, "type")):
            p.append(f"Give {to_string(name)} a type.")
    for k in _or(prop(prop(form, "shape"), "key"), []):
        if not names.has(k):
            p.append(f"The key {to_string(k)} is not a kept field.")
    return p


def _q(s: Any) -> str:
    return js.json_stringify(to_string(s))


def _arr(xs: list[Any]) -> str:
    return "[" + ", ".join(_q(x) for x in xs) + "]"


def _identity(u: Any) -> Any:
    return u


def spec_toml(form: Any, options: Any = UNDEF) -> str:
    """The TOML pallet describes, from a reviewed form."""
    if options is UNDEF:
        options = {}
    edition_url = prop(options, "editionUrl")
    if edition_url is UNDEF:
        edition_url = _identity
    lines = ["# Reviewed in stringer. The rights below are a person's decision.", "", "[pallet]", "spec = 1", "", "[dataset]"]
    lines.append(f"id = {_q(_clean(get(form, 'id')))}")
    for k in ["title", "description", "publisher", "cadence", "geography", "time_basis", "grain"]:
        if _clean(get(form, k)):
            lines.append(f"{k} = {_q(_clean(get(form, k)))}")
    r = get(form, "rights")
    lines += ["", "[rights]", f"license = {_q(_clean(get(r, 'license')))}"]
    if _clean(get(r, "license_url")):
        lines.append(f"license_url = {_q(_clean(get(r, 'license_url')))}")
    lines.append(f"redistribution = {_q(get(r, 'redistribution'))}")
    if _list(get(r, "redistribute_to")):
        lines.append(f"redistribute_to = {_arr(_list(get(r, 'redistribute_to')))}")
    if _clean(get(r, "attribution")):
        lines.append(f"attribution = {_q(_clean(get(r, 'attribution')))}")
    if _list(get(r, "allowed_uses")):
        lines.append(f"allowed_uses = {_arr(_list(get(r, 'allowed_uses')))}")
    lines.append(f"prohibited_uses = {_arr(_list(get(r, 'prohibited_uses')))}")
    s = get(form, "source")
    lines += ["", "[source]", f"format = {_q(get(s, 'format'))}", f"encoding = {_q(_clean(get(s, 'encoding')) or 'utf-8')}"]
    delim = get(s, "delimiter")
    if js.strict_eq(get(s, "format"), "csv") and truthy(delim) and not js.strict_eq(delim, ","):
        lines.append(f"delimiter = {_q(delim)}")
    skip = to_number(get(s, "skip_rows"))
    if skip > 0:
        lines.append(f"skip_rows = {js.num_str(math.floor(skip) if math.isfinite(skip) else skip)}")
    for e in [x for x in get(s, "editions") if _clean(get(x, "url"))]:
        lines += ["", "[[source.editions]]", f"label = {_q(_clean(get(e, 'label')))}", f"url = {_q(edition_url(_clean(get(e, 'url'))))}"]
    sh = get(form, "shape")
    lines += ["", "[shape]"]
    key = prop(sh, "key")
    if truthy(_length(key)):
        lines.append(f"key = {_arr(key)}")
    if truthy(get(sh, "thousands")):
        lines.append(f"thousands = {_q(get(sh, 'thousands'))}")
    missing = [k for k in MISSING if truthy(_length(_or(prop(prop(sh, "missing"), k), [])))]
    if missing:
        lines += ["", "[shape.missing]"]
        for k in missing:
            lines.append(f"{k} = {_arr(js.unique(to_string(x) for x in get(get(sh, 'missing'), k)))}")
    for f in [x for x in get(sh, "fields") if not js.strict_eq(get(x, "keep"), False)]:
        lines += ["", "[[shape.fields]]", f"name = {_q(get(f, 'name'))}"]
        if js.strict_eq(get(f, "derive"), "edition"):
            lines.append('derive = "edition"')
        else:
            lines.append(f"source = {_q(_or(get(f, 'source'), get(f, 'name')))}")
        lines.append(f"type = {_q(get(f, 'type'))}")
        if _clean(get(f, "unit")):
            lines.append(f"unit = {_q(_clean(get(f, 'unit')))}")
        if _clean(get(f, "description")):
            lines.append(f"description = {_q(_clean(get(f, 'description')))}")
        own = [k for k in MISSING if truthy(_length(_or(prop(prop(f, "missing"), k), [])))]
        if own:
            lines.append("missing = { " + ", ".join(f"{k} = {_arr(get(get(f, 'missing'), k))}" for k in own) + " }")
    return "\n".join(lines) + "\n"


def parse_tokens(text: Any) -> list[str]:
    """A comma-separated list of tokens as typed into a form, kept exactly (an empty token is an empty cell)."""
    return [] if trim(to_string(_or(text, ""))) == "" else _tokens(text)
