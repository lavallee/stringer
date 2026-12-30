"""``stringer package`` and ``stringer reproduce``.
``run(command, argv) -> int`` never raises: an error prints its message on stderr and returns 1. Standard library only, so the base install can run both commands.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Any, TextIO

from ._js import S, stringify

__all__ = ["USAGE", "run", "parse_args", "actor"]

USAGE = {
    "package": """Usage: stringer package <notebook-dir> [--out <dir>] [--draft] [--require-signoff] [--correct "<what changed>"] [--previous <release-dir>] [--[no-]how-settled] [--json]

Turn a notebook into one static directory a stranger can read and check: the piece, its
evidence, its data, its figures, where every number comes from, and how it was reported.

  --out <dir>          where to write it (default <notebook>/renders/package/<release id>/)
  --draft              build a clearly marked preview even if the release would be refused
  --require-signoff    refuse unless an accepted projection of the outline is signed off
  --correct "<text>"   this release corrects the previous one; says what changed
  --previous <dir>     the release being corrected (default: the newest under renders/package)
  --how-settled        add "How each fact was settled" to the method page, from
                       story/settlements.jsonl and the desk's standards (on by default when the
                       notebook has that file)
  --no-how-settled     leave it out
  --json               print the manifest instead of a summary""",
    "reproduce": """Usage: stringer reproduce <package-dir> [--all] [--json]

Using only the package: check every file against the manifest, recompute every number that has
a mechanical derivation, redraw every figure from its rows, and resolve every reference. Exits
non-zero on any mismatch or hash failure.

  --all    list every verified file too
  --json   print the result as JSON""",
}

_OPTIONS = {
    "package": {"out": "string", "draft": "boolean", "require-signoff": "boolean", "correct": "string", "previous": "string", "how-settled": "boolean", "no-how-settled": "boolean", "json": "boolean", "help": "boolean"},
    "reproduce": {"all": "boolean", "json": "boolean", "help": "boolean"},
}
_SHORT = {"h": "help"}


class ArgError(ValueError):
    pass


def parse_args(args: list[str], options: dict[str, str], short: dict[str, str] | None = None) -> tuple[dict[str, Any], list[str]]:
    """``node:util parseArgs`` in strict mode with positionals allowed, and its error messages."""
    short = short or {}
    values: dict[str, Any] = {}
    positionals: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            positionals.extend(args[i:])
            break
        if a.startswith("--"):
            name, eq, inline = a[2:].partition("=")
            kind = options.get(name)
            if kind is None:
                raise ArgError(f"Unknown option '--{name}'. To specify a positional argument starting with a '-', place it at the end of the command after '--', as in '-- \"--{name}\"")
            if kind == "boolean":
                if eq:
                    raise ArgError(f"Option '--{name}' does not take an argument")
                values[name] = True
            else:
                if eq:
                    values[name] = inline
                elif i >= len(args):
                    raise ArgError(f"Option '--{name} <value>' argument missing")
                else:
                    v = args[i]
                    i += 1
                    if len(v) > 1 and v[0] == "-":
                        raise ArgError(f"Option '--{name}' argument is ambiguous.\nDid you forget to specify the option argument for '--{name}'?\nTo specify an option argument starting with a dash use '--{name}=-XYZ'.")
                    values[name] = v
            continue
        if len(a) > 1 and a[0] == "-":
            for k, ch in enumerate(a[1:]):
                name = short.get(ch)
                if name is None:
                    raise ArgError(f"Unknown option '-{ch}'. To specify a positional argument starting with a '-', place it at the end of the command after '--', as in '-- \"{a if k == 0 and len(a) == 2 else '-' + ch}\"")
                if options[name] != "boolean":
                    raise ArgError(f"Option '-{ch}, --{name} <value>' argument missing")
                values[name] = True
            continue
        positionals.append(a)
    return values, positionals


def actor(env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    if env.get("STRINGER_ACTOR"):
        return env["STRINGER_ACTOR"]
    try:
        out = subprocess.run(["git", "config", "user.name"], capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
        if out.returncode == 0:
            first = (out.stdout.decode("utf-8", "replace").strip().split() or [""])[0].lower()
            name = re.sub(r"[^a-z0-9-]", "", first)
            if name:
                return f"human:{name}"
    except Exception:  # noqa: BLE001
        pass
    return "human:reporter"


def how_settled_wanted(values: dict[str, Any]) -> bool:
    """On unless ``--no-how-settled`` was given."""
    return not values.get("no-how-settled")


def add_settled(plan: dict[str, Any]) -> str | None:
    """Put ``plan["settled"]`` on the plan when the notebook has ``story/settlements.jsonl``, with
    the desk's standards' assessments when they can run here (the desk is the notebook's parent
    directory). Returns a note for stderr when something was left out, else None."""
    from .settled import how_settled, read_settlements

    root = plan["root"]
    rows = read_settlements(root)
    if rows is None:
        return None
    assessments = None
    note = None
    try:
        from ..features.standards import compute

        view = compute(root, plan["snap"], os.path.dirname(os.path.abspath(root)))
        assessments = {a.item: a for a in view.assessments if a.item_type == "claim"}
    except Exception as e:  # noqa: BLE001 - the records alone still say who settled what
        note = f"note: the desk's standards could not run here ({type(e).__name__}: {e}); how each fact was settled is read from the records alone."
    plan["settled"] = how_settled(plan["claims"], cited=plan["piece"]["cited"], assessments=assessments, settlements=rows)
    return note


def _print(text: str, stream: TextIO) -> None:
    stream.write(text + "\n")
    stream.flush()


def run(command: str, argv: list[str], *, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    """Run ``stringer package`` or ``stringer reproduce``; returns the exit code."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    try:
        return _run(command, list(argv), out, err)
    except Exception as e:  # noqa: BLE001 - any error is printed and exits 1
        _print(str(e), err)
        return 1


