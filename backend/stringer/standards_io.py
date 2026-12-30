"""What the standards read and write on disk, kept apart from the pure rules in
``logic/standards.py`` and ``logic/review.py`` (which read no file and no clock).

Reading
  HeldTexts(root, snap)          the injected reader ``assess`` takes: for each source, its held
                                 texts (``texts``): the text flip extracted (``sources/text/<id>.txt``)
                                 and, for an HTML or plain-text raw capture, the capture's own text
                                 (tags, scripts and styles stripped). Extraction can drop words, so
                                 a passage may match either, and the record says which (``held``).
                                 Also claim frontmatter the snapshot omits (``absence``). Files over
                                 ``TEXT_CAP`` read as unreadable. Texts are cached by the held
                                 copy's hash (and the file's size and modification time).
  read_lines(root, rel, offset)  new JSON lines of a drop file under story/ (the agent's file-drops)
  story_inputs(root, snap)       the story records ``assess`` reads, keyed as it expects
                                 (commission, derivations, reader_questions, outline, passages,
                                 settlements, flip_events), and the problems found reading them
  read_passages(root, snap)      the passages recorded for claims. The one place passages are
                                 read, so it can switch to flip's passage pins when flip has them
  load_desk_standards(desk)      the desk's standard set: ``.desk/standards.json`` if there is
                                 one, else ``DEFAULT_STANDARDS``; and its problems
  validate_standards(std)        why a standard set cannot be used (empty when it can)
  validate_commission(c)         why a commission's ``standards`` / ``parties`` cannot be used

Writing (callers hold the notebook's write lock)
  story/passages.json            ``{passages: [{claim, source, text, by, at, held?, caveat?, withdrawn?}]}``
                                 (``docs/standards.md``), one journal row per
                                 change in ``story/journal.jsonl``
  story/settlements.jsonl        append-only rows of ``stringer-settlement/1``
  story/standards-state.json     ``{apply?, by?, at?, rules: {<rule>: switching state}, sample:
                                 {draws, seed?, at?, by?}, proposals: {offset}}``
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import tomllib
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import Any

from .logic import standards as S
from .store import (
    Journal,
    desk_dir,
    dumps_js,
    now_iso,
    read_json,
    story_dir,
    write_json,
)
from .story import story_journal

#: A held file larger than this reads as unreadable here rather than being matched in part.
log = logging.getLogger("stringer.standards")

TEXT_CAP = 8 * 1024 * 1024
#: How many held texts the process keeps in memory, and their total size.
CACHE_ITEMS = 128
CACHE_BYTES = 96 * 1024 * 1024

PASSAGES = "passages.json"
SETTLEMENTS = "settlements.jsonl"
STATE = "standards-state.json"
PROPOSALS = os.path.join("proposals", "passages.jsonl")
DESK_STANDARDS = "standards.json"

_TEXT_MIME = re.compile(r"^(text/|application/(json|xml|csv|x-ndjson|ld\+json|xhtml\+xml)\b)")


def _inside(root: str, rel: Any) -> str | None:
    """The real path of ``rel`` under the notebook, or None if it is outside or missing."""
    if not isinstance(rel, str) or not rel or os.path.isabs(rel):
        return None
    try:
        base = os.path.realpath(root, strict=True)
        path = os.path.realpath(os.path.join(root, rel), strict=True)
    except OSError:
        return None
    return path if path.startswith(base + os.sep) and os.path.isfile(path) else None


class _TextCache:
    """Held texts by (held copy hash, file, size, mtime); least recently used out first."""

    def __init__(self) -> None:
        self.items: OrderedDict[tuple, str | None] = OrderedDict()
        self.size = 0
        self.lock = threading.Lock()

    def get(self, key: tuple) -> tuple[bool, str | None]:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return True, self.items[key]
        return False, None

    def put(self, key: tuple, text: str | None) -> None:
        with self.lock:
            if key in self.items:
                return
            self.items[key] = text
            self.size += len(text or "")
            while self.items and (len(self.items) > CACHE_ITEMS or self.size > CACHE_BYTES):
                _, old = self.items.popitem(last=False)
                self.size -= len(old or "")


TEXTS = _TextCache()


def _decode_text(data: bytes) -> str | None:
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


class _Visible(HTMLParser):
    """The text a browser would show of an HTML page: no tags, scripts, styles or templates;
    every tag a word break, block-level tags a line break."""

    SKIP = frozenset({"script", "style", "noscript", "template", "svg"})
    BLOCK = frozenset({"p", "div", "br", "li", "tr", "table", "section", "article", "header", "footer", "h1", "h2", "h3",
                       "h4", "h5", "h6", "ul", "ol", "dl", "dt", "dd", "blockquote", "pre", "hr", "title", "main", "nav"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.skipping += 1
        self.out.append("\n" if tag in self.BLOCK else " ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1
        self.out.append("\n" if tag in self.BLOCK else " ")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.out.append(re.sub(r"\s+", " ", data))  # as a browser shows it: line breaks come from tags


def visible_text(html: str) -> str:
    """An HTML page's visible text, whitespace collapsed (runs of spaces to one, of lines to one)."""
    parser = _Visible()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # a page the parser chokes on keeps what it read so far
        log.debug("an HTML capture could not be read to its end", exc_info=True)
    text = re.sub(r"[^\S\n]+", " ", "".join(parser.out))
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def _looks_html(text: str, mime: str) -> bool:
    if mime.startswith(("text/html", "application/xhtml")):
        return True
    head = text[:2048].lstrip().lower()
    return head.startswith(("<!doctype html", "<html")) or ("<body" in head and "</" in head)


