"""Berkeley Protocol custody completeness & source-origin independence audit.

Pure deterministic checks over a flip snapshot's sources (never invents metadata).

Berkeley Protocol minimum capture set mapped to flip's observable source fields:
  1. ``url``         canonical source address / target
  2. ``held``        held raw copy on disk
  3. ``hash``        SHA-256 content hash
  4. ``retrieved``   capture timestamp
  5. ``collector``   actor who captured it
  6. ``method``      capture method / fetcher recorded
  7. ``extracted``   derived text available for exact-passage checks
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

REQUIRED_CHECKS = ("url", "held", "hash", "retrieved", "collector", "method", "extracted")


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def audit_source(source: Mapping[str, Any]) -> dict[str, Any]:
    """Audit one source against the 7 observable custody fields."""
    checks = {
        "url": bool(source.get("url") or source.get("target") or source.get("file")),
        "held": bool(source.get("held") or source.get("raw") or source.get("bytes")),
        "hash": bool(source.get("sha256") or source.get("hash")),
        "retrieved": bool(source.get("retrieved_at") or source.get("retrieved") or source.get("at")),
        "collector": bool(source.get("by") or source.get("collector") or source.get("actor")),
        "method": bool(source.get("method") or source.get("via") or source.get("kind")),
        "extracted": bool(source.get("extracted") or source.get("text_path") or source.get("text")),
    }
    missing = [k for k in REQUIRED_CHECKS if not checks[k]]
    if not missing:
        level = "complete"
    elif checks["held"] and checks["hash"]:
        level = "partial"
    else:
        level = "pointer-only"
    return {
        "id": str(source.get("id") or ""),
        "title": str(source.get("title") or source.get("url") or source.get("id") or ""),
        "level": level,
        "present": len(REQUIRED_CHECKS) - len(missing),
        "total": len(REQUIRED_CHECKS),
        "missing": missing,
    }


def origin_clusters(sources: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Detect groups of sources that share an explicit origin or identical normalized title."""
    by_origin: dict[str, list[str]] = defaultdict(list)
    for s in sources:
        sid = str(s.get("id") or "").strip()
        if not sid:
            continue
        origin = str(s.get("origin") or s.get("canonical_origin") or "").strip().lower()
        if origin:
            by_origin[f"origin:{origin}"].append(sid)
            continue
        title = _norm_title(str(s.get("title") or ""))
        if len(title) >= 18:
            by_origin[f"title:{title}"].append(sid)
    clusters: list[dict[str, Any]] = []
    for key, ids in sorted(by_origin.items()):
        if len(ids) > 1:
            kind, label = key.split(":", 1)
            clusters.append({"kind": kind, "label": label, "sources": ids})
    return clusters


def audit_notebook(sources: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize custody completeness and shared-origin clusters for a set of sources."""
    src_list = [s for s in sources if isinstance(s, Mapping)]
    items = [audit_source(s) for s in src_list]
    counts = {
        "complete": sum(1 for i in items if i["level"] == "complete"),
        "partial": sum(1 for i in items if i["level"] == "partial"),
        "pointer_only": sum(1 for i in items if i["level"] == "pointer-only"),
        "total": len(items),
    }
    clusters = origin_clusters(src_list)
    return {"counts": counts, "sources": items, "shared_origins": clusters}
