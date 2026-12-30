"""The package's part for datasets pinned through pallet.

Each pinned release goes into ``data/<id>/`` as pallet exported it (data.csv, datapackage.json,
README.md, issues.json, contract.toml, manifest.json, pin.json), or, when the dataset's rights
refuse redistribution, as a pointer: the pin, the known issues and a README saying why the rows
are not here.

A release built from a local file records that file's address in its manifest, descriptor and
README. A package never publishes a machine's paths, so those files are rewritten without them and
listed as rewritten; their pinned hashes can then only be checked against the notebook's own copy,
and ``reproduce`` says so. data.csv is never rewritten.
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable

from ..logic import js_compat as js
from ..logic.package import escape_html as esc
from ..logic.package import scrub
from ._js import UNDEF, P, S, loads, nn, prop, stringify, truthy
from .pins import release_dir, read_show, sha256

__all__ = ["pinned_out"]

_TEXT = re.compile(r"\.(json|md|toml|txt)\Z", re.I)


def pinned_out(plan: dict[str, Any], *, put: Callable[[str, Any], str], copy: Callable[[str, str], str]) -> list[dict[str, Any]]:
    out = []
    taken = {s["id"] for s in nn(prop(plan, "datasets"), [])}
    for p in nn(prop(plan, "pinned"), []):
        pid = p["id"]
        d = f"data/{f'dataset-{pid}' if pid.startswith('figure-') or pid in taken else pid}"
        pin = p["pin"]
        show = read_show(plan["root"], p["sha"])
        rights = nn(prop(show, "rights"), nn(P(p, "info", "pallet", "rights"), {"redistribution": prop(pin, "redistribution")}))
        release_issues = _read_issues(plan["root"], p)
        later = [i for i in nn(prop(show, "issues"), []) if not any(js.strict_eq(prop(r, "id"), prop(i, "id")) for r in release_issues)]
        exp = p.get("export")
        included = truthy(exp) and not truthy(prop(exp, "refused")) and not truthy(prop(exp, "error")) and len(prop(exp, "files")) > 0
        rewritten: dict[str, str] = {}
        if included:
            for name in exp["files"]:
                frm = os.path.join(exp["dir"], name)
                if name != "data.csv" and _TEXT.search(name):
                    with open(frm, "rb") as fh:
                        raw = fh.read()
                    text = raw.decode("utf-8", "replace")
                    clean = scrub(text)
                    if clean != text:
                        put(f"{d}/{name}", clean)
                        if name == "manifest.json":
                            original = pin["manifest_sha256"]
                        else:
                            art = next((a for a in pin["artifacts"] if a["path"] == name), None)
                            original = nn(prop(art, "sha256"), UNDEF) if art else UNDEF
                            if original is UNDEF:
                                original = sha256(text.encode("utf-8"))
                        rewritten[name] = f"local file addresses removed for publication; the pinned original has SHA-256 {S(original)}"
                        continue
                copy(f"{d}/{name}", frm)
        else:
            put(f"{d}/pin.json", stringify(pin) + "\n")
            if release_issues:
                put(f"{d}/issues.json", stringify({"dataset_id": pid, "release_id": prop(pin, "release_id"), "issues": release_issues}) + "\n")
            put(f"{d}/README.md", _pointer_readme(p, rights, release_issues))
        if included:
            reason = None
        elif truthy(prop(exp, "refused")):
            reason = f"refused by the dataset's rights: {scrub(exp['refused'])}"
        else:
            reason = f"not exported: {scrub(nn(p.get('error'), 'pallet is not available'))}"
        title = nn(P(p, "info", "title"), nn(prop(pin, "title"), pid))
        out.append(
            {
                "dataset": pid,
                "title": title,
                "dir": d,
                "release_id": prop(pin, "release_id"),
                "manifest_sha256": prop(pin, "manifest_sha256"),
                "included": bool(included),
                "via": nn(prop(exp, "via"), None),
                "reason": reason,
                "rewritten": rewritten,
                "redistribution": nn(prop(rights, "redistribution"), None),
                "prohibited_uses": nn(prop(rights, "prohibited_uses"), []),
                "issues": [prop(i, "id") for i in release_issues],
                "issues_since_release": [{"id": prop(i, "id"), "title": prop(i, "title")} for i in later],
                "pin": pin,
                "caveats": _caveats_html(rights, [*release_issues, *later]),
            }
        )
    return out


def _read_issues(root: str, p: dict[str, Any]) -> list[Any]:
    at = []
    if truthy(P(p, "export", "dir")):
        at.append(os.path.join(p["export"]["dir"], "issues.json"))
    at.append(os.path.join(release_dir(root, p["pin"]), "issues.json"))
    for f in at:
        try:
            if os.path.exists(f):
                with open(f, "rb") as fh:
                    return nn(prop(loads(fh.read().decode("utf-8", "replace")), "issues"), [])
        except Exception:  # noqa: BLE001
            pass
    return []


def _caveats_html(rights: Any, issues: list[Any]) -> str:
    parts = []
    uses = prop(rights, "prohibited_uses")
    if truthy(prop(uses, "length")):
        parts.append(f"<br><strong>Do not:</strong> {' '.join(esc(u) for u in uses)}")
    for i in issues:
        misuse, instead = prop(i, "misuse"), prop(i, "instead")
        parts.append(
            f'<br><span class="meta">Known issue: {esc(prop(i, "title"))}'
            + (f" · invites: {esc(misuse)}" if truthy(misuse) else "")
            + (f" · instead: {esc(instead)}" if truthy(instead) else "")
            + "</span>"
        )
    return "".join(parts)


def _pointer_readme(p: dict[str, Any], rights: Any, issues: list[Any]) -> str:
    pin = p["pin"]
    exp = p.get("export")
    refused = prop(exp, "refused")
    if truthy(refused):
        why = f"The dataset's own contract refuses redistribution: {scrub(refused)}"
    else:
        why = f"The release could not be exported: {scrub(nn(p.get('error'), 'pallet is not available'))}."
    licence = prop(rights, "license")
    uses = prop(rights, "prohibited_uses")
    rights_line = f"Redistribution: {S(nn(prop(rights, 'redistribution'), 'not recorded'))}." + (f" Licence: {S(licence)}." if truthy(licence) else "")
    if truthy(prop(uses, "length")):
        rights_line += "\n\n**Do not:**\n\n" + "\n".join(f"- {scrub(u)}" for u in uses)
    if issues:
        lines = []
        for i in issues:
            misuse, instead = prop(i, "misuse"), prop(i, "instead")
            lines.append(
                f"- **{scrub(prop(i, 'title'))}.** {scrub(nn(prop(i, 'effect'), ''))}"
                + (f" The mistake it invites: {scrub(misuse)}" if truthy(misuse) else "")
                + (f" Instead: {scrub(instead)}" if truthy(instead) else "")
            )
        known = "\n".join(lines)
    else:
        known = "- None recorded with the release. That is not the same as none existing."
    title = scrub(nn(P(p, "info", "title"), nn(prop(pin, "title"), p["id"])))
    return (
        f"# {title} ({S(p['id'])})\n\n"
        f"**Not in this package.** {why}\n\n"
        f"**What was used.** Pallet release `{S(prop(pin, 'release_id'))}`, manifest SHA-256 `{S(prop(pin, 'manifest_sha256'))}`. `pin.json` lists every file of that release with its size and SHA-256, so anyone holding the release can check it with `pallet verify --pin pin.json --dir <their copy>`.\n\n"
        f"**Rights.** {rights_line}\n\n"
        f"**Known issues.**\n\n"
        f"{known}\n"
    )
