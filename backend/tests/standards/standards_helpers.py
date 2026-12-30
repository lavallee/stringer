"""Builders for synthetic notebooks, and the loader for the invented desk (``make_fixtures.py``)."""

from __future__ import annotations

import gzip
import json
from functools import cache
from pathlib import Path

from stringer.logic import standards as S

FIXTURES = Path(__file__).parent / "fixtures"
NOTEBOOKS = sorted(p.name for p in FIXTURES.iterdir() if (p / "snapshot.json").is_file())


def source(sid: str, *, independence="independent", basis="official-record", method="read the document",
           url=None, sha=None, kind=None, fidelity="text-only", base_defined=True, status="captured", **extra) -> dict:
    s = {
        "id": sid, "title": f"Source {sid}", "kind": kind, "url": url or f"https://example-{sid.lower()}.org/doc",
        "status": status, "capture_fidelity": fidelity, "independence": independence, "freshness": "fresh",
        "support": {"basis": basis, "method": method, "base_defined": base_defined}, "notes": "",
        "custody": {"sha256": sha or f"sha-{sid}", "strategy": "http-get"}, "cited_by": [], "read_by": [],
    }
    s.update(extra)
    s["grade"] = extra.get("grade") or S.derive_grade(s)
    return s


def claim(cid: str, text: str, *, sources=(), about=(), status="asserted", load_bearing=False, value=None,
          tests=(), stances=(), rivals=(), verified=(), derives_from=(), notes="", exposure="bent") -> dict:
    return {
        "id": cid, "text": text, "status": status, "load_bearing": load_bearing,
        "sources": list(sources), "about": list(about),
        "citations": [{"ref": i, "role": "evidence"} for i in sources] + [{"ref": i, "role": "subject"} for i in about],
        "corroboration": None if about and not sources else len(sources), "exposure": exposure, "value": value,
        "unit": None, "notes": notes, "stances": list(stances), "rivals": list(rivals), "tests": list(tests),
        "verified": list(verified), "derives_from": list(derives_from), "path": f"claims/{cid.lower()}.md",
    }


def snap(claims=(), sources=(), *, kind="pursuit", questions=()) -> dict:
    return {"schema": "flip-snapshot/1", "notebook": {"slug": "test", "kind": kind, "uid": "nb-test"},
            "sources": list(sources), "claims": list(claims), "questions": list(questions),
            "decisions": [], "commissions": [], "passed": [], "leads": []}


def one(assessments, item: str) -> S.Assessment:
    return next(a for a in assessments if a.item == item)


def check(a: S.Assessment, name: str) -> S.Check:
    return next(c for c in a.checks if c.name == name)


@cache
def load(slug: str) -> tuple[dict, dict, S.MappingReader]:
    d = FIXTURES / slug
    snapshot = json.loads((d / "snapshot.json").read_text())
    texts = json.loads(gzip.decompress((d / "texts.json.gz").read_bytes()))
    pages = json.loads((d / "claim_pages.json").read_text())
    story = json.loads((d / "story.json").read_text())
    story["flip_events"] = json.loads((d / "events.json").read_text())
    return snapshot, story, S.MappingReader(texts, pages)


def assess_notebook(slug: str, **kw):
    snapshot, story, reader = load(slug)
    return S.assess(snapshot, story, reader=reader, **kw)
