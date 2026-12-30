"""The ``stringer`` command.

    stringer serve [options]            start the workbench (zero-config local default)
    stringer doctor [--json] [--init]   which roles are filled on this machine, and what to do
    stringer package …                  build a notebook's published package
    stringer reproduce …                check a package from the package alone

``doctor`` exits 0 when the workbench can run, 1 when a required role is missing or broken, 2 for an
unknown command.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import webbrowser
from collections.abc import Awaitable, Callable
from typing import Any

MARK = {"ready": "ok     ", "missing": "MISSING", "broken": "BROKEN ", "optional-missing": "not set"}
PAD = " " * 17

HELP = """Usage: stringer serve [--desk <dir>] [--config <dir>] [--host <host>] [--port <port>] [--signin] [--open]
       stringer doctor [--json] [--init]
       stringer package <notebook-dir> [--out <dir>] [--draft] [--no-how-settled] …
       stringer export <notebook-dir> [--format markdown|html|cms|docx] [--out <file>]
       stringer reproduce <package-dir>

Start locally with: stringer serve --open"""


def format_table(states: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for s in states:
        lines.append(f"{MARK.get(s['state'], s['state'])}  {s['id'].ljust(14)} {s['detail']}")
        if s["state"] != "ready":
            lines.append(f"{PAD}loses: {s['without']}")
            lines.append(f"{PAD}fix:   " + s["fix"].replace("\n", f"\n{PAD}       "))
    return "\n".join(lines)


async def doctor(argv: list[str], *, check: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
                 out: Callable[[str], None] = print) -> int:
    """Returns the exit code. ``check`` and ``out`` are injectable for tests."""
    # Imported here so `package` and `reproduce` run on a base install with no dependencies.
    from .logic.roles import STARTER_CONFIG
    from .roles import check_roles, doctor_fails
    from .store import dumps_js

    if "--init" in argv:
        out(STARTER_CONFIG.rstrip())
        return 0
    states = await (check or check_roles)()
    fails = doctor_fails(states)
    if "--json" in argv:
        out(dumps_js({"ok": not fails, "roles": states}, 2))
    else:
        out(format_table(states))
        out("\nA required role is missing or broken: the workbench cannot run." if fails
            else '\nThe workbench can run. Roles marked "not set" are optional.')
    return 1 if fails else 0


def _parse_serve(argv: list[str], env: dict[str, str]) -> argparse.Namespace:
    home = env.get("HOME") or os.path.expanduser("~")
    default_desk = env.get("STRINGER_DESK") or os.path.join(home, "stringer")
    default_host = env.get("STRINGER_HOST") or "127.0.0.1"
    default_port = int(env.get("STRINGER_PORT") or "8896")
    parser = argparse.ArgumentParser(prog="stringer serve", description="Start the stringer workbench locally.")
    parser.add_argument("--desk", default=default_desk, help="Desk directory of notebooks (default: ~/stringer)")
    parser.add_argument("--config", default=env.get("STRINGER_CONFIG") or "", help="Server state directory (default: <desk>/.stringer-config)")
    parser.add_argument("--host", default=default_host, help=f"Bind address (default: {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Port (default: {default_port})")
    parser.add_argument("--signin", action="store_true", help="Require sign-in links for a shared or self-hosted desk")
    parser.add_argument("--open", dest="open_browser", action="store_true", help="Open the workbench in your browser")
    return parser.parse_args(argv)


def serve(
    argv: list[str],
    *,
    env: dict[str, str] | None = None,
    run_server: Callable[[str, int, dict[str, str]], None] | None = None,
    open_url: Callable[[str], Any] | None = None,
    out: Callable[[str], None] = print,
) -> int:
    """Start the workbench with zero-config local defaults."""
    environ = os.environ if env is None else env
    try:
        opts = _parse_serve(argv, dict(environ))
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    desk = os.path.abspath(os.path.expanduser(opts.desk))
    config = os.path.abspath(os.path.expanduser(opts.config)) if opts.config else os.path.join(desk, ".stringer-config")
    os.makedirs(desk, exist_ok=True)
    os.makedirs(config, exist_ok=True)

    environ["STRINGER_DESK"] = desk
    environ["STRINGER_CONFIG"] = config
    if opts.signin:
        environ.pop("STRINGER_ADMIN_MODE", None)
        environ.setdefault("STRINGER_AUTH", "local")
    else:
        environ["STRINGER_ADMIN_MODE"] = "dev"

    url = f"http://{opts.host}:{opts.port}/"
    mode = "self-hosted sign-in links" if opts.signin else "local single-user"
    out(f"stringer workbench ({mode})")
    out(f"  desk:   {desk}")
    out(f"  config: {config}")
    out(f"  url:    {url}")

    if opts.open_browser:
        opener = open_url or webbrowser.open
        threading.Timer(0.8, opener, args=(url,)).start()

    if run_server is not None:
        run_server(opts.host, opts.port, dict(environ))
        return 0

    import uvicorn

    uvicorn.run(
        "stringer.app:app",
        host=opts.host,
        port=opts.port,
        workers=1,
        timeout_graceful_shutdown=3,
    )
    return 0


def export_cli(argv: list[str], *, out: Callable[[str], None] = print) -> int:
    """Export a notebook's piece as Markdown, interactive HTML, CMS HTML, or DOCX."""
    from .package.collect import collect
    from .package.export import FORMATS, render_export

    parser = argparse.ArgumentParser(prog="stringer export", description="Export a notebook's piece for publication.")
    parser.add_argument("notebook", help="Path to the notebook directory")
    parser.add_argument("--format", "-f", default="markdown", choices=sorted(FORMATS), help="Output format (default: markdown)")
    parser.add_argument("--out", "-o", default="", help="Destination file path (defaults to stdout for text formats)")
    try:
        opts = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    root = os.path.abspath(os.path.expanduser(opts.notebook))
    plan = collect(root)
    payload, _, ext = render_export(plan, opts.format)
    if opts.out:
        dest = os.path.abspath(os.path.expanduser(opts.out))
        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(payload)
        out(f"Wrote {dest} ({len(payload)} bytes)")
        return 0
    if opts.format == "docx":
        dest = os.path.abspath(f"{os.path.basename(root.rstrip(os.sep)) or 'piece'}.{ext}")
        with open(dest, "wb") as fh:
            fh.write(payload)
        out(f"Wrote {dest} ({len(payload)} bytes)")
        return 0
    out(payload.decode("utf-8", errors="replace"))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command, rest = (args[0], args[1:]) if args else (None, [])
    if command in ("serve", "start"):
        return serve(rest)
    if command == "doctor":
        return asyncio.run(doctor(rest))
    if command == "export":
        return export_cli(rest)
    if command in ("package", "reproduce"):
        from .package.cli import run

        return run(command, rest)
    if command in (None, "help", "--help", "-h"):
        print(HELP)
        return 0
    print(f'Unknown command "{command}".\n\n{HELP}', file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
