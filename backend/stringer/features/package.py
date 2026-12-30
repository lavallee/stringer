"""package: the published package, in the workbench.

A pre-flight of what a release would contain and what blocks it, the rights decision per source,
a preview built under the config directory and served read-only, and the release itself, which
stays a person's act with a confirmation.

Reads
  GET /api/nb/{slug}/package                   the pre-flight (``preflight``, with the standards'
                                               blocks added), ``settled`` (how each cited claim
                                               was settled), the rights and the rules a person can
                                               apply, the last preview and its reproduce table, the
                                               releases so far, and ``next``: the release a
                                               release would write now, ``{id, dir, corrects}``
                                               (``dir`` relative to the notebook)
  GET /api/nb/{slug}/package/preview/{id}/{path}  a preview's files, read-only. Every answer carries
                                               ``X-Frame-Options: DENY``, so a preview opens in its
                                               own tab, not in a frame

Commands (POST /api/commands/<name>; ``slug`` names the notebook)
  package-rights   {source, redistribute, licence?, basis?} | {figure, rows}   one decision
                   {decisions: [ …the same, each… ]}                         several at once
                   {rule: "us-federal-works", redistribute, licence?, basis?, override?}  one
                   decision for every source the suggester identifies as that kind, each recorded
                   on its own with the person as decider and the rule as its basis
  package-preview  JOB: build a preview and check it with reproduce
  package-release  {confirm: true, out?, correct?}  JOB: build a release (reporter). ``out`` must
                   resolve, symlinks followed, to a new directory inside the notebook's
                   ``renders/package/`` (the default); anything else is refused with 400

The gate (``STANDARDS_GATE``). Besides the package's own gate (every cited claim verified in
flip, every figure's rights decided, the outline's sign-off when a projection is accepted), a
release needs every cited claim established by the desk's standards, and every claim the standards
send to a person (adverse, the lede, load-bearing) settled by a person. ``standards_blocks`` says
which do not, from the standards feature's assessments; ``restate_blocks`` rewords the package
gate's own flip-status blocks in the desk's vocabulary (``package/settled.py``).

How each fact was settled (``how_settled``): for every claim the piece relies on, its standing and
who or what settled it, from ``story/settlements.jsonl``, flip's verification records and the
assessments. The data is put on the plan as ``plan["settled"]`` for the builder's method page.

The pre-flight is cached per notebook, keyed by the hub's revision and the digests of the story
records it reads (rights, outline, derivations, settlements, the figure index), and computed only
when asked for; two requests for the same key share one computation.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shlex
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from starlette.responses import RedirectResponse, Response

from ..authz import need
from ..logic import js_compat as js
from ..logic.custody import audit_notebook
from ..logic.package import suggest_rights
from ..package.build import Refused, build_package, prior_releases
from ..package.collect import collect, flip_runner, preflight
from ..package.export import FORMATS as EXPORT_FORMATS
from ..package.export import render_export
from ..package.records import BadRequest, decide_figure, decide_source, read_rights
from ..package.reproduce import reproduce
from ..package.settled import how_settled, restate_blocks, standards_blocks
from ..store import read_json, story_dir, write_json
from ..story import story_journal

name = "package"

#: A release needs every cited claim established by the standards, and the claims they send to a
#: person settled by one. Off: the package's own gate only, as before.
STANDARDS_GATE = True

TYPES = {".html": "text/html; charset=utf-8", ".md": "text/markdown; charset=utf-8", ".json": "application/json", ".jsonl": "application/x-ndjson",
         ".csv": "text/csv; charset=utf-8", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8"}
KEEP_PREVIEWS = 3
CSP = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"
PREVIEW_ID = re.compile(r"preview-\d+\Z")

#: Rights rules: one decision a person makes for every source the suggester reads as that kind.
RULES: dict[str, dict[str, Any]] = {
    "us-federal-works": {
        "says": "Works of the US federal government, which are not under copyright in the United States (17 U.S.C. §105).",
        "matches": lambda s: suggest_rights(s).get("redistribute") is True,
        "licence": "Public domain in the United States (work of the US federal government)",
    },
}


def preview_root(config_dir: str, root: str) -> str:
    return os.path.join(config_dir, "package-previews", hashlib.sha256(root.encode()).hexdigest()[:16])


def last_file(config_dir: str, root: str) -> str:
    return os.path.join(preview_root(config_dir, root), "last.json")


def summary(result: dict[str, Any]) -> dict[str, Any]:
    """The reproduce table, trimmed for the view: files that verified are counted, not listed."""
    return {"ok": result["ok"], "counts": result["counts"], "coverage": result.get("coverage"),
            "rows": [r for r in result["rows"] if r["check"] != "file" or r["result"] != "verified"],
            "files": sum(1 for r in result["rows"] if r["check"] == "file")}


# ---- rights, in batches and by rule -------------------------------------------------------------


def _check_decision(d: Any, known: set[str]) -> None:
    """The checks ``decide_source`` / ``decide_figure`` make, before anything in a batch is written."""
    if not isinstance(d, dict):
        raise BadRequest("Each decision is an object naming a source or a figure.")
    if d.get("figure"):
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", js.to_string(d["figure"])):
            raise BadRequest("Name a figure.")
        if d.get("rows") not in ("include", "withhold"):
            raise BadRequest('Rows are either "include" or "withhold".')
        return
    source, redistribute = d.get("source"), d.get("redistribute")
    if not re.fullmatch(r"[A-Z]{1,2}[0-9]+", js.to_string(source or "")) or source not in known:
        raise BadRequest("Name a source the notebook holds.")
    if redistribute not in (True, False, None) or "redistribute" not in d:
        raise BadRequest("Say whether its bytes may be redistributed: true, false, or null to withdraw the decision.")
    if redistribute is True and not js.trim(js.to_string(d.get("basis") or "")):
        raise BadRequest("Say why it may be redistributed (the licence or the reason it is free to publish).")


def rule_targets(rule: str, sources: Iterable[Mapping[str, Any]], rights: Mapping[str, Any], *, override: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The sources a rule applies to, and those it skips because a person already decided them."""
    r = RULES[rule]
    hits, skipped = [], []
    for s in sources:
        if not r["matches"](s):
            continue
        prior = (rights.get("sources") or {}).get(s.get("id"))
        if prior and not override:
            skipped.append({"source": s.get("id"), "why": f"already decided by {prior.get('by')}"})
        else:
            hits.append(dict(s))
    return hits, skipped


