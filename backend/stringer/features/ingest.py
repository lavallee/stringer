"""ingest: bring sources directly into a notebook from the workbench.

Every source is still recorded strictly through ``flip add-source`` so flip owns custody,
hashing, IDs and extraction. Nothing edits a flip page.

Commands (POST /api/commands/<name>; ``slug`` names the notebook)
  source-capture  {slug, url, kind?, note?, extract?}
                  Capture a URL or DOI through ``flip add-source``.
  source-upload   {slug, filename, content_base64, kind?, note?, extract?}
                  Decode an uploaded file into a temporary path with its clean filename and
                  capture it into the notebook through ``flip add-source``.
  source-note     {slug, title, text, kind?, note?}
                  Save a pasted note, excerpt or interview transcript as a UTF-8 Markdown file
                  and capture it through ``flip add-source --extract``.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import os
import re
import shlex
import tempfile
from typing import Any

from wheelhouse import Context

from ..flip import FlipError
from ..story import story_journal

name = "ingest"

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MiB
ALLOWED_KINDS = {"web", "social", "paper", "file", "dataset", "talk"}
MEDIA_EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".webm", ".mp4", ".flac"}


def parse_references(text: str) -> list[dict[str, str]]:
    """Parse BibTeX or RIS entries into ``[{title, url, doi}]`` without third-party dependencies."""
    entries: list[dict[str, str]] = []
    # RIS format: records start with TY  - and end with ER  -
    if re.search(r"^TY\s{1,2}-", text, re.MULTILINE):
        current: dict[str, str] = {}
        for line in text.splitlines():
            m = re.match(r"^([A-Z0-9]{2})\s*-\s*(.*)$", line.strip())
            if not m:
                continue
            tag, val = m.group(1), m.group(2).strip()
            if tag == "TY":
                current = {}
            elif tag in ("TI", "T1") and not current.get("title"):
                current["title"] = val
            elif tag in ("UR", "L1") and not current.get("url"):
                current["url"] = val
            elif tag == "DO" and not current.get("doi"):
                current["doi"] = val
            elif tag == "ER":
                if current.get("url") or current.get("doi") or current.get("title"):
                    entries.append(current)
                current = {}
        return entries

    # BibTeX format: @type{key, field = {value}, ...}
    for block in re.split(r"(?=@[A-Za-z]+\s*\{)", text):
        if not block.strip().startswith("@"):
            continue
        item: dict[str, str] = {}
        for field in ("title", "url", "doi"):
            m = re.search(rf"\b{field}\s*=\s*(?:\{{([^{{}}]*)\}}|\"([^\"]*)\")", block, re.IGNORECASE)
            if m:
                val = (m.group(1) or m.group(2) or "").strip()
                if val:
                    item[field] = re.sub(r"\s+", " ", val)
        if item.get("url") or item.get("doi") or item.get("title"):
            entries.append(item)
    return entries


async def _transcribe_media(cmd_str: str, media_path: str, env: dict[str, str]) -> str | None:
    argv = shlex.split(cmd_str)
    if not argv:
        return None
    proc = await asyncio.create_subprocess_exec(
        *argv,
        media_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=180.0)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return None
    if proc.returncode != 0:
        return None
    text = stdout.decode("utf-8", errors="replace").strip()
    return text or None


def _clean_filename(raw: Any, default: str = "document.txt") -> str:
    text = str(raw or "").strip()
    base = os.path.basename(text.replace("\\", "/"))
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip(".-")
    if not cleaned:
        return default
    return cleaned[:120]


def _slug_filename(title: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:64] or "note"
    return f"{stem}.md"


def _opt_kind(admin: Any, raw: Any) -> list[str]:
    if raw is None or str(raw).strip() == "":
        return []
    kind = str(raw).strip().lower()
    if kind not in ALLOWED_KINDS:
        raise admin.Invalid(f"Kind must be one of: {', '.join(sorted(ALLOWED_KINDS))}.")
    return ["--kind", kind]


def _opt_note(raw: Any) -> list[str]:
    note = str(raw or "").strip()
    return ["--note", note] if note else []


def register(admin: Any, services: Any) -> None:
    @admin.command("source-capture")
    async def source_capture(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        target = str(body.get("url") or "").strip()
        if not target or target.startswith("-"):
            raise admin.Invalid("Enter a URL or DOI to capture.")
        argv = ["add-source", target, *_opt_kind(admin, body.get("kind")), *_opt_note(body.get("note"))]
        if body.get("extract", True):
            argv.append("--extract")
        async with hub.lock:
            try:
                output = await services.flip.run(hub.root, argv, actor=ctx.actor)
            except FlipError as error:
                raise admin.Invalid(error.message) from None
            story_journal(hub.root).append(ctx.actor, "source.captured", {"target": target})
        hub.poke()
        return {"ok": True, "target": target, "output": output.strip()}

    @admin.command("source-upload")
    async def source_upload(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        raw_b64 = body.get("content_base64")
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise admin.Invalid("Choose a file to upload.")
        try:
            data = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            raise admin.Invalid("The uploaded file could not be decoded.") from None
        if not data:
            raise admin.Invalid("The uploaded file is empty.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise admin.Invalid(f"Files up to {MAX_UPLOAD_BYTES // (1024 * 1024)} MB are supported.")
        filename = _clean_filename(body.get("filename"), "upload.bin")
        kind_args = _opt_kind(admin, body.get("kind") or "file")
        note_args = _opt_note(body.get("note"))
        extract = bool(body.get("extract", True))

        transcribed = False
        async with hub.lock:
            with tempfile.TemporaryDirectory(prefix="stringer-upload-") as tmpdir:
                path = os.path.join(tmpdir, filename)
                with open(path, "wb") as fh:
                    fh.write(data)
                argv = ["add-source", path, *kind_args, *note_args]
                if extract:
                    argv.append("--extract")
                try:
                    output = await services.flip.run(hub.root, argv, actor=ctx.actor)
                except FlipError as error:
                    raise admin.Invalid(error.message) from None

                # If an audio/video file was uploaded and STRINGER_TRANSCRIBE_COMMAND is set,
                # capture the transcript as a companion held talk source as well.
                ext = os.path.splitext(filename)[1].lower()
                transcribe_cmd = (services.settings.environ.get("STRINGER_TRANSCRIBE_COMMAND") or "").strip()
                if ext in MEDIA_EXTS and transcribe_cmd:
                    transcript = await _transcribe_media(transcribe_cmd, path, services.settings.environ)
                    if transcript:
                        t_name = f"{os.path.splitext(filename)[0]}-transcript.md"
                        t_path = os.path.join(tmpdir, t_name)
                        with open(t_path, "w", encoding="utf-8") as fh:
                            fh.write(f"# Transcript: {filename}\n\n{transcript}\n")
                        try:
                            await services.flip.run(
                                hub.root,
                                ["add-source", t_path, "--kind", "talk", "--note", f"Transcript of {filename}", "--extract"],
                                actor=ctx.actor,
                            )
                            transcribed = True
                        except FlipError:
                            pass
            story_journal(hub.root).append(
                ctx.actor,
                "source.uploaded",
                {"filename": filename, "bytes": len(data), "transcribed": transcribed},
            )
        hub.poke()
        return {"ok": True, "filename": filename, "bytes": len(data), "transcribed": transcribed, "output": output.strip()}

    @admin.command("source-note")
    async def source_note(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        hub = services.open_hub(admin, body.get("slug"))
        title = str(body.get("title") or "").strip()
        text = str(body.get("text") or "").strip()
        if not title:
            raise admin.Invalid("Give the note or excerpt a title.")
        if not text:
            raise admin.Invalid("Paste or write the note text.")
        kind_args = _opt_kind(admin, body.get("kind") or "file")
        note_text = str(body.get("note") or "").strip() or title
        filename = _slug_filename(title)
        content = f"# {title}\n\n{text}\n".encode()

        async with hub.lock:
            with tempfile.TemporaryDirectory(prefix="stringer-note-") as tmpdir:
                path = os.path.join(tmpdir, filename)
                with open(path, "wb") as fh:
                    fh.write(content)
                argv = ["add-source", path, *kind_args, "--note", note_text, "--extract"]
                try:
                    output = await services.flip.run(hub.root, argv, actor=ctx.actor)
                except FlipError as error:
                    raise admin.Invalid(error.message) from None
            story_journal(hub.root).append(ctx.actor, "source.noted", {"title": title, "filename": filename})
        hub.poke()
        return {"ok": True, "title": title, "filename": filename, "output": output.strip()}

    @admin.command("source-import-bib")
    async def source_import_bib(ctx: Context, body: dict[str, Any]) -> dict[str, Any]:
        """Import BibTeX or RIS references as leads (or capture directly when ``capture: true``)."""
        hub = services.open_hub(admin, body.get("slug"))
        text = str(body.get("text") or "").strip()
        if not text:
            raise admin.Invalid("Paste BibTeX or RIS entries to import.")
        entries = parse_references(text)
        if not entries:
            raise admin.Invalid("No BibTeX or RIS entries found.")
        capture = bool(body.get("capture", False))
        imported = 0
        skipped = 0
        async with hub.lock:
            for entry in entries[:50]:
                url = entry.get("url") or (f"https://doi.org/{entry['doi']}" if entry.get("doi") else "")
                title = entry.get("title") or ""
                if not url or not re.match(r"^https?://", url):
                    skipped += 1
                    continue
                if capture:
                    argv = ["add-source", url, "--kind", "paper", *(["--note", title] if title else []), "--extract"]
                else:
                    argv = ["lead", "add", url, *(["--title", title] if title else [])]
                try:
                    await services.flip.run(hub.root, argv, actor=ctx.actor)
                    imported += 1
                except FlipError:
                    skipped += 1
            story_journal(hub.root).append(ctx.actor, "source.bib_imported", {"imported": imported, "skipped": skipped, "capture": capture})
        hub.poke()
        return {"ok": True, "imported": imported, "skipped": skipped}