def _raw_texts(raw: str, mime: str) -> list[tuple[str, str]]:
    """The held texts of a raw capture: a capture document's own ``text`` and the visible text of
    its ``html``; an HTML page's visible text; or a plain-text file as it is."""
    if raw.lstrip().startswith("{"):
        try:
            doc = json.loads(raw)
        except ValueError:
            doc = None
        if isinstance(doc, dict):
            out = []
            inner, page = doc.get("text"), doc.get("html")
            if isinstance(inner, str) and inner.strip():
                out.append(("capture-text", inner))
            if isinstance(page, str) and page.strip():
                shown = visible_text(page)
                if shown:
                    out.append(("capture-page", shown))
            return out or [("capture", raw)]
    if _looks_html(raw, mime):
        shown = visible_text(raw)
        return [("capture-page", shown)] if shown else []
    return [("capture", raw)]


#: Where the held texts of one source are joined for ``HeldTexts.text``: a word no quotation
#: carries, so a passage can match inside one held text but never across two.
BOUNDARY = "\n\n\u2029heldtextboundaryzq\u2029\n\n"

#: What each held text is, in the words a passage record and a refusal use.
HELD_NAMES = {
    "extraction": "the text flip extracted (sources/text), a derivative of the capture",
    "capture-text": "the capture's own text",
    "capture-page": "the visible text of the captured page",
    "capture": "the held file as captured",
}