def rule_decisions(rule: str, hits: Iterable[Mapping[str, Any]], b: Mapping[str, Any]) -> list[dict[str, Any]]:
    r = RULES[rule]
    out = []
    for s in hits:
        suggestion = suggest_rights(s)
        basis = js.trim(js.to_string(b.get("basis") or "")) or suggestion.get("basis") or r["says"]
        out.append({"source": s["id"], "redistribute": b.get("redistribute"), "licence": b.get("licence") if b.get("licence") is not None else (r["licence"] if b.get("redistribute") else None),
                    "basis": f"By rule {rule}: {basis}"})
    return out


# ---- the feature --------------------------------------------------------------------------------


def picture(root: str, snap: Any) -> dict[str, Any]:
    """Small and cheap: how many sources have a rights decision. The pre-flight is fetched on demand."""
    r = read_rights(root)
    return {"decided": len(r["sources"]), "figures": r["figures"]}


def _settlement_rows(root: str) -> list[dict[str, Any]]:
    from ..store import journal
    return [r for r in journal(os.path.join(story_dir(root), "settlements.jsonl")).read() if isinstance(r, dict)]


#: The story records the pre-flight reads, besides the snapshot: a change to any of them changes the
#: cache key even before the hub's revision moves.
CACHE_FILES = ("story/rights.json", "story/outline.json", "story/derivations.json", "story/settlements.jsonl", "analysis/figures/index.json")


