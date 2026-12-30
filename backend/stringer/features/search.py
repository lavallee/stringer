"""search: fast cross-notebook search across the desk.

Searches every notebook the signed-in person can see: notebook titles, flip pages
(``claims/``, ``questions/``, ``references/``), extraction tables (``story/tables.json``),
and outlines (``story/outline.json``). Never spawns subprocesses and never mutates files.

Reads
  GET /api/desk/search?q=<query>&limit=40   matching items across all visible notebooks
"""
from __future__ import annotations

import os
import re
from typing import Any

from wheelhouse import Context

from ..hub import list_notebooks
from ..people import Membership
from ..store import read_json, story_dir

name = "search"

MAX_LIMIT = 100
DEFAULT_LIMIT = 40
ID_FROM_FILE = re.compile(r"^([A-Z]{1,2}\d+)\b")


def _snippet(text: str, terms: list[str], radius: int = 90) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return ""
    low = clean.lower()
    pos = min((low.find(t) for t in terms if t in low), default=0)
    start = max(0, pos - radius)
    end = min(len(clean), pos + radius + 60)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _matches(haystack: str, terms: list[str]) -> bool:
    low = haystack.lower()
    return all(t in low for t in terms)


def _strip_frontmatter(raw: str) -> tuple[str, str]:
    """Return ``(title_hint, body)`` from a flip Markdown page."""
    title = ""
    body = raw
    if raw.startswith("---\n"):
        end = raw.find("\n---\n", 4)
        if end != -1:
            fm = raw[4:end]
            body = raw[end + 5 :]
            for line in fm.splitlines():
                if line.lower().startswith(("title:", "text:", "question:")):
                    title = line.split(":", 1)[1].strip().strip("'\"")
                    break
    if not title:
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("#"):
                title = s.lstrip("#").strip()
                break
    return title, body


def _scan_dir(root: str, subdir: str, kind: str, screen: str, slug: str, nb_title: str, terms: list[str], hits: list[dict[str, Any]], limit: int) -> None:
    folder = os.path.join(root, subdir)
    if not os.path.isdir(folder):
        return
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return
    for fname in entries:
        if len(hits) >= limit:
            return
        if not fname.endswith(".md"):
            continue
        path = os.path.join(folder, fname)
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                raw = fh.read(32768)
        except OSError:
            continue
        if not _matches(raw, terms):
            continue
        title, body = _strip_frontmatter(raw)
        m = ID_FROM_FILE.match(fname)
        item_id = m.group(1) if m else os.path.splitext(fname)[0]
        hits.append({
            "slug": slug,
            "notebook": nb_title,
            "kind": kind,
            "id": item_id,
            "title": title or item_id,
            "snippet": _snippet(body or raw, terms),
            "screen": screen,
        })


def _scan_tables(root: str, slug: str, nb_title: str, terms: list[str], hits: list[dict[str, Any]], limit: int) -> None:
    data = read_json(os.path.join(story_dir(root), "tables.json"), None)
    if not isinstance(data, dict):
        return
    for table in data.get("tables") or []:
        if len(hits) >= limit:
            return
        if not isinstance(table, dict):
            continue
        tid = str(table.get("id") or "")
        ttitle = str(table.get("title") or tid)
        for row in table.get("rows") or []:
            if len(hits) >= limit:
                return
            if not isinstance(row, dict):
                continue
            cells = row.get("cells") or {}
            blob = " ".join(
                f"{(c or {}).get('value', '')} {(c or {}).get('passage', '')}"
                for c in cells.values()
                if isinstance(c, dict)
            )
            if _matches(f"{ttitle} {blob}", terms):
                hits.append({
                    "slug": slug,
                    "notebook": nb_title,
                    "kind": "table",
                    "id": str(row.get("id") or tid),
                    "title": ttitle,
                    "snippet": _snippet(blob, terms),
                    "screen": "tables",
                })


def search_desk(desk_dir: str, notebooks: list[dict[str, Any]], query: str, *, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
    terms = [t for t in re.split(r"\s+", query.strip().lower()) if t]
    if not terms:
        return []
    cap = max(1, min(limit, MAX_LIMIT))
    hits: list[dict[str, Any]] = []
    for nb in notebooks:
        if len(hits) >= cap:
            break
        slug = str(nb.get("slug") or "")
        title = str(nb.get("title") or slug)
        root = os.path.join(desk_dir, slug)
        if not os.path.isdir(root):
            continue
        if _matches(f"{title} {slug}", terms):
            hits.append({
                "slug": slug,
                "notebook": title,
                "kind": "notebook",
                "id": slug,
                "title": title,
                "snippet": str(nb.get("kind") or "notebook").replace("-", " "),
                "screen": "overview",
            })
        _scan_dir(root, "claims", "claim", "claims", slug, title, terms, hits, cap)
        _scan_dir(root, "questions", "question", "questions", slug, title, terms, hits, cap)
        _scan_dir(root, "references", "source", "sources", slug, title, terms, hits, cap)
        _scan_tables(root, slug, title, terms, hits, cap)
    return hits[:cap]


def register(admin: Any, services: Any) -> None:
    @admin.read("/desk/search")
    async def desk_search(ctx: Context) -> dict[str, Any]:
        query = (ctx.request.query_params.get("q") or "").strip()
        raw_limit = ctx.request.query_params.get("limit") or ""
        limit = int(raw_limit) if raw_limit.isdigit() else DEFAULT_LIMIT
        if len(query) < 2:
            return {"query": query, "hits": []}
        person = services.person(ctx)
        membership = Membership(services.settings.desk)
        notebooks = [nb for nb in list_notebooks(services.settings.desk) if membership.can_see(person, nb["slug"])]
        hits = search_desk(services.settings.desk, notebooks, query, limit=limit)
        return {"query": query, "hits": hits}