class HeldTexts:
    """The reader ``assess`` is given: held texts by source id, and claim frontmatter.

    A source can have more than one held text (``texts``): the text flip extracted and, for an
    HTML or plain-text raw capture, the raw capture's own text. Extraction can drop words the
    capture has (an HTML table's column, say), so a passage may match either; ``match`` says which
    it matched. ``text`` is every held text of the source joined at ``BOUNDARY``, so the standards'
    word-for-word checks accept a passage that is in any one of them and never one that runs
    across two."""

    def __init__(self, root: str, snap: Mapping[str, Any], *, cap: int = TEXT_CAP) -> None:
        self.root = root
        self.cap = cap
        self.sources = {s.get("id"): s for s in snap.get("sources") or [] if isinstance(s, Mapping)}
        self.claims = {c.get("id"): c for c in snap.get("claims") or [] if isinstance(c, Mapping)}
        self.why: dict[str, str] = {}  # source id -> why no text could be read
        self.too_large: set[str] = set()  # sources whose only held copies are over the cap
        self._held: dict[str, list[tuple[str, str]]] = {}

    def where(self, source_id: str) -> tuple[str | None, str]:
        """The file read first for a source's held text, and which kind it is (``text`` or ``raw``)."""
        s = self.sources.get(source_id) or {}
        extracted = _inside(self.root, s.get("text"))
        if extracted:
            return extracted, "text"
        raw = _inside(self.root, s.get("local"))
        return raw, "raw"

    def _read(self, s: Mapping[str, Any], path: str, kind: str) -> tuple[list[tuple[str, str]] | None, str | None]:
        """One file's held texts (cached), or None and why."""
        mime = str(((s.get("custody") or {}).get("mime")) or "")
        sid = str(s.get("id"))
        if kind == "raw" and mime and not _TEXT_MIME.match(mime):
            return None, f"the held copy is {mime}, not text; extract it (flip extract {sid})"
        try:
            st = os.stat(path)
        except OSError:
            return None, "the held copy could not be read"
        if st.st_size > self.cap:
            return None, f"the held copy is larger than {self.cap // (1024 * 1024)} MB, too large to check word for word"
        key = (str((s.get("custody") or {}).get("sha256") or ""), path, st.st_size, st.st_mtime_ns, kind)
        hit, cached = TEXTS.get(key)
        if hit:
            texts = json.loads(cached) if cached is not None else None
        else:
            try:
                with open(path, "rb") as handle:
                    data = handle.read(self.cap + 1)
            except OSError:
                data = None
            if data is None:
                texts = None
            elif kind == "text":
                texts = [["extraction", data.decode("utf-8", errors="replace")]]
            else:
                raw = _decode_text(data)
                texts = [list(t) for t in _raw_texts(raw, mime)] if raw is not None else None
            TEXTS.put(key, json.dumps(texts) if texts is not None else None)
        if not texts:
            return None, f"the held bytes are not text; extract it (flip extract {sid})"
        return [(str(n), str(t)) for n, t in texts], None

    def texts(self, source_id: str) -> list[tuple[str, str]]:
        """Every held text of a source, as ``[(name, text)]`` (names in ``HELD_NAMES``), the
        extraction first. Empty when there is none, with why in ``self.why``."""
        if source_id in self._held:
            return self._held[source_id]
        s = self.sources.get(source_id)
        out: list[tuple[str, str]] = []
        if s is None:
            self.why[source_id] = "not a source of this notebook"
        else:
            extracted = _inside(self.root, s.get("text"))
            raw = _inside(self.root, s.get("local"))
            why = None
            if extracted:
                got, why = self._read(s, extracted, "text")
                out += got or []
            if raw:
                got, raw_why = self._read(s, raw, "raw")
                seen = {t.strip() for _, t in out}
                out += [(n, t) for n, t in got or [] if t.strip() not in seen]
                why = why or raw_why
            if not extracted and not raw:
                why = "no extracted text and no held bytes"
            if not out:
                self.why[source_id] = why or "the held copy could not be read"
                if why and "too large to check" in why:
                    self.too_large.add(source_id)
        self._held[source_id] = out
        return out

    def text(self, source_id: str) -> str | None:
        texts = self.texts(source_id)
        return BOUNDARY.join(t for _, t in texts) if texts else None

    def match(self, source_id: str, quote: str) -> str | None:
        """The name of the first held text the quotation is in, word for word, or None."""
        return next((n for n, t in self.texts(source_id) if S.quote_matches(quote, t)), None)

    def claim_page(self, claim_id: str) -> Mapping | None:
        c = self.claims.get(claim_id) or {}
        path = _inside(self.root, c.get("path"))
        if path is None:
            return None
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                head = handle.read(64 * 1024)
        except OSError:
            return None
        return frontmatter(head) or None