def inputs_key(root: str, rev: Any) -> str:
    """The pre-flight's cache key: the hub's revision and a digest of each record it reads."""
    h = hashlib.sha256(f"{rev}".encode())
    for rel in CACHE_FILES:
        try:
            with open(os.path.join(root, rel), "rb") as fh:
                h.update(rel.encode() + b"\0" + hashlib.sha256(fh.read()).digest())
        except OSError:
            h.update(rel.encode() + b"\0-")
    return h.hexdigest()


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def release_base(root: str) -> str:
    return os.path.join(root, "renders", "package")


def release_out(root: str, out: Any) -> str:
    """Where a release may be written: ``out`` (relative to ``renders/package/``, or absolute),
    resolved with symlinks followed, strictly inside the notebook's ``renders/package/``. Raises
    ``BadRequest`` for anything else: another path on the server, ``..``, or a symlink out."""
    base = release_base(root)
    real_root = os.path.realpath(root)
    real_base = os.path.realpath(base)
    if not real_base.startswith(real_root + os.sep):
        raise BadRequest("The notebook's renders/package directory leads outside the notebook, so nothing is released there.")
    want = js.to_string(out)
    if "\0" in want or not want.strip():
        raise BadRequest("Name a directory inside renders/package/.")
    real = os.path.realpath(os.path.join(base, want))
    if not real.startswith(real_base + os.sep):
        raise BadRequest("A release is written inside the notebook's renders/package/ directory; name a directory there, or leave it to the default.")
    return real


def next_release(root: str, now: Any = None) -> dict[str, Any]:
    """The release a release would write now, as the builder numbers it (``r<n>-<date>``), where it
    would be written (relative to the notebook) and which release it would correct."""
    from ..package.build import clock

    prior = prior_releases(root)
    last = prior[-1]["manifest"]["release"] if prior else None
    try:
        seq = int((last or {}).get("sequence") or 0) + 1
    except (TypeError, ValueError):
        seq = len(prior) + 1
    rid = f"r{seq}-{(now or clock()).strftime('%Y-%m-%d')}"
    return {"id": rid, "dir": f"renders/package/{rid}/", "corrects": (last or {}).get("id")}


