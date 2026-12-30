"""The published package's pure parts.

| JavaScript            | Python                   |
|-----------------------|--------------------------|
| ``PACKAGE_FORMAT``    | ``PACKAGE_FORMAT``       |
| ``TOLERANCE``         | ``TOLERANCE``            |
| ``escapeHtml``        | ``escape_html``          |
| ``scrub``             | ``scrub``                |
| ``publicUrl``         | ``public_url``           |
| ``citedIds``          | ``cited_ids``            |
| ``isClaimId``         | ``is_claim_id``          |
| ``markdownToHtml``    | ``markdown_to_html``     |
| ``slugify``           | ``slugify``              |
| ``numbersIn``         | ``numbers_in``           |
| ``significant``       | ``significant``          |
| ``printsAs``          | ``prints_as``            |
| ``numbersInClaim``    | ``numbers_in_claim``     |
| ``suggestRights``     | ``suggest_rights``       |
| ``rightsOf``          | ``rights_of``            |
| ``figureRows``        | ``figure_rows``          |
| ``gate``              | ``gate``                 |
| ``figureStatistics``  | ``figure_statistics``    |
| ``matchesWhere``      | ``matches_where``        |
| ``derive``            | ``derive``               |
| ``OPERATIONS``        | ``OPERATIONS``           |
| ``OPERATION_ARGS``    | ``OPERATION_ARGS``       |
| ``fieldsOf``          | ``fields_of``            |
| ``sourceOf``          | ``source_of``            |
| ``derivationList``    | ``derivation_list``      |
| ``datasetRows``       | ``dataset_rows``         |
| ``runDerivation``     | ``run_derivation``       |
| ``digitsOf``          | ``digits_of``            |
| ``statedNumber``      | ``stated_number``        |
| ``agrees``            | ``agrees``               |
| ``toCsv``             | ``to_csv``               |
| ``parseDelimited``    | ``parse_delimited``      |
| ``inferFields``       | ``infer_fields``         |
| ``figureTable``       | ``figure_table``         |
| ``figureRowsFromCsv`` | ``figure_rows_from_csv`` |
| ``readerReasons``     | ``reader_reasons``       |

Arguments and results are the JavaScript's: plain dicts with the same keys in the same order.
An options object (``{link}``, ``{magnitude}``) is passed as a dict. A JavaScript callback
(``known``, ``link``, a derivation's ``sources``) is a Python callable. ``UNDEF`` (from
``js_compat``) is JavaScript's ``undefined``; a dict never carries it, the key is left out.
Numbers come back as floats where JavaScript computed them; serialise with ``js_compat.dumps``
to get the JavaScript's JSON text (``1`` not ``1.0``).
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

from . import js_compat as js
from .figure_stats import association, quantiles
from .js_compat import (
    B,
    D,
    DOT,
    S,
    UNDEF,
    WS,
    JSError,
    JSMap,
    entries,
    get,
    includes,
    is_finite,
    is_integer,
    is_num,
    nullish,
    num,
    num_str,
    obj,
    obj_order,
    prop,
    to_number,
    to_string,
    trim,
    truthy,
    typeof,
    u16len,
    u16slice,
    u16index,
    url_hostname,
)
from .story import ESTABLISHED

PACKAGE_FORMAT = "stringer-package/1"
#: Published values are compared at the precision they were printed, plus this much slack.
TOLERANCE = 1e-9

# ---- text ---------------------------------------------------------------------------------------

_HTML = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
_HTML_RE = re.compile(r"""[&<>"']""")


def escape_html(s: Any) -> str:
    return _HTML_RE.sub(lambda m: _HTML[m.group(0)], to_string("" if nullish(s) else s))


_FILE_URL = re.compile(r"""file:///?[^""" + WS + r""")"'<>\]]+""")
_UNIX_PATH = re.compile(r"""(^|[""" + WS + r"""("'=`])((?:/(?:home|Users|root|var|tmp|private|opt|mnt|srv)/)[^""" + WS + r""")"'<>`\]]*)""")
_WIN_PATH = re.compile(r"""[A-Za-z]:\\Users\\[^""" + WS + r""")"'<>`\]]*""")
_QUERY_TAIL = re.compile(r"[?#]" + DOT + r"*\Z")


def _decode_safe(s: str) -> str:
    try:
        return js.decode_uri_component(s)
    except js.JSURIError:
        return s


def _base_name(p: Any) -> str:
    parts = [x for x in _QUERY_TAIL.sub("", to_string(p), count=1).split("/") if x]
    return parts[-1] if parts else ""


def scrub(text: Any) -> str:
    """Remove absolute paths on the machine that made it, and file:// addresses."""
    s = to_string("" if nullish(text) else text)
    s = _FILE_URL.sub(lambda m: f"local file {_base_name(_decode_safe(m.group(0)))}", s)
    s = _UNIX_PATH.sub(lambda m: f"{m.group(1)}{_base_name(m.group(2))}", s)
    s = _WIN_PATH.sub(lambda m: _base_name(m.group(0).replace("\\", "/")), s)
    return s


_FILE_SCHEME = re.compile(r"file:", re.I | re.A)


def public_url(url: Any) -> Any:
    """A URL that may be printed publicly: a file:// address is reduced to the file's name."""
    if not truthy(url):
        return None
    if _FILE_SCHEME.match(to_string(url)):
        return None
    return url


# ---- references ---------------------------------------------------------------------------------

_REF = re.compile(B + r"([A-Z]{1,2}" + D + r"+)(?:§[a-z0-9][a-z0-9-]*)?" + B)
_FENCED = re.compile(js.BOL_M + r" {0,3}(`{3,}|~{3,})[^\n]*\n[\s\S]*?" + js.BOL_M + r" {0,3}\1[^\n]*" + js.EOL_M)
_CODE_SPAN = re.compile(r"`+[^`\n]*`+")
_LINK_TARGET = re.compile(r"\]\([^)\n]*\)")
_REF_ID = r"[A-Z]{1,2}" + D + r"+(?:§[a-z0-9-]+)?"
_BRACKET_GROUP = re.compile(r"\[(" + _REF_ID + r"(?:" + S + r"*[,;]" + S + r"*" + _REF_ID + r")*)\]")