def _run(command: str, argv: list[str], out: TextIO, err: TextIO) -> int:
    if command == "package":
        from .build import Refused, build_package
        from .collect import collect

        values, positionals = parse_args(argv, _OPTIONS["package"], _SHORT)
        if values.get("help") or len(positionals) != 1:
            _print(USAGE["package"], out)
            return 0 if values.get("help") else 2
        plan = collect(positionals[0], require_signoff=bool(values.get("require-signoff")))
        if how_settled_wanted(values):
            note = add_settled(plan)
            if note:
                _print(note, err)
        try:
            result = build_package(plan, out=values.get("out") or None, draft=bool(values.get("draft")), actor=actor(), correct=values.get("correct"), previous=values.get("previous") or None)
        except Refused as e:
            _print(str(e), err)
            return 1
        m = result["manifest"]
        if values.get("json"):
            _print(stringify(m), out)
        else:
            rel = m["release"]
            c = m["counts"]
            n = c["numbers"]
            _print(f"{'Preview' if rel['kind'] == 'preview' else 'Release'} {rel['id']} written to {result['out']}", out)
            _print(f"  {len(m['files'])} files · {c['claims']} claims · {c['sources']} sources · {c['datasets']} datasets · {c['figures']} figures", out)
            _print(f"  numbers in the piece: {n['total']} ({n['reproduced']} recomputable, {n['traced_to_file']} traced to a held file, {n['traced_to_claim']} to a claim only, {n['ambiguous'] + n['untraced']} untraced)", out)
            pointers = [i for i, r in m["rights"].items() if not r["published"]]
            if pointers:
                _print(f"  published as pointers: {', '.join(pointers)}", out)
            if rel["unsigned"]:
                _print("  UNSIGNED DRAFT: no signed, accepted projection. The package says so on every page.", out)
            for b in rel["refused_because"]:
                _print(f"  would be refused: {S(b)}", out)
            for w in m["warnings"]:
                _print(f"  note: {S(w)}", out)
            _print(f"Check it with: stringer reproduce {result['out']}", out)
        return 0
    if command == "reproduce":
        from .reproduce import format_report, reproduce

        values, positionals = parse_args(argv, _OPTIONS["reproduce"], _SHORT)
        if values.get("help") or len(positionals) != 1:
            _print(USAGE["reproduce"], out)
            return 0 if values.get("help") else 2
        result = reproduce(positionals[0])
        if values.get("json"):
            _print(stringify({"ok": result["ok"], "counts": result["counts"], "coverage": result["coverage"], "rows": result["rows"]}), out)
        else:
            _print(format_report(result, all=bool(values.get("all"))), out)
        return 0 if result["ok"] else 1
    raise ValueError(f"Unknown command {command}.")


def main(argv: list[str] | None = None) -> int:
    """``python -m stringer.package.cli package|reproduce …`` (the top-level ``stringer`` command wires ``run``)."""
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        _print("Usage: python -m stringer.package.cli package|reproduce …", sys.stderr)
        return 2
    return run(argv[0], argv[1:])


if __name__ == "__main__":
    sys.exit(main())