def frontmatter(text: str) -> dict[str, Any]:
    """The claim frontmatter keys the snapshot omits (today: ``absence``), read without YAML."""
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    lines = parts[1].splitlines()
    out: dict[str, Any] = {}
    for i, line in enumerate(lines):
        if line.startswith("absence:"):
            absence: dict[str, Any] = {"surfaces": []}
            for sub in lines[i + 1:]:
                if not sub.startswith(" "):
                    break
                s = sub.strip()
                if s.startswith("scope:"):
                    absence["scope"] = s.split(":", 1)[1].strip().strip("'\"")
                elif s.startswith("- "):
                    absence["surfaces"].append(s[2:].strip().strip("'\""))
            if not absence["surfaces"]:
                absence.pop("surfaces")
            out["absence"] = absence
    return out


# --- story records ---------------------------------------------------------------------------

def _file(root: str, name: str) -> str:
    return os.path.join(story_dir(root), name)


def _read(root: str, name: str, fallback: Any, problems: list[str] | None = None) -> Any:
    try:
        value = read_json(_file(root, name), fallback)
    except (ValueError, OSError) as error:
        if problems is not None:
            problems.append(f"story/{name} cannot be read: {error}")
        return fallback
    return fallback if value is None else value


def read_passages(root: str, snap: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The passages recorded for claims, as ``assess`` reads them: ``{passages: [...]}``.

    Today these are stringer's own record, ``story/passages.json``. When flip can pin a passage
    in any source, this is the one function to change: it would read the pins from the snapshot
    (``snap``) and return the same shape."""
    value = _read(root, PASSAGES, {"passages": []})
    rows = value.get("passages") if isinstance(value, dict) else None
    return {"passages": [p for p in rows if isinstance(p, dict)] if isinstance(rows, list) else []}


def read_lineage(root: str, problems: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """What a family-history notebook concludes, by the claim each conclusion states: its parent
    links, and the identities that say two records are about one person. The genealogy pack owns
    ``genealogy/relationships`` and ``genealogy/identities``; this only reads them. Empty for any
    other notebook."""
    out: dict[str, dict[str, Any]] = {}
    for kind in LINEAGE:
        folder = os.path.join(root, "genealogy", kind)
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not name.endswith(".toml"):
                continue
            try:
                with open(os.path.join(folder, name), "rb") as f:
                    row = tomllib.load(f)
            except (OSError, tomllib.TOMLDecodeError) as error:
                if problems is not None:
                    problems.append(f"genealogy/{kind}/{name} cannot be read: {error}")
                continue
            if not row.get("claim"):
                continue
            if kind == "identities":
                cited = [str(s) for r in row.get("record") or [] for s in r.get("sources") or []] + [str(s) for s in row.get("sources") or []]
                grade, conflicts = row.get("conclusion"), "none"
            elif row.get("type") == "parent":
                cited = [str(c.get("source")) for c in row.get("citation") or [] if c.get("evidence") != "negative"]
                grade, conflicts = row.get("grade"), row.get("conflicts", "none")
            else:
                continue
            out[str(row["claim"])] = {"id": row.get("id"), "grade": grade, "conflicts": conflicts,
                                      "sources": list(dict.fromkeys(cited))}
    return out


def settlement_rows(root: str) -> list[dict[str, Any]]:
    return [r for r in Journal(_file(root, SETTLEMENTS)).read() if isinstance(r, dict)]


def append_settlements(root: str, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Append rows to ``story/settlements.jsonl``, stamping ``at`` where the logic left it empty."""
    out = []
    path = _file(root, SETTLEMENTS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="") as handle:
        for r in rows:
            row = dict(r)
            if not row.get("at"):
                row["at"] = now_iso()
            handle.write(dumps_js(row) + "\n")
            out.append(row)
    return out


def read_state(root: str) -> dict[str, Any]:
    value = _read(root, STATE, {})
    return value if isinstance(value, dict) else {}


def write_state(root: str, state: Mapping[str, Any]) -> None:
    write_json(_file(root, STATE), dict(state))


def story_inputs(root: str, snap: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Everything ``assess`` reads besides the snapshot and the held texts, and what could not
    be read. A commission that cannot be parsed is a problem, not an empty commission: it may
    carry tightenings that would otherwise be silently dropped."""
    problems: list[str] = []
    commission = _read(root, "commission.json", None, problems)
    story = {
        "commission": commission if isinstance(commission, dict) else None,
        "derivations": _read(root, "derivations.json", {"derivations": {}}),
        "reader_questions": _read(root, "reader-questions.json", {"questions": []}),
        "outline": _read(root, "outline.json", {"projections": []}),
        "passages": read_passages(root, snap),
        "lineage": read_lineage(root, problems),
        "settlements": settlement_rows(root),
        "flip_events": list(snap.get("events") or []),
    }
    if commission is not None and not isinstance(commission, dict):
        problems.append("story/commission.json is not an object")
    problems += validate_commission(story["commission"])
    return story, problems


def fingerprint(root: str, extra: Iterable[str] = ()) -> tuple:
    """What, besides the snapshot, an assessment depends on: the story files' sizes and times."""
    names = ("commission.json", "derivations.json", "reader-questions.json", "outline.json", PASSAGES, SETTLEMENTS, STATE)
    out = []
    folders = [os.path.join(root, "genealogy", kind) for kind in LINEAGE]
    links = [os.path.join(d, n) for d in folders if os.path.isdir(d) for n in sorted(os.listdir(d))]
    for path in [*(_file(root, n) for n in names), *links, *extra]:
        try:
            st = os.stat(path)
            out.append((path, st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((path, None, None))
    return tuple(out)


# --- validation -------------------------------------------------------------------------------

LINEAGE = ("relationships", "identities")  # under genealogy/, in a family-history notebook
RULES = ("grade", "background", "document", "number", "quotation")


def validate_standards(std: Any) -> list[str]:
    """Why a standard set cannot be applied. Settling under a set nobody can read back is not
    settling by standard, so a malformed set stops every settlement."""
    if not isinstance(std, Mapping):
        return ["the standard set is not an object"]
    errs: list[str] = []
    if std.get("schema") != "stringer-standards/1":
        errs.append('the standard set is not "stringer-standards/1"')
    if not isinstance(std.get("id"), str) or not std.get("id"):
        errs.append("the standard set has no id")
    if not isinstance(std.get("version"), int) or isinstance(std.get("version"), bool):
        errs.append("the standard set has no whole-number version")
    rules = std.get("rules")
    if not isinstance(rules, Mapping):
        return [*errs, "the standard set has no rules"]
    for name in RULES:
        r = rules.get(name)
        if not isinstance(r, Mapping):
            errs.append(f"rule {name} is missing")
            continue
        if r.get("id") != name or not isinstance(r.get("version"), int) or isinstance(r.get("version"), bool):
            errs.append(f"rule {name} has no id and version")
        if not isinstance(r.get("says"), str) or not r["says"].strip():
            errs.append(f"rule {name} does not say in words what it settles")
        if not isinstance(r.get("enabled", True), bool):
            errs.append(f"rule {name}: enabled is not true or false")
    for key in ("load_bearing", "always_person"):
        if not isinstance(std.get(key), Mapping):
            errs.append(f"{key} is missing")
    cap = (std.get("queue") or {}).get("cap") if isinstance(std.get("queue"), Mapping) else None
    if not isinstance(cap, int) or isinstance(cap, bool) or cap < 1:
        errs.append("queue.cap is not a positive whole number")
    sample = std.get("sample")
    if not isinstance(sample, Mapping):
        errs.append("sample is missing")
    else:
        for k in ("rate", "tightened", "reduced", "floor"):
            v = sample.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 1:
                errs.append(f"sample.{k} is not a rate between 0 and 1")
        m = sample.get("minimum")
        if not isinstance(m, int) or isinstance(m, bool) or m < 0:
            errs.append("sample.minimum is not a whole number")
    if std.get("thin_evidence", "default") not in ("default", "exception"):
        errs.append("thin_evidence is neither default nor exception")
    return errs


def validate_commission(commission: Any) -> list[str]:
    """Why a commission's overrides cannot be read. A change that would loosen the desk's
    standard is not a problem here: ``effective`` refuses it, lists it, and keeps the desk's."""
    if not isinstance(commission, Mapping):
        return []
    errs: list[str] = []
    over = commission.get("standards")
    if over is not None and not isinstance(over, Mapping):
        errs.append("the commission's standards are not an object")
    for key in ("parties", "adverse_parties"):
        v = commission.get(key)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)):
            errs.append(f"the commission's {key} is not a list of names")
    return errs


def load_desk_standards(desk: str) -> tuple[dict[str, Any], list[str], str]:
    """The desk's standard set, its problems, and where it came from."""
    path = os.path.join(desk_dir(desk), DESK_STANDARDS)
    try:
        value = read_json(path, None)
    except (ValueError, OSError) as error:
        return dict(S.DEFAULT_STANDARDS), [f".desk/{DESK_STANDARDS} cannot be read: {error}"], f".desk/{DESK_STANDARDS}"
    if value is None:
        return dict(S.DEFAULT_STANDARDS), [], "built in"
    return value if isinstance(value, dict) else {}, validate_standards(value), f".desk/{DESK_STANDARDS}"


# --- passages ---------------------------------------------------------------------------------

def nearest_miss(text: str, held: str | None) -> dict[str, Any]:
    """Where a proposed passage comes closest to the held copy: the longest run of its words that
    appears there in order, the share of its words that run covers, and the held words around it."""
    if not held:
        return {"matched_words": 0, "of": len(S.words(text)), "share": 0.0, "held": None}
    want = S.words(text)
    hay = S.words(held)
    if not want or not hay:
        return {"matched_words": 0, "of": len(want), "share": 0.0, "held": None}
    m = SequenceMatcher(None, want, hay, autojunk=False).find_longest_match(0, len(want), 0, len(hay))
    start = max(0, m.b - m.a)
    window = hay[start:start + len(want) + 4]
    return {"matched_words": m.size, "of": len(want), "share": round(m.size / len(want), 2),
            "first_missing": want[m.a + m.size] if m.a + m.size < len(want) else (want[m.a - 1] if m.a else None),
            "held": " ".join(window) if m.size else None}


class PassageRefused(ValueError):
    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.detail = detail or {}


def match_passage(snap: Mapping[str, Any], reader: HeldTexts, claim: Any, source: Any, text: Any) -> tuple[str, str]:
    """The passage's text and the held text it matched (a name in ``HELD_NAMES``), if it can be
    recorded for this claim; or ``PassageRefused`` saying why."""
    if not isinstance(claim, str) or not re.fullmatch(r"C\d+", claim):
        raise PassageRefused("Name the claim (C…).")
    if not isinstance(source, str) or not re.fullmatch(r"[A-Z]{1,2}\d+", source):
        raise PassageRefused("Name the source (A…).")
    if not isinstance(text, str) or not text.strip():
        raise PassageRefused("Give the passage's exact words.")
    if len(text) > 20000:
        raise PassageRefused("A passage is a passage: at most 20,000 characters.")
    if not any(c.get("id") == claim for c in snap.get("claims") or []):
        raise PassageRefused(f"{claim} is not a claim in this notebook.")
    if not any(s.get("id") == source for s in snap.get("sources") or []):
        raise PassageRefused(f"{source} is not a source in this notebook.")
    texts = reader.texts(source)
    if not texts:
        raise PassageRefused(f"There is no readable held copy of {source} to check the passage against: "
                             f"{reader.why.get(source, 'it could not be read')}.")
    held = reader.match(source, text)
    if held is None:
        misses = [nearest_miss(text, t) for _, t in texts]
        miss = max(misses, key=lambda m: m["matched_words"])
        where = "the held copy" if len(texts) == 1 else f"any of the {len(texts)} held texts"
        raise PassageRefused(f"The passage is not word for word in {where} of {source}: the longest run found is "
                             f"{miss['matched_words']} of its {miss['of']} words.", {"nearest": miss})
    return text.strip(), held


def check_passage(snap: Mapping[str, Any], reader: HeldTexts, claim: Any, source: Any, text: Any) -> str:
    """The passage's text if it can be recorded for this claim, or ``PassageRefused`` saying why."""
    return match_passage(snap, reader, claim, source, text)[0]


def add_passage(root: str, *, claim: str, source: str, text: str, by: str, via: str | None = None,
                caveat: str | None = None, held: str | None = None) -> tuple[dict[str, Any], bool]:
    """Record a checked passage (the caller has checked it and holds the write lock). Returns the
    record and whether it is new; the same words for the same claim and source are kept once
    (unless they now come with a caveat they did not have). A ``caveat`` says the passage
    supports only part of the claim; the claim then goes to a person. ``held`` names the held
    text it matched (``HELD_NAMES``): a passage matched in the extraction rests on a derivative
    of the capture, one matched in the capture rests on the capture itself."""
    record = read_passages(root)
    rows = record["passages"]
    caveat = caveat.strip()[:1000] if isinstance(caveat, str) and caveat.strip() else None
    same = next((p for p in rows if p.get("claim") == claim and p.get("source") == source and not p.get("withdrawn")
                 and S.words(p.get("text") or "") == S.words(text) and (p.get("caveat") or not caveat)), None)
    if same is not None:
        return same, False
    row = {"claim": claim, "source": source, "text": text, "by": by, "at": now_iso(), **({"held": held} if held else {}),
           **({"caveat": caveat} if caveat else {})}
    write_json(_file(root, PASSAGES), {"passages": [*rows, row]})
    story_journal(root).append(by, "passage.record", {"claim": claim, "source": source, "words": len(S.words(text)),
                                                       **({"held": held} if held else {}),
                                                       **({"via": via} if via else {}), **({"caveat": caveat} if caveat else {})})
    return row, True


def read_lines(root: str, rel: str, offset: int) -> tuple[list[tuple[int, Any]], int]:
    """New complete JSON lines of a drop file under ``story/`` after ``offset``: ``[(line start,
    parsed or None)]`` and the new offset. A file that shrank was rewritten, so it is read again
    from the start (what was already recorded is then kept once)."""
    path = _file(root, rel)
    try:
        size = os.path.getsize(path)
    except OSError:
        return [], 0
    if size < offset:
        offset = 0
    if size == offset:
        return [], offset
    with open(path, "rb") as handle:
        handle.seek(offset)
        data = handle.read(min(size - offset, 16 * 1024 * 1024))
    end = data.rfind(b"\n")
    if end < 0:
        return [], offset  # a line still being written
    out = []
    pos = offset
    for line in data[:end + 1].split(b"\n")[:-1]:
        start = pos
        pos += len(line) + 1
        if not line.strip():
            continue
        try:
            out.append((start, json.loads(line.decode("utf-8", errors="replace"))))
        except ValueError:
            out.append((start, None))
    return out, offset + end + 1


def read_proposals(root: str, offset: int) -> tuple[list[tuple[int, Any]], int]:
    """New complete lines of ``story/proposals/passages.jsonl`` after ``offset`` (``read_lines``)."""
    return read_lines(root, PROPOSALS, offset)


def proposals_size(root: str) -> int:
    try:
        return os.path.getsize(_file(root, PROPOSALS))
    except OSError:
        return 0


def claim_fingerprint(snap: Mapping[str, Any], story: Mapping[str, Any], claim_id: str) -> str:
    """What a claim rests on: its words, its citations, its passages and its derivation. A refused
    settlement is not tried again until this changes."""
    c = next((x for x in snap.get("claims") or [] if x.get("id") == claim_id), None) or {}
    passages = sorted((p.get("source") or "", p.get("text") or "", p.get("caveat") or "") for p in (story.get("passages") or {}).get("passages") or []
                      if p.get("claim") == claim_id and not p.get("withdrawn"))
    derivation = ((story.get("derivations") or {}).get("derivations") or {}).get(claim_id)
    body = {"text": c.get("text"), "sources": c.get("sources"), "about": c.get("about"), "value": c.get("value"),
            "passages": passages, "derivation": derivation}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:16]