def _prose(text: Any) -> str:
    """Strip what is not the writer's own prose: fenced code, code spans and link targets."""
    s = to_string("" if nullish(text) else text)
    s = _FENCED.sub(" ", s)
    s = _CODE_SPAN.sub(" ", s)
    s = _LINK_TARGET.sub("]", s)
    return s


def _never(_id: Any) -> bool:
    return False


def cited_ids(text: Any, known: Callable[[str], Any] = _never) -> list[str]:
    """Ids a piece cites: bracketed ones ([C3], [F2, F4]) always, bare ones only when known."""
    out: dict[str, None] = {}
    p = _prose(text)
    for group in _BRACKET_GROUP.finditer(p):
        for m in _REF.finditer(group.group(1)):
            out.setdefault(m.group(1), None)
    for m in _REF.finditer(p):
        if truthy(known(m.group(1))):
            out.setdefault(m.group(1), None)
    return list(out)


_CLAIM = re.compile(r"C" + D + r"+\Z")


def is_claim_id(id: Any) -> bool:  # noqa: A002
    return bool(_CLAIM.match(to_string(id)))


# ---- Markdown to HTML ---------------------------------------------------------------------------

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(" + DOT + r"*)\Z")
_HEADING = re.compile(r"(#{1,6})" + S + r"+(" + DOT + r"*?)" + S + r"*#*" + S + r"*\Z")
_HR = re.compile(r" {0,3}([-*_])(" + S + r"*\1){2,}" + S + r"*\Z")
_QUOTE = re.compile(S + r"*>")
_QUOTE_STRIP = re.compile(r"\A" + S + r"*> ?")
_TABLE_ROW = re.compile(S + r"*\|" + DOT + r"*\|" + S + r"*\Z")
_TABLE_SEP = re.compile(S + r"*\|?" + S + r"*:?-{2,}:?" + S + r"*(\|" + S + r"*:?-{2,}:?" + S + r"*)*\|?" + S + r"*\Z")
_CELL_EDGE = re.compile(r"\A\||\|\Z")
_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_ITEM = re.compile(r"(" + S + r"*)([-*+]|" + D + r"+[.)])" + S + r"+(" + DOT + r"*)\Z")
_DIGIT = re.compile(D)
_INDENTED = re.compile(S + r"{2,}")
_PARA_STOP = re.compile(r"(#{1,6}" + S + r"|" + S + r"*>|" + S + r"*([-*+]|" + D + r"+[.)])" + S + r"|" + S + r"*\|" + DOT + r"*\|" + S + r"*\Z| {0,3}(`{3,}|~{3,}))")
_CRLF = re.compile(r"\r\n?")


def _no_link(_id: Any) -> Any:
    return None


def markdown_to_html(md: Any, options: Any = UNDEF) -> str:
    """``link(id)`` (in ``options``) returns the href for a notebook id, or None when unknown."""
    link = prop(options, "link") if not nullish(options) else UNDEF
    if options is None:
        raise js.JSTypeError("Cannot read properties of null (reading 'link')")
    if link is UNDEF:
        link = _no_link
    lines = _CRLF.sub("\n", to_string("" if nullish(md) else md)).split("\n")
    out: list[str] = []
    i = 0

    def inline(s: str) -> str:
        return _inline_html(s, link)

    while i < len(lines):
        line = lines[i]
        if not trim(line):
            i += 1
            continue
        fence = _FENCE.match(line)
        if fence:
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith(fence.group(1)):
                body.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{escape_html(chr(10).join(body))}</code></pre>")
            continue
        h = _HEADING.match(line)
        if h:
            level = len(h.group(1))
            text = h.group(2)
            out.append(f'<h{level} id="{slugify(text)}">{inline(text)}</h{level}>')
            i += 1
            continue
        if _HR.match(line):
            out.append("<hr>")
            i += 1
            continue
        if _QUOTE.match(line):
            body = []
            while i < len(lines) and _QUOTE.match(lines[i]):
                body.append(_QUOTE_STRIP.sub("", lines[i], count=1))
                i += 1
            out.append(f"<blockquote>{markdown_to_html(chr(10).join(body), {'link': link})}</blockquote>")
            continue
        if _TABLE_ROW.match(line) and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):

            def cells(row: str) -> list[str]:
                return [trim(c).replace("\\|", "|") for c in _CELL_SPLIT.split(_CELL_EDGE.sub("", trim(row)))]

            head = cells(line)
            align = [("center" if c.startswith(":") else "right") if c.endswith(":") else None for c in cells(lines[i + 1])]
            i += 2
            rows = []
            while i < len(lines) and _TABLE_ROW.match(lines[i]):
                rows.append(cells(lines[i]))
                i += 1

            def td(tag: str, c: str, k: int) -> str:
                a = align[k] if k < len(align) else None
                cls = f' class="{a}"' if a else ""
                return f"<{tag}{cls}>{inline(c)}</{tag}>"

            heads = "".join(td("th", c, k) for k, c in enumerate(head))
            body_rows = "".join("<tr>" + "".join(td("td", c, k) for k, c in enumerate(r)) + "</tr>" for r in rows)
            out.append(f'<div class="table"><table><thead><tr>{heads}</tr></thead><tbody>{body_rows}</tbody></table></div>')
            continue
        item = _ITEM.match(line)
        if item:
            ordered = bool(_DIGIT.search(item.group(2)))
            items: list[str] = []
            while i < len(lines):
                m = _ITEM.match(lines[i])
                if m and bool(_DIGIT.search(m.group(2))) == ordered:
                    items.append(m.group(3))
                    i += 1
                elif trim(lines[i]) and _INDENTED.match(lines[i]) and items:
                    items[-1] += " " + trim(lines[i])
                    i += 1
                else:
                    break
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(t)}</li>" for t in items) + f"</{tag}>")
            continue
        para = []
        while i < len(lines) and trim(lines[i]) and not _PARA_STOP.match(lines[i]):
            para.append(trim(lines[i]))
            i += 1
        if not para:
            para.append(trim(lines[i]))
            i += 1
        out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