def register(admin: Any, services: Any) -> None:
    config_dir = services.settings.config_dir
    cache: dict[str, tuple[str, asyncio.Future[dict[str, Any]]]] = {}

    def flip_bin() -> Callable[..., str]:
        return flip_runner(bin=services.settings.flip, env=services.settings.environ)

    async def snap_of(hub: Any) -> Any:
        if hub.snap is None:
            await hub.refresh()
        return hub.snap

    def assess(root: str, snap: Any) -> dict[str, Any] | None:
        """Claim id -> the standards' assessment, or None when they cannot run here."""
        try:
            from .standards import compute

            return {a.item: a for a in compute(root, snap, services.settings.desk).assessments if a.item_type == "claim"}
        except Exception:  # noqa: BLE001 - reported as "could not assess" by the gate
            return None

    def plan_of(root: str, snap: Any) -> dict[str, Any]:
        """The package plan, with the standards' blocks and how each fact was settled."""
        p = collect(root, snap=dict(snap) if snap else None, flip=flip_bin())
        assessments = assess(root, p["snap"]) if STANDARDS_GATE else None
        claims = {c["id"]: c for c in p["snap"]["claims"]}
        p["settled"] = how_settled(p["claims"], cited=p["piece"]["cited"], assessments=assessments, settlements=_settlement_rows(root))
        if STANDARDS_GATE:
            extra = standards_blocks(p["piece"]["cited"], claims, assessments)
            p["verdict"]["blocks"] = restate_blocks([*p["verdict"]["blocks"], *extra], assessments)
            p["verdict"]["ok"] = not p["verdict"]["blocks"]
        return p

    def read_now(hub: Any, snap: Any) -> dict[str, Any]:
        p = plan_of(hub.root, snap)
        rules = []
        for rid, r in RULES.items():
            hits, skipped = rule_targets(rid, p["snap"]["sources"], p["rights"])
            rules.append({"id": rid, "says": r["says"], "licence": r["licence"], "sources": [s["id"] for s in hits], "skipped": skipped})
        pf = preflight(p)
        standing = {r["id"]: r["standing"] for r in p["settled"]}
        pf["claims"] = [{**c, "standing": standing.get(c["id"])} for c in pf["claims"]]
        return {"preflight": pf, "settled": p["settled"], "rights": p["rights"], "rules": rules, "gate": {"standards": STANDARDS_GATE}}

    def fresh(root: str) -> dict[str, Any]:
        """What moves without a notebook revision (a preview, a release): read on every request."""
        releases = [{"id": r["manifest"]["release"]["id"], "date": r["manifest"]["release"].get("date"),
                     "dir": os.path.relpath(r["dir"], root)} for r in prior_releases(root)]
        try:
            last = read_json(last_file(config_dir, root), None)
        except ValueError:
            last = None
        return {"last": last, "releases": releases, "next": next_release(root)}

    @admin.read("/nb/{slug}/package")
    async def package_read(ctx: Any) -> dict[str, Any]:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        snap = await snap_of(hub)
        key = await asyncio.to_thread(inputs_key, hub.root, getattr(hub, "rev", None))
        held = cache.get(hub.root)
        if held is None or held[0] != key or (held[1].done() and (held[1].cancelled() or held[1].exception() is not None)):
            future: asyncio.Future[dict[str, Any]] = asyncio.ensure_future(asyncio.to_thread(read_now, hub, snap))
            cache[hub.root] = held = (key, future)
        out = await asyncio.shield(held[1])
        sources = (snap or {}).get("sources") or []
        return {
            **out,
            **await asyncio.to_thread(fresh, hub.root),
            "custody": audit_notebook(sources),
            "publishHook": bool((services.settings.environ.get("STRINGER_PUBLISH_COMMAND") or "").strip()),
        }

    @admin.command("package-rights")
    async def package_rights(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "reporter")
        hub = services.open_hub(admin, b.get("slug"))
        snap = await snap_of(hub)
        sources = (snap or {}).get("sources") or []
        known = {s.get("id") for s in sources}
        async with hub.lock:
            try:
                if b.get("rule") is not None:
                    rule = js.to_string(b["rule"])
                    if rule not in RULES:
                        raise BadRequest(f"There is no rights rule {rule}. Rules: {', '.join(RULES)}.")
                    if b.get("redistribute") not in (True, False):
                        raise BadRequest("Say whether these sources may be redistributed: true or false.")
                    hits, skipped = rule_targets(rule, sources, read_rights(hub.root), override=b.get("override") is True)
                    decisions = rule_decisions(rule, hits, b)
                    for d in decisions:
                        _check_decision(d, known)
                    rights = read_rights(hub.root)
                    for d in decisions:
                        rights = decide_source(hub.root, ctx.actor, d, known)
                    story_journal(hub.root).append(ctx.actor, "rights.rule", {"rule": rule, "redistribute": b["redistribute"], "sources": [d["source"] for d in decisions],
                                                                                "skipped": [s["source"] for s in skipped]})
                    out = {"rights": rights, "rule": rule, "applied": [d["source"] for d in decisions], "skipped": skipped}
                elif isinstance(b.get("decisions"), list):
                    if not b["decisions"]:
                        raise BadRequest("Give at least one decision.")
                    for d in b["decisions"]:
                        _check_decision(d, known)
                    rights = read_rights(hub.root)
                    for d in b["decisions"]:
                        rights = decide_figure(hub.root, ctx.actor, d) if d.get("figure") else decide_source(hub.root, ctx.actor, d, known)
                    out = {"rights": rights, "applied": [d.get("figure") or d.get("source") for d in b["decisions"]]}
                else:
                    rights = decide_figure(hub.root, ctx.actor, b) if b.get("figure") else decide_source(hub.root, ctx.actor, b, known)
                    out = {"rights": rights}
            except BadRequest as error:
                raise admin.AdminError(str(error), 400) from None
        hub.poke()
        return out

    def prune_previews(base: str) -> None:
        """Old previews are a cache, not a record."""
        try:
            old = sorted(n for n in os.listdir(base) if n.startswith("preview-"))[:-KEEP_PREVIEWS]
        except OSError:
            return
        for n in old:
            shutil.rmtree(os.path.join(base, n), ignore_errors=True)

    @admin.command("package-preview")
    async def package_preview(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, b.get("slug"))
        snap = await snap_of(hub)
        actor = ctx.actor

        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            def build() -> dict[str, Any]:
                progress({"step": "collect"})
                p = plan_of(hub.root, snap)
                base = preview_root(config_dir, hub.root)
                progress({"step": "build"})
                built = build_package(p, out=os.path.join(base, f"preview-{int(time.time() * 1000)}"), draft=True, actor=actor)
                out, manifest = built["out"], built["manifest"]
                pid = os.path.basename(out)
                progress({"step": "reproduce"})
                last = {"id": pid, "release": manifest["release"]["id"], "at": manifest["release"]["built_at"], "by": actor, "counts": manifest["counts"],
                        "reproduce": summary(reproduce(out)), "blocks": p["verdict"]["blocks"], "settled": p["settled"]}
                write_json(last_file(config_dir, hub.root), last)
                prune_previews(base)
                return last
            return await asyncio.to_thread(build)

        return services.jobs.start("package-preview", work, slug=hub.slug, by=actor)

    async def preview_file(ctx: Any, rel: str) -> Response:
        hub = services.open_hub(admin, ctx.path_params["slug"])
        pid = ctx.path_params["id"]
        base = preview_root(config_dir, hub.root)
        d = os.path.realpath(os.path.join(base, pid))
        f = os.path.realpath(os.path.join(d, rel))
        if not PREVIEW_ID.match(pid) or not d.startswith(os.path.realpath(base) + os.sep) or not (f == d or f.startswith(d + os.sep)):
            raise admin.NotFound("Not found.")
        path = os.path.join(f, "index.html") if os.path.isdir(f) else f
        if not os.path.isfile(path):
            raise admin.NotFound("Not found.")
        body = await asyncio.to_thread(_read_bytes, path)
        headers = {"cache-control": "no-store", "x-content-type-options": "nosniff", "content-security-policy": CSP}
        return Response(body, media_type=TYPES.get(os.path.splitext(path)[1], "application/octet-stream"), headers=headers)

    @admin.read("/nb/{slug}/package/preview/{id}")
    async def preview_index(ctx: Any) -> Response:
        # Relative links in the preview resolve against a trailing slash.
        return RedirectResponse(f"{ctx.request.url.path}/", status_code=307)

    @admin.read("/nb/{slug}/package/preview/{id}/{path:path}")
    async def preview_read(ctx: Any) -> Response:
        return await preview_file(ctx, ctx.path_params.get("path") or "")

    @admin.read("/nb/{slug}/package/export")
    async def export_piece(ctx: Any) -> Response:
        slug = ctx.path_params["slug"]
        fmt = (ctx.request.query_params.get("format") or "markdown").strip().lower()
        if fmt not in EXPORT_FORMATS:
            raise admin.Invalid(f"Format must be one of: {', '.join(sorted(EXPORT_FORMATS))}.")
        hub = services.open_hub(admin, slug)
        snap = await snap_of(hub)
        plan = await asyncio.to_thread(plan_of, hub.root, snap)
        payload, media_type, ext = await asyncio.to_thread(render_export, plan, fmt)
        suffix = "-cms" if fmt == "cms" else ""
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", slug).strip("-") or "piece"
        return Response(
            content=payload,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{safe}{suffix}.{ext}"',
                "cache-control": "no-store",
            },
        )

    @admin.command("package-publish-hook")
    async def package_publish_hook(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "reporter")
        if b.get("confirm") is not True:
            raise admin.AdminError("Confirm publishing before running the configured publish hook.", 400)
        cmd_str = (services.settings.environ.get("STRINGER_PUBLISH_COMMAND") or "").strip()
        if not cmd_str:
            raise admin.Invalid("STRINGER_PUBLISH_COMMAND is not configured on this server.")
        fmt = str(b.get("format") or "html").strip().lower()
        if fmt not in EXPORT_FORMATS:
            raise admin.Invalid(f"Format must be one of: {', '.join(sorted(EXPORT_FORMATS))}.")
        hub = services.open_hub(admin, b.get("slug"))
        snap = await snap_of(hub)
        plan = await asyncio.to_thread(plan_of, hub.root, snap)
        payload, _, ext = await asyncio.to_thread(render_export, plan, fmt)
        safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", hub.slug).strip("-") or "piece"
        argv = shlex.split(cmd_str)
        with tempfile.TemporaryDirectory(prefix="stringer-publish-") as tmpdir:
            out_path = os.path.join(tmpdir, f"{safe}.{ext}")
            with open(out_path, "wb") as fh:
                fh.write(payload)
            env = {
                **services.settings.environ,
                "STRINGER_EXPORT_PATH": out_path,
                "STRINGER_EXPORT_FORMAT": fmt,
                "STRINGER_NOTEBOOK_SLUG": hub.slug,
            }
            proc = await asyncio.create_subprocess_exec(
                *argv,
                out_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120.0)
            except TimeoutError:
                proc.kill()
                await proc.wait()
                raise admin.AdminError("The publish hook timed out.", 504) from None
            if proc.returncode != 0:
                err = stderr.decode("utf-8", errors="replace").strip()
                raise admin.AdminError(err or f"Publish hook exited with status {proc.returncode}.", 502)
            out_text = stdout.decode("utf-8", errors="replace").strip()
        url_match = re.search(r"https?://\S+", out_text)
        url = url_match.group(0) if url_match else None
        story_journal(hub.root).append(ctx.actor, "package.published_hook", {"format": fmt, "url": url})
        return {"ok": True, "format": fmt, "output": out_text, "url": url}

    @admin.command("package-release")
    async def package_release(ctx: Any, b: dict[str, Any]) -> dict[str, Any]:
        need(services.person(ctx), "reporter")
        if b.get("confirm") is not True:
            raise admin.AdminError("Releasing publishes the package. Confirm it.", 400)
        hub = services.open_hub(admin, b.get("slug"))
        try:
            # The default is checked too: a renders/ that is a symlink out of the notebook is refused.
            out = release_out(hub.root, b["out"] if b.get("out") is not None else next_release(hub.root)["id"])
        except BadRequest as error:
            raise admin.AdminError(str(error), 400) from None
        snap = await snap_of(hub)
        correct = js.to_string(b["correct"]) if b.get("correct") else None
        actor = ctx.actor

        async def work(progress: Callable[[Any], None]) -> dict[str, Any]:
            def build() -> dict[str, Any]:
                p = plan_of(hub.root, snap)
                try:
                    built = build_package(p, out=out, draft=False, actor=actor, correct=correct)
                except Refused as e:
                    raise RuntimeError("The release was refused:\n" + "\n".join(f"- {r}" for r in e.reasons)) from None
                return {"out": built["out"], "release": built["manifest"]["release"], "reproduce": summary(reproduce(built["out"])), "settled": p["settled"]}
            result = await asyncio.to_thread(build)
            hub.poke()
            return result

        return services.jobs.start("package-release", work, slug=hub.slug, by=actor)
