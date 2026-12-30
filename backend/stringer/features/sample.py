"""sample: seed a self-contained sample notebook so anyone can explore Stringer in one click.

Everything in the sample notebook is created strictly through the ``flip`` CLI (``new``,
``add-source``, ``claim add``) plus Stringer's own ``story/tables.json`` and ``story/journal.jsonl``,
so it obeys every custody and attribution rule.

Commands (POST /api/commands/<name>)
  sample-notebook  {slug?}  Create a starter sample notebook on the desk and return ``{slug}``.
"""
from __future__ import annotations

import os
import re
import tempfile
from datetime import UTC, datetime
from typing import Any

from wheelhouse import Context

from ..flip import FlipError
from ..store import story_dir, write_json
from ..story import story_journal

name = "sample"

SAMPLE_TITLE = "Did the municipal solar programme cut school electricity bills?"
SAMPLE_SOURCES = [
    (
        "school-energy-report-2025.md",
        "# Municipal School Energy Report (FY 2025)\n\n"
        "Between January 2024 and December 2025, twelve public elementary schools installed rooftop\n"
        "solar arrays under the City Clean Energy Bond. Audited utility ledgers show combined\n"
        "electricity spending across the twelve schools fell from $1.42 million in FY 2023 to\n"
        "$980,000 in FY 2025, a reduction of 31 percent.\n",
        "Official annual energy audit for the 12 participating schools.",
    ),
    (
        "facilities-maintenance-memo.md",
        "# Facilities Maintenance Memo — Inverter Downtime\n\n"
        "Two schools (Northside Elementary and Cedar Park) experienced inverter outages lasting\n"
        "six weeks during Q2 2025. Warranty repairs were covered by the contractor at no cost to\n"
        "the district, though Northside's savings were 14 percent below initial projections.\n",
        "Internal facilities memo noting Q2 inverter downtime at two sites.",
    ),
]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _extract_id(output: str, fallback: str) -> str:
    m = re.search(r"\b([A-Z]{1,2}\d+)\b", output)
    return m.group(1) if m else fallback


def register(admin: Any, services: Any) -> None:
    @admin.command("sample-notebook")
    async def sample_notebook(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        base_slug = re.sub(r"[^a-z0-9-]+", "-", str(body.get("slug") or "sample-solar-schools").lower()).strip("-")[:40] or "sample-solar-schools"
        slug = base_slug
        n = 2
        while os.path.exists(os.path.join(services.settings.desk, slug)):
            slug = f"{base_slug}-{n}"
            n += 1
        dest = os.path.join(services.settings.desk, slug)

        try:
            await services.flip.bare(
                ["--actor", ctx.actor, "new", slug, "--kind", "pursuit", "--title", SAMPLE_TITLE, "--dest", dest],
                cwd=services.settings.desk,
            )
        except FlipError as error:
            raise admin.Invalid(error.message) from None

        source_ids: list[str] = []
        with tempfile.TemporaryDirectory(prefix="stringer-sample-") as tmpdir:
            for idx, (filename, content, note) in enumerate(SAMPLE_SOURCES, start=1):
                path = os.path.join(tmpdir, filename)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(content)
                try:
                    out = await services.flip.run(dest, ["add-source", path, "--kind", "file", "--note", note, "--extract"], actor=ctx.actor)
                    source_ids.append(_extract_id(out, f"A{idx}"))
                except FlipError:
                    source_ids.append(f"A{idx}")

        s1 = source_ids[0] if source_ids else "A1"
        s2 = source_ids[1] if len(source_ids) > 1 else s1

        for claim_text, src, lb in [
            ("Combined electricity spending across the twelve participating schools fell from $1.42 million in FY 2023 to $980,000 in FY 2025 (a 31% reduction).", s1, True),
            ("Two schools (Northside Elementary and Cedar Park) had six-week inverter outages in Q2 2025, leaving Northside 14% below projected savings.", s2, False),
        ]:
            argv = ["claim", "add", claim_text, "--source", src]
            if lb:
                argv.append("--load-bearing")
            try:
                await services.flip.run(dest, argv, actor=ctx.actor)
            except FlipError:
                pass

        now = _now()
        write_json(
            os.path.join(story_dir(dest), "tables.json"),
            {
                "tables": [
                    {
                        "id": "TB1",
                        "title": "School solar findings",
                        "description": "Key metrics and caveats extracted from the sample records.",
                        "columns": [
                            {"id": "scope", "label": "Scope", "kind": "text"},
                            {"id": "metric", "label": "Reported figure", "kind": "text"},
                            {"id": "caveat", "label": "Caveat", "kind": "text"},
                        ],
                        "rows": [
                            {
                                "id": "TR1",
                                "source": s1,
                                "cells": {
                                    "scope": {"value": "12 elementary schools"},
                                    "metric": {"value": "31% bill reduction ($1.42M to $980k)", "passage": "fell from $1.42 million in FY 2023 to $980,000 in FY 2025"},
                                    "caveat": {"value": "Covers FY 2023 vs FY 2025"},
                                },
                                "by": ctx.actor,
                                "at": now,
                            },
                            {
                                "id": "TR2",
                                "source": s2,
                                "cells": {
                                    "scope": {"value": "Northside & Cedar Park"},
                                    "metric": {"value": "6-week inverter outage (14% below projection)", "passage": "inverter outages lasting six weeks during Q2 2025"},
                                    "caveat": {"value": "Repairs covered under warranty"},
                                },
                                "by": ctx.actor,
                                "at": now,
                            },
                        ],
                        "by": ctx.actor,
                        "at": now,
                    }
                ],
                "taken": {"offset": 0},
            },
        )
        story_journal(dest).append(ctx.actor, "sample.created", {"slug": slug})
        return {"slug": slug, "title": SAMPLE_TITLE}