_SLUG_TAGS = re.compile(r"<[^>]*>|[*_`[\]()]")
_SLUG_RUN = re.compile(r"[^a-z0-9]+")
_SLUG_EDGE = re.compile(r"\A-|-\Z")


def slugify(s: Any) -> str:
    v = _SLUG_EDGE.sub("", _SLUG_RUN.sub("-", _SLUG_TAGS.sub("", to_string(s).lower())))
    return u16slice(v, 0, 64) or "section"


_INLINE_CODE = re.compile(r"(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)")
_INLINE_LINK = re.compile(r"\[([^\]\n]+)\]\(([^)" + WS + r"]+)(?:" + S + r'+"[^"]*")?\)')
_SAFE_HREF = re.compile(r"(https?:|mailto:|#|[A-Za-z0-9_./-]+\Z)", re.I | re.A)
_JS_HREF = re.compile(r"javascript:", re.I | re.A)
_AUTOLINK = re.compile(r"<(https?://[^>" + WS + r"]+)>")
_GROUP_SPLIT = re.compile(S + r"*[,;]" + S + r"*")
_HELD = re.compile("\u0000(" + D + "+)\u0000")
_BARE_REF = re.compile(r"(^|[" + WS + r"(,;/])([A-Z]{1,2}" + D + r"+)(?=[" + WS + r"),.;:/]|\Z)")
_STRONG = re.compile(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__")
_EM = re.compile(r"(^|[^*A-Za-z0-9_])\*([^*\n]+)\*(?!\*)|(^|[^_A-Za-z0-9_])_([^_\n]+)_(?![_A-Za-z0-9_])")
_CANON_INDEX = re.compile(r"(?:0|[1-9][0-9]*)\Z")


def _inline_html(text: str, link: Callable[[str], Any]) -> str:
    # Protect code spans first, then links, then references, then emphasis.
    held: list[str] = []

    def hold(html: str) -> str:
        held.append(html)
        return f"\u0000{len(held) - 1}\u0000"

    def held_at(n: str) -> str:
        if _CANON_INDEX.match(n) and int(n) < len(held):
            return held[int(n)]
        return "undefined"

    s = _INLINE_CODE.sub(lambda m: hold(f"<code>{escape_html(trim(m.group(2)))}</code>"), to_string(text))

    def a_link(m: re.Match[str]) -> str:
        label, href = m.group(1), m.group(2)
        if not _SAFE_HREF.match(href) or _JS_HREF.match(href):
            return hold(escape_html(label))
        return hold(f'<a href="{escape_html(href)}">{escape_html(label)}</a>')

    s = _INLINE_LINK.sub(a_link, s)
    s = _AUTOLINK.sub(lambda m: hold(f'<a href="{escape_html(m.group(1))}">{escape_html(m.group(1))}</a>'), s)

    def ref(id: str, label: str | None = None) -> str:  # noqa: A002
        label = id if label is None else label
        href = link(id)
        if truthy(href):
            return hold(f'<a class="ref" href="{escape_html(href)}">{escape_html(label)}</a>')
        return hold(f'<span class="ref unknown" title="Not in this package">{escape_html(label)}</span>')

    def group(m: re.Match[str]) -> str:
        parts = _GROUP_SPLIT.split(m.group(1))
        return hold(" ".join(_HELD.sub(lambda h: held_at(h.group(1)), ref(part.split("§")[0], part), count=1) for part in parts))

    s = _BRACKET_GROUP.sub(group, s)
    s = escape_html(s)
    s = _BARE_REF.sub(lambda m: (m.group(1) + ref(m.group(2))) if truthy(link(m.group(2))) else m.group(0), s)
    s = _STRONG.sub(lambda m: f"<strong>{m.group(1) if m.group(1) is not None else m.group(2)}</strong>", s)
    s = _EM.sub(lambda m: f"{m.group(1) if m.group(1) is not None else m.group(3)}<em>{m.group(2) if m.group(2) is not None else m.group(4)}</em>", s)
    k = 0
    while k < 3 and "\u0000" in s:
        s = _HELD.sub(lambda h: held_at(h.group(1)), s)
        k += 1
    return s


# ---- numbers in the piece -----------------------------------------------------------------------

_NUMBER = re.compile(
    r"(^|[^A-Za-z0-9_.])([−–-]|\+)?(\$)?(" + D + r"{1,3}(?:," + D + r"{3})+|" + D + r"+)(\." + D + r"+)?("
    + S + r"?%|" + S + r"?pp" + B + r"|" + S + r"?percentage points|th" + B + r"|st" + B + r"|nd" + B + r"|rd" + B + r")?"
)
_BRACKET_REF = re.compile(r"\[[A-Z]{1,2}" + D + r"+[^\]]*\]")
_LETTER_US = re.compile(r"[A-Za-z_]")
_LETTER_END = re.compile(r"[A-Za-z]\Z")
_ZIP = re.compile(r"0" + D + r"{4}\Z")
_YEAR = re.compile(r"(19|20)" + D + r"{2}\Z")
_WORD_PAREN_END = re.compile(r"[A-Za-z0-9_)]\Z")
_ZIP_IN_LINE = re.compile(r"(?<![A-Za-z0-9_.,$])" + D + r"{5}(?![A-Za-z0-9_.,%])")
_HEADER_EDGE = re.compile(r"\A" + S + r"*\||\|" + S + r"*\Z")
_FOUR_LETTERS = re.compile(r"[a-z]{4}", re.I | re.A)
_WORDS = re.compile(r"[a-z]{4,}")
_CELL_SEP = re.compile(S + r"*\|" + S + r"*")
_CONTEXT_EDGE = re.compile(r"\A \| | \| \Z")
_LEADING_DASH = re.compile(r"\A[–-]")

TABLE_STOP = {"below", "above", "prediction", "predicted", "estimate", "estimates", "difference", "measure", "health", "model", "postal", "place", "with", "from", "than", "more", "less", "city", "adult"}


def numbers_in(md: Any) -> list[dict[str, Any]]:
    """Every number the piece prints, with the ids cited in the same block."""
    blocks = _blocks_of(md)
    found: list[dict[str, Any]] = []
    for index, b in enumerate(blocks):
        refs = cited_ids(b["text"])
        # A table's citations usually sit in the line after it.
        if not refs and b["table"]:
            refs = cited_ids(blocks[index + 1]["text"] if index + 1 < len(blocks) else "")
        text = _BRACKET_REF.sub(" ", _prose(b["text"]))
        for m in _NUMBER.finditer(text):
            pre, sign, dollar, whole = m.group(1), m.group(2), m.group(3), m.group(4)
            frac = m.group(5) or ""
            suffix = m.group(6) or ""
            raw = (sign or "") + (dollar or "") + whole + frac + suffix
            after = text[m.end() : m.end() + 1]
            if _LETTER_US.search(after) and not suffix:
                continue
            if _LETTER_END.search(pre):
                continue
            digits = whole.replace(",", "")
            if not frac and not dollar and not suffix and _ZIP.match(digits):
                continue  # a ZIP-style code
            if not frac and not dollar and not suffix and "," not in whole and _YEAR.match(digits):
                continue  # a year
            at = m.start()
            negative = bool(sign) and sign != "+" and not _WORD_PAREN_END.search(text[max(0, at + len(pre) - 1) : at + len(pre)])
            value = to_number(("-" if negative else "") + digits + frac)
            # The identifiers on the same line pin down which held value it is.
            line_start = text.rfind("\n", 0, at + 1) + 1 if at >= 0 else 0
            nl = text.find("\n", at)
            line_end = len(text) if nl < 0 else nl
            line = text[line_start:line_end]
            ids = js.unique(x.group(0) for x in _ZIP_IN_LINE.finditer(line)) if b["table"] else []
            # And the words of its column header and row say what kind of value it is.
            words: list[str] = []
            if b["table"]:
                header = _HEADER_EDGE.sub("", text.split("\n")[0]).split("|")
                column = line[: at - line_start + len(pre)].count("|") - (1 if trim(line).startswith("|") else 0)
                cells = [header[column] if 0 <= column < len(header) else "", *[c for c in line.split("|") if _FOUR_LETTERS.search(c)]]
                words = [w for w in js.unique(_WORDS.findall(" ".join(cells).lower())) if w not in TABLE_STOP]
            found.append(
                {
                    "id": f"N{len(found) + 1}",
                    "text": _LEADING_DASH.sub("−", trim(raw), count=1),
                    "value": value,
                    "digits": len(frac) - 1 if frac else 0,
                    "block": index,
                    "words": words,
                    "context": trim(_CONTEXT_EDGE.sub("", _CELL_SEP.sub(" | ", line))) if b["table"] else _clip_around(b["text"], trim(raw)),
                    "refs": refs,
                    "ids": ids,
                }
            )
    return found


_LINE_SPLIT = re.compile(r"\r?\n")
_HEADING_LINE = re.compile(r"#{1,6}" + S)
_TABLE_SEP_LINE = re.compile(S + r"*\|?" + S + r"*:?-{2,}")


def _blocks_of(md: Any) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    current: list[str] = []
    table = False

    def flush() -> None:
        nonlocal current, table
        if current:
            blocks.append({"text": "\n".join(current), "table": table})
        current = []
        table = False

    for line in _LINE_SPLIT.split(to_string("" if nullish(md) else md)):
        is_table = bool(_TABLE_ROW.match(line))
        if not trim(line) or (current and is_table != table):
            flush()
        if not trim(line):
            continue
        if _HEADING_LINE.match(line):
            flush()
            blocks.append({"text": line, "table": False})
            continue
        if is_table and _TABLE_SEP_LINE.match(line):
            continue
        table = is_table
        current.append(line)
    flush()
    return blocks


_WS_RUN = re.compile(S + "+")


def _clip_around(text: str, needle: str, width: int = 90) -> str:
    flat = _WS_RUN.sub(" ", to_string(text))
    at = u16index(flat, needle)
    if at < 0:
        return u16slice(flat, 0, width * 2)
    start = max(0, at - width)
    end = at + u16len(needle) + width
    return ("…" if start else "") + u16slice(flat, start, end) + ("…" if end < u16len(flat) else "")


def significant(n: Any) -> float:
    """How many significant digits a printed number carries."""
    s = num_str(abs(to_number(get(n, "value"))))
    head = re.sub(r"\A0+", "", s.replace(".", "", 1))
    frac = s.split(".")[1] if "." in s else UNDEF
    return len(head) + js.js_max(0, to_number(get(n, "digits")) - (len(frac) if frac is not UNDEF else 0))


def prints_as(candidate: Any, printed: Any, digits: Any, options: Any = UNDEF) -> bool:
    """Does ``candidate`` print as ``printed`` at the printed precision?"""
    if options is None:
        raise js.JSTypeError("Cannot read properties of null (reading 'magnitude')")
    magnitude = prop(options, "magnitude")
    if magnitude is UNDEF:
        magnitude = False
    if not is_finite(candidate):
        return False
    a = abs(num(candidate)) if truthy(magnitude) else num(candidate)
    b = abs(to_number(printed)) if truthy(magnitude) else to_number(printed)
    return abs(a - b) <= 0.5 * js.js_pow(10, -to_number(digits)) + TOLERANCE


def numbers_in_claim(text: Any) -> list[dict[str, Any]]:
    """Number tokens inside a claim's text, for "this claim carries the number"."""
    return [{"value": n["value"], "digits": n["digits"]} for n in numbers_in(to_string("" if nullish(text) else text))]


# ---- rights -------------------------------------------------------------------------------------

_FEDERAL = re.compile(
    r"(^|\.)(cdc\.gov|census\.gov|nih\.gov|epa\.gov|noaa\.gov|usgs\.gov|bls\.gov|data\.gov|hhs\.gov|cms\.gov|fda\.gov|usda\.gov|ed\.gov|dot\.gov|energy\.gov|nasa\.gov|fema\.gov|hud\.gov|justice\.gov|fbi\.gov|loc\.gov|gao\.gov|congress\.gov|federalregister\.gov|regulations\.gov|whitehouse\.gov|nps\.gov|fws\.gov|osha\.gov|dol\.gov|treasury\.gov|irs\.gov|ssa\.gov|va\.gov|nist\.gov|nsf\.gov|ahrq\.gov|atsdr\.cdc\.gov)\Z",
    re.I | re.A,
)


def suggest_rights(source: Any) -> dict[str, Any]:
    """The agent's suggestion for one source, never a decision."""
    url = get(source, "url")
    host = ""
    try:
        host = url_hostname(to_string("" if nullish(url) else url))
    except ValueError:
        pass
    if host and _FEDERAL.search(host):
        return {"redistribute": True, "licence": "Public domain in the United States (work of the US federal government)", "basis": f"Published on {host}, a US federal government site; 17 U.S.C. §105. Check that the page does not carry third-party material."}
    if _FILE_SCHEME.match(to_string("" if nullish(url) else url)) or not truthy(url):
        return {"redistribute": None, "licence": None, "basis": "A local file. If this notebook produced it, the desk can decide to publish it; if it came from elsewhere, its origin decides."}
    return {"redistribute": None, "licence": None, "basis": "No licence is recorded. Check the publisher’s terms before clearing it."}


def _spread(base: dict[str, Any], d: Any) -> dict[str, Any]:
    out = dict(base)
    if isinstance(d, dict):
        for k, v in entries(d):
            if v is not UNDEF:
                out[k] = v
            else:
                out.pop(k, None)
    elif isinstance(d, str):
        for k, v in entries(d):
            out[k] = v
    elif isinstance(d, list):
        for k, v in entries(d):
            out[k] = v
    return obj_order(out)


def rights_of(rights: Any, id: Any) -> dict[str, Any]:  # noqa: A002
    """One source's standing in the firewall: published in full, or as a pointer and why."""
    d = prop(prop(rights, "sources"), id)
    if not truthy(d) or typeof(prop(d, "redistribute")) != "boolean":
        return {"decided": False, "publish": False, "reason": "redistribution not cleared"}
    if not prop(d, "redistribute"):
        basis = prop(d, "basis")
        return _spread({"decided": True, "publish": False, "reason": f"redistribution refused{': ' + to_string(basis) if truthy(basis) else ''}"}, d)
    return _spread({"decided": True, "publish": True, "reason": None}, d)


def figure_rows(rights: Any, id: Any) -> bool:  # noqa: A002
    """Figure rows are included unless a person chose to withhold them."""
    return not js.strict_eq(prop(prop(prop(rights, "figures"), id), "rows"), "withhold")


# ---- the gate -----------------------------------------------------------------------------------


def _js_iter(v: Any, what: str) -> list[Any]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return list(v)
    raise js.JSTypeError(f"{what} is not iterable")


def gate(args: dict[str, Any]) -> dict[str, Any]:
    """Every reason a release would be refused. ``args`` is ``{piece, claims, projection, figures, rights, requireSignoff}``."""
    piece = get(args, "piece")
    claims = get(args, "claims")
    projection = get(args, "projection")
    figures = get(args, "figures")
    rights = get(args, "rights")
    require_signoff = get(args, "requireSignoff")
    if require_signoff is UNDEF:
        require_signoff = False
    blocks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    text = prop(piece, "text")
    if not nullish(text) and not isinstance(text, str):
        raise js.JSTypeError("piece?.text?.trim is not a function")
    if not truthy(trim(text) if isinstance(text, str) else UNDEF):
        blocks.append({"code": "no-piece", "text": "There is no piece to publish: no accepted projection, no draft and no recorded answer."})
    if not isinstance(claims, list):
        raise js.JSTypeError("claims.map is not a function")
    by_id = JSMap((get(c, "id"), c) for c in claims)
    cited = prop(piece, "cited")
    for id in _js_iter([] if nullish(cited) else cited, "piece?.cited ?? []"):  # noqa: A001
        if not is_claim_id(id):
            continue
        c = by_id.get(id)
        if c is UNDEF:
            blocks.append({"code": "missing-claim", "ref": id, "text": f"The piece cites {to_string(id)}, which the notebook does not have."})
        elif not includes(ESTABLISHED, get(c, "status")):
            blocks.append({"code": "not-established", "ref": id, "text": f"The piece cites {to_string(id)}, which is {to_string(get(c, 'status'))}, not established."})
    if truthy(projection):
        signoff = prop(projection, "signoff")
        if not truthy(prop(signoff, "by")) or not truthy(prop(signoff, "at")):
            blocks.append(obj(("code", "unsigned"), ("ref", get(projection, "id")), ("text", f"Projection {to_string(get(projection, 'id'))} is accepted but nobody has signed it off.")))
    elif truthy(require_signoff):
        blocks.append({"code": "unsigned", "text": "Sign-off was required, and there is no outline with a signed, accepted projection."})
    else:
        warnings.append({"code": "unsigned-draft", "text": "There is no signed projection: the package will say on every page that it is an unsigned draft."})
    for f in _js_iter([] if nullish(figures) else figures, "figures ?? []"):
        if not figure_rows(rights, get(f, "id")):
            continue
        sources = get(f, "sources")
        if not isinstance(sources, list):
            raise js.JSTypeError("f.sources.filter is not a function")
        undecided = [s for s in sources if not rights_of(rights, s)["decided"]]
        if undecided:
            text = f"Figure {to_string(get(f, 'id'))} will publish its rows, but {js.join(undecided, ', ')} {'have' if len(undecided) > 1 else 'has'} no rights decision. Decide, or withhold the rows."
            blocks.append(obj(("code", "figure-rights"), ("ref", get(f, "id")), ("text", text)))
        refused = [s for s in sources if rights_of(rights, s)["decided"] and not truthy(rights_of(rights, s)["publish"])]
        if refused:
            text = f"Figure {to_string(get(f, 'id'))} publishes values derived from {js.join(refused, ', ')}, which may not be redistributed. The rows are derived values, not the source’s bytes; confirm that is acceptable."
            warnings.append(obj(("code", "figure-derived"), ("ref", get(f, "id")), ("text", text)))
    return {"ok": len(blocks) == 0, "blocks": blocks, "warnings": warnings}


# ---- figure statistics --------------------------------------------------------------------------


def _values_of(r: Any) -> Any:
    return get(r, "values")


def figure_statistics(figure: Any, rows: list[Any]) -> list[dict[str, Any]]:
    """The statistics a figure shows, recomputed from its rows."""
    out: list[dict[str, Any]] = []
    metrics = get(figure, "metrics")
    for m in metrics:
        mid, label = get(m, "id"), to_string(get(m, "label"))
        sid = to_string(mid)
        vals = [v for v in (get(_values_of(r), mid) for r in rows) if is_finite(v)]
        out.append({"id": f"{sid}.count", "label": f"{label}: areas with a value", "op": {"op": "count", "metric": mid}, "value": len(vals), "digits": 0})
        q = quantiles(vals, [0.5])
        median = q[0] if q else UNDEF
        out.append(obj(("id", f"{sid}.median"), ("label", f"{label}: median"), ("op", {"op": "median", "metric": mid}), ("value", None if median is UNDEF else median), ("digits", get(m, "digits"))))
        for k, v in enumerate(quantiles(vals, [0.2, 0.4, 0.6, 0.8])):
            out.append(obj(("id", f"{sid}.q{(k + 1) * 20}"), ("label", f"{label}: {(k + 1) * 20}th percentile (map break)"), ("op", {"op": "quantile", "metric": mid, "p": (k + 1) / 5}), ("value", v), ("digits", get(m, "digits"))))
    x = metrics[0] if len(metrics) > 0 else UNDEF
    y = metrics[1] if len(metrics) > 1 else UNDEF
    z = metrics[2] if len(metrics) > 2 else UNDEF
    if truthy(x) and truthy(y):
        xi, yi = get(x, "id"), get(y, "id")
        xl, yl = to_string(get(x, "label")), to_string(get(y, "label"))
        a = association(rows, xi, yi)
        out.append({"id": f"{to_string(xi)}~{to_string(yi)}.n", "label": f"{xl} and {yl}: paired areas", "op": {"op": "count_pairs", "x": xi, "y": yi}, "value": a["n"], "digits": 0})
        out.append({"id": f"{to_string(xi)}~{to_string(yi)}.spearman", "label": f"{xl} and {yl}: Spearman rank correlation", "op": {"op": "spearman", "x": xi, "y": yi}, "value": a["raw"], "digits": 3})
        if truthy(z):
            zi = get(z, "id")
            p = association(rows, xi, yi, zi)
            out.append({"id": f"{to_string(xi)}~{to_string(yi)}|{to_string(zi)}.partial", "label": f"{xl} and {yl}, accounting for {to_string(get(z, 'label'))}: partial rank correlation", "op": {"op": "partial", "x": xi, "y": yi, "control": zi}, "value": p["adjusted"], "digits": 3})
    return out


def matches_where(row: Any, where: Any) -> bool:
    """Does a row pass a derivation's filter? Every key of ``where`` must match."""
    if not truthy(where) or typeof(where) != "object":
        return True
    for k, want in entries(where):
        fields = get(row, "fields")
        if truthy(fields) and js.has_in(k, fields):
            have = get(fields, k)
        elif k in ("id", "label", "region"):
            have = get(row, k)
        else:
            have = prop(prop(row, "values"), k)
        wants = want if isinstance(want, list) else [want]
        h = to_string("" if nullish(have) else have)
        if not any(to_string(w) == h for w in wants):
            return False
    return True


def derive(op: Any, rows: list[Any]) -> Any:
    """Run one recorded derivation over rows ({values: {...}, region})."""
    where = get(op, "where")
    pick = [r for r in rows if matches_where(r, where)] if truthy(where) else rows

    def col(k: Any) -> list[float]:
        return [num(v) for v in (get(get(r, "values"), k) for r in pick) if is_finite(v)]

    name = get(op, "op")
    if js.strict_eq(name, "count"):
        return len(col(get(op, "metric"))) if truthy(get(op, "metric")) else len(pick)
    if js.strict_eq(name, "count_pairs"):
        return association(pick, get(op, "x"), get(op, "y"))["n"]
    if js.strict_eq(name, "sum"):
        s = 0.0
        for v in col(get(op, "metric")):
            s = s + v
        return s
    if js.strict_eq(name, "mean"):
        v = col(get(op, "metric"))
        if not v:
            return None
        s = 0.0
        for x in v:
            s = s + x
        return s / len(v)
    if js.strict_eq(name, "median"):
        q = quantiles(col(get(op, "metric")), [0.5])
        return q[0] if q else None
    if js.strict_eq(name, "quantile"):
        q = quantiles(col(get(op, "metric")), [get(op, "p")])
        return q[0] if q else None
    if js.strict_eq(name, "min"):
        c = col(get(op, "metric"))
        return js.js_min(*c) if c else None
    if js.strict_eq(name, "max"):
        c = col(get(op, "metric"))
        return js.js_max(*c) if c else None
    if js.strict_eq(name, "spearman"):
        return association(pick, get(op, "x"), get(op, "y"))["raw"]
    if js.strict_eq(name, "partial"):
        return association(pick, get(op, "x"), get(op, "y"), get(op, "control"))["adjusted"]
    raise JSError(f'"{to_string(name)}" is not an operation reproduce knows.')


OPERATIONS = ["count", "count_pairs", "sum", "mean", "median", "quantile", "min", "max", "spearman", "partial"]

#: What each operation reads. ``metric`` is optional for count (no metric counts the rows).
OPERATION_ARGS = {"count": ["metric?"], "count_pairs": ["x", "y"], "sum": ["metric"], "mean": ["metric"], "median": ["metric"], "quantile": ["metric", "p"], "min": ["metric"], "max": ["metric"], "spearman": ["x", "y"], "partial": ["x", "y", "control"]}


def fields_of(op: Any) -> list[str]:
    """The fields one derivation reads."""
    return [v for v in (prop(op, k) for k in ("metric", "x", "y", "control")) if isinstance(v, str) and v]


_SOURCE = re.compile(r"(figure|dataset):([a-z0-9][a-z0-9._-]{0,63})\Z")


def source_of(frm: Any) -> dict[str, str] | None:
    """Where a derivation reads from: "figure:<id>" or "dataset:<id>"."""
    m = _SOURCE.match(to_string("" if nullish(frm) else frm))
    return {"kind": m.group(1), "id": m.group(2)} if m else None


def derivation_list(entry: Any) -> list[Any]:
    """A claim's recorded derivations as a list: the record holds one spec or several."""
    xs = entry if isinstance(entry, list) else ([entry] if truthy(entry) else [])
    return [s for s in xs if truthy(s) and typeof(s) == "object" and includes(OPERATIONS, prop(s, "op"))]


VALUE_STATES = {"reported", "derived"}


def dataset_rows(text: Any) -> dict[str, Any]:
    """A pinned release's data.csv as rows a derivation can run over."""
    allrows = [r for r in parse_delimited(text) if len(r) > 1 or truthy(r[0])]
    header = allrows[0] if allrows else []
    body = allrows[1:]
    fields = [h for h in header if not h.endswith("__state")]
    state_at = {f: js.index_of(header, f"{f}__state") for f in fields}
    at: dict[str, int] = {}
    for k, h in enumerate(header):
        at[h] = k
    rows = []
    for r in body:
        raw: dict[str, Any] = {}
        states: dict[str, Any] = {}
        vals: dict[str, Any] = {}
        for f in fields:
            i = at[f]
            cell = r[i] if i < len(r) else ""
            sa = state_at[f]
            if sa >= 0:
                sv = r[sa] if sa < len(r) else ""
                state = sv or "unknown"
            else:
                state = "unknown" if cell == "" else "reported"
            n = math.nan if trim(cell) == "" else to_number(cell)
            if f == "__proto__":
                continue  # assigning __proto__ on a plain object sets no property
            raw[f] = cell
            states[f] = state
            vals[f] = n if state in VALUE_STATES and math.isfinite(n) else None
        rows.append({"fields": obj_order(raw), "states": obj_order(states), "values": obj_order(vals)})
    return {"fields": fields, "stateFields": [f for f in fields if state_at[f] >= 0], "rows": rows}


def run_derivation(spec: Any, sources: Any) -> dict[str, Any]:
    """Run a recorded derivation against its source. ``sources`` maps "figure"/"dataset" to a callable."""
    src = source_of(prop(spec, "from"))
    out: dict[str, Any] = {"value": None, "source": src, "rows": 0, "used": 0, "excluded": {}, "error": None}
    try:
        if not src:
            raise JSError(f'"{to_string(prop(spec, "from"))}" is not a source a derivation can read; use figure:<id> or dataset:<id>')
        if not includes(OPERATIONS, get(spec, "op")):
            raise JSError(f'"{to_string(get(spec, "op"))}" is not an operation reproduce knows.')
        fn = prop(sources, src["kind"])
        rows = UNDEF if nullish(fn) else fn(src["id"])
        if not truthy(rows):
            raise JSError(f"{src['kind']} {src['id']} is not available")
        where = get(spec, "where")
        pick = [r for r in rows if matches_where(r, where)] if truthy(where) else rows
        fields = fields_of(spec)
        out["rows"] = len(pick)
        excluded: dict[str, Any] = {}
        for r in pick:
            missing = [f for f in fields if not is_finite(prop(prop(r, "values"), f))]
            if not missing:
                out["used"] += 1
            else:
                state = prop(prop(r, "states"), missing[0])
                state = "no value" if nullish(state) else state
                k = js.key(state)
                if k == "__proto__":
                    continue
                excluded[k] = excluded.get(k, 0) + 1
        out["excluded"] = obj_order(excluded)
        if not fields:
            out["used"] = len(pick)
        out["value"] = derive(spec, rows)
    except Exception as e:  # JavaScript catches everything here and keeps the message
        out["error"] = str(e)
    return out


_NOT_DIGIT_DOT = re.compile(r"[^0-9.]")


def digits_of(value: Any) -> int:
    """How many decimals a stated value carries ("9.40" → 2)."""
    parts = _NOT_DIGIT_DOT.sub("", to_string("" if nullish(value) else value)).split(".")
    return u16len(parts[1]) if len(parts) > 1 else 0


_DASHES = re.compile("[−–]")
_STRIP = re.compile(r"[$," + WS + r"%]")
_NOT_NUMERIC = re.compile(r"[^0-9.eE+-]")


def stated_number(value: Any) -> Any:
    """A stated number as a number: "9.4%" → 9.4, "−0.032" → -0.032, "$144,280" → 144280."""
    if is_num(value):
        return value
    s = _STRIP.sub("", _DASHES.sub("-", to_string("" if nullish(value) else value)))
    n = to_number(_NOT_NUMERIC.sub("", s))
    return n if s and math.isfinite(n) else None


def agrees(recomputed: Any, published: Any, digits: Any = UNDEF) -> bool:
    """Compare a recomputed value with the published one at the published precision."""
    if nullish(published):
        return nullish(recomputed)
    if not is_finite(recomputed):
        return False
    if is_integer(digits):
        return prints_as(recomputed, published, digits)
    return abs(num(recomputed) - to_number(published)) <= TOLERANCE * js.js_max(1, abs(to_number(published)))


# ---- tables -------------------------------------------------------------------------------------

_NEEDS_QUOTE = re.compile(r'[",\n\r]')
_EDGE_WS = re.compile(r"\A" + S + r"|" + S + r"\Z")


def _csv_cell(v: Any) -> str:
    if nullish(v):
        return ""
    s = js.json_stringify(v) if typeof(v) == "object" else to_string(v)
    if s is UNDEF:
        s = "undefined"
    return '"' + s.replace('"', '""') + '"' if _NEEDS_QUOTE.search(s) or _EDGE_WS.search(s) else s


def to_csv(header: list[Any], rows: list[list[Any]]) -> str:
    return "\n".join(",".join(_csv_cell(v) for v in r) for r in [header, *rows]) + "\n"


def parse_delimited(text: Any, delimiter: Any = ",") -> list[list[str]]:
    """RFC 4180 CSV (or another single-character delimiter) into a list of string lists."""
    rows: list[list[str]] = []
    row: list[str] = []
    cell: list[str] = []
    quoted = False
    s = to_string(text)
    if s.startswith("﻿"):
        s = s[1:]
    units = js.u16units(s)
    delim = delimiter if isinstance(delimiter, str) and len(delimiter) == 1 and ord(delimiter) <= 0xFFFF else None
    i = 0
    n = len(units)
    while i < n:
        c = units[i]
        if quoted:
            if c == '"':
                if i + 1 < n and units[i + 1] == '"':
                    cell.append('"')
                    i += 1
                else:
                    quoted = False
            else:
                cell.append(c)
        elif c == '"' and not cell:
            quoted = True
        elif c == delim:
            row.append(_join_units(cell))
            cell = []
        elif c == "\n" or c == "\r":
            if c == "\r" and i + 1 < n and units[i + 1] == "\n":
                i += 1
            row.append(_join_units(cell))
            rows.append(row)
            row = []
            cell = []
        else:
            cell.append(c)
        i += 1
    if cell or row:
        row.append(_join_units(cell))
        rows.append(row)
    return rows


def _join_units(units: list[str]) -> str:
    s = "".join(units)
    if any(0xD800 <= ord(c) <= 0xDFFF for c in s):
        return s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
    return s


_INT = re.compile(r"-?" + D + r"+\Z")
_LEAD_ZERO = re.compile(r"-?0" + D)
_NUM = re.compile(r"-?(" + D + r"+\.?" + D + r"*|\." + D + r"+)(e[-+]?" + D + r"+)?\Z", re.I | re.A)
_BOOL = re.compile(r"(true|false)\Z", re.I | re.A)
_DATE = re.compile(D + r"{4}-" + D + r"{2}-" + D + r"{2}\Z")


def infer_fields(header: list[Any], rows: list[list[Any]], missing: Any = UNDEF) -> list[dict[str, Any]]:
    """Frictionless field types for each column, from the values present."""
    if missing is UNDEF:
        missing = [""]
    out = []
    for k, name in enumerate(header):
        vals = [to_string(v) for v in (r[k] if k < len(r) else UNDEF for r in rows) if v is not UNDEF and not includes(missing, v)]
        t = "string"
        if vals and all(_INT.match(v) and not _LEAD_ZERO.match(v) for v in vals):
            t = "integer"
        elif vals and all(_NUM.match(v) and not _LEAD_ZERO.match(v) for v in vals):
            t = "number"
        elif vals and all(_BOOL.match(v) for v in vals):
            t = "boolean"
        elif vals and all(_DATE.match(v) for v in vals):
            t = "date"
        out.append({"name": name, "type": t})
    return out


def figure_table(figure: Any, rows: list[Any]) -> dict[str, Any]:
    """The rows of a figure as a table: one line per area, measures as columns."""
    metrics = get(figure, "metrics")
    header = ["id", "label", "region", *[get(m, "id") for m in metrics], "detail", "path"]

    def line(r: Any) -> list[Any]:
        vs = prop(r, "values")
        cells = [get(r, "id"), get(r, "label"), get(r, "region")]
        for m in metrics:
            v = prop(vs, get(m, "id"))
            cells.append(v if is_finite(v) else None)
        detail, path = get(r, "detail"), get(r, "path")
        cells += [None if nullish(detail) else detail, None if nullish(path) else path]
        return [None if c is UNDEF else c for c in cells]

    return {"header": header, "rows": [line(r) for r in rows]}


def figure_rows_from_csv(figure: Any, text: Any) -> list[dict[str, Any]]:
    """Read figure rows back from the CSV written by figure_table."""
    allrows = [r for r in parse_delimited(text) if len(r) > 1 or truthy(r[0])]
    if not allrows:
        return []
    header, rows = allrows[0], allrows[1:]

    def cell(r: list[str], name: Any) -> Any:
        i = js.index_of(header, name)
        return r[i] if 0 <= i < len(r) else UNDEF

    out = []
    for r in rows:
        detail, path = cell(r, "detail"), cell(r, "path")
        vals = js.from_entries((get(m, "id"), None if (cell(r, get(m, "id")) == "" or cell(r, get(m, "id")) is UNDEF) else to_number(cell(r, get(m, "id")))) for m in get(figure, "metrics"))
        out.append(
            obj(
                ("id", cell(r, "id")),
                ("label", cell(r, "label")),
                ("region", cell(r, "region")),
                ("detail", detail if truthy(detail) else UNDEF),
                ("path", path if truthy(path) else UNDEF),
                ("values", vals),
            )
        )
    return out


def reader_reasons(blocks: list[Any]) -> list[str]:
    """The gate's refusals in a stranger's words, with claims that share a reason grouped."""
    unverified = [get(b, "ref") for b in blocks if js.strict_eq(get(b, "code"), "not-established")]
    out = []
    if unverified:
        one = len(unverified) == 1
        out.append(f"{'One claim' if one else f'{len(unverified)} claims'} the piece relies on {'has' if one else 'have'} not been verified by a person in the reporting notebook: {js.join(unverified, ', ')}.")
    for b in blocks:
        code = get(b, "code")
        if js.strict_eq(code, "not-established"):
            continue
        if js.strict_eq(code, "figure-rights"):
            out.append(f"Nobody has yet decided whether the sources under figure {to_string(get(b, 'ref'))} may be republished, so publishing its rows is not cleared.")
        else:
            out.append(get(b, "text"))
    return out
