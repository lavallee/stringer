"""Datasets pinned through pallet, as the package and the data feature both need them.

A notebook keeps its own pallet store at ``<notebook>/data/store``, so the data travels with the
pursuit, and one pin per dataset at ``<notebook>/story/pins/<dataset id>.json`` (pallet's own pin
document, so ``pallet verify --pin`` reads it as it is).

Pallet is reached only through its CLI, with an argument list and a timeout, never a shell
string. Everything that checks a pin here is plain Python, so a package can be verified without
pallet installed.

| JavaScript        | Python             |
|-------------------|--------------------|
| ``PALLET_TIMEOUT``| ``PALLET_TIMEOUT`` (seconds) |
| ``palletBin``     | ``pallet_bin``     |
| ``palletAvailable``| ``pallet_available``|
| ``palletRunner``  | ``pallet_runner``  (a synchronous runner) |
| ``palletSync``    | ``pallet_sync``    |
| ``dataDir`` ``storeDir`` ``pinsDir`` ``pinFile`` ``releaseDir`` | ``data_dir`` ``store_dir`` ``pins_dir`` ``pin_file`` ``release_dir`` |
| ``DATASET_ID``    | ``DATASET_ID``     |
| ``sha256``        | ``sha256``         |
| ``validPin``      | ``valid_pin``      |
| ``readPins``      | ``read_pins``      |
| ``verifyPinFiles``| ``verify_pin_files``|
| ``pinnedRows``    | ``pinned_rows``    |
| ``releaseInfo``   | ``release_info``   |
| ``showCacheFile`` ``readShow`` | ``show_cache_file`` ``read_show`` |
| ``exportPinned``  | ``export_pinned``  |
| ``palletMessage`` | ``pallet_message`` |

A runner is ``run(argv, *, timeout=None, cwd=None) -> dict`` returning
``{code, json, stdout, stderr, missing, timedOut}`` and never raising; ``code`` is pallet's exit
code, or None when it did not run to an exit.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import subprocess
from typing import Any, Callable

from ..logic import js_compat as js
from ..logic.package import dataset_rows
from ._js import UNDEF, S, loads, nn, prop, stringify

__all__ = [
    "PALLET_TIMEOUT", "pallet_bin", "pallet_available", "on_path", "pallet_runner", "pallet_sync", "data_dir", "store_dir", "pins_dir",
    "pin_file", "release_dir", "DATASET_ID", "sha256", "valid_pin", "read_pins", "verify_pin_files", "pinned_rows", "release_info",
    "show_cache_file", "read_show", "export_pinned", "pallet_message",
]

PALLET_TIMEOUT = 120.0
Runner = Callable[..., dict]


def pallet_bin(env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    return env.get("STRINGER_PALLET") or "pallet"


def on_path(program: str, env: dict[str, str] | None = None) -> bool:
    """An executable by that name on PATH (or at that path)."""
    env = os.environ if env is None else env
    if not program:
        return False
    dirs = [""] if "/" in program else S(env.get("PATH", "")).split(os.pathsep)
    for d in dirs:
        p = os.path.join(d, program) if d else program
        if os.access(p, os.X_OK):
            return True
    return False


def pallet_available(env: dict[str, str] | None = None) -> bool:
    return on_path(pallet_bin(env), env)


def _parse(s: str) -> Any:
    try:
        return loads(s)
    except ValueError:
        return None


def _run(bin_: str, argv: list[str], *, timeout: float, env: dict[str, str], cwd: str | None) -> dict[str, Any]:
    try:
        p = subprocess.run([bin_, *argv], env={**env, "NO_COLOR": "1"}, cwd=cwd, timeout=timeout, capture_output=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError as e:
        return {"code": None, "json": None, "stdout": "", "stderr": S(e), "missing": True, "timedOut": False}
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace")
        err = (e.stderr or b"").decode("utf-8", "replace")
        return {"code": None, "json": _parse(out), "stdout": out, "stderr": err, "missing": False, "timedOut": True}
    except OSError as e:
        return {"code": None, "json": None, "stdout": "", "stderr": S(e), "missing": True, "timedOut": False}
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return {"code": p.returncode if p.returncode >= 0 else None, "json": _parse(out), "stdout": out, "stderr": err, "missing": False, "timedOut": False}


def pallet_runner(*, bin: str | None = None, timeout: float = PALLET_TIMEOUT, env: dict[str, str] | None = None) -> Runner:  # noqa: A002
    """The runner every pallet call goes through: ``run(argv, timeout=None, cwd=None)``."""
    env = dict(os.environ if env is None else env)
    b = bin or pallet_bin(env)

    def run(argv: list[str], timeout: float | None = None, cwd: str | None = None, **_: Any) -> dict[str, Any]:
        return _run(b, list(argv), timeout=timeout or default, env=env, cwd=cwd)

    default = timeout
    return run


def pallet_sync(argv: list[str], *, bin: str | None = None, timeout: float = PALLET_TIMEOUT, env: dict[str, str] | None = None) -> dict[str, Any]:  # noqa: A002
    """One pallet call, for ``stringer reproduce``."""
    env = dict(os.environ if env is None else env)
    return _run(bin or pallet_bin(env), list(argv), timeout=timeout, env=env, cwd=None)


# ---- where things are --------------------------------------------------------------------


def data_dir(root: str) -> str:
    return os.path.join(root, "data")


def store_dir(root: str) -> str:
    return os.path.join(root, "data", "store")


def pins_dir(root: str) -> str:
    return os.path.join(root, "story", "pins")


def pin_file(root: str, id: str) -> str:  # noqa: A002
    return os.path.join(pins_dir(root), f"{id}.json")


def release_dir(root: str, pin: dict[str, Any]) -> str:
    return os.path.join(store_dir(root), "datasets", S(prop(pin, "dataset_id")), "releases", S(prop(pin, "release_id")))


DATASET_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def sha256(buf: bytes) -> str:
    return hashlib.sha256(buf).hexdigest()


def valid_pin(pin: Any) -> bool:
    """A pin document as pallet writes it."""
    if not isinstance(pin, dict) or prop(pin, "pallet_pin") != 1 or isinstance(prop(pin, "pallet_pin"), bool):
        return False
    if not DATASET_ID.match(S(nn(prop(pin, "dataset_id"), ""))):
        return False
    if not isinstance(prop(pin, "release_id"), str):
        return False
    if not _HEX64.match(S(nn(prop(pin, "manifest_sha256"), ""))):
        return False
    arts = prop(pin, "artifacts")
    if not isinstance(arts, list):
        return False
    for a in arts:
        path = prop(a, "path")
        if not isinstance(path, str) or ".." in path or path.startswith("/") or not _HEX64.match(S(nn(prop(a, "sha256"), ""))):
            return False
    return True


def _read(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def read_pins(root: str) -> list[dict[str, Any]]:
    """Every pin the notebook holds: ``[{id, file, pin, sha}]``, ``sha`` being the pin file's own hash."""
    try:
        names = sorted(n for n in os.listdir(pins_dir(root)) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for name in names:
        file = os.path.join(pins_dir(root), name)
        try:
            buf = _read(file)
            pin = loads(buf.decode("utf-8", "replace"))
            if valid_pin(pin) and f"{pin['dataset_id']}.json" == name:
                out.append({"id": pin["dataset_id"], "file": file, "pin": pin, "sha": sha256(buf)})
        except Exception:  # noqa: BLE001
            pass
    return out


def verify_pin_files(dir: str, pin: dict[str, Any], *, rewritten: dict[str, Any] | None = None) -> dict[str, Any]:  # noqa: A002
    """Check a directory against a pin: the release manifest's hash, and every pinned file's size and SHA-256.
    ``rewritten`` lists files deliberately changed for publication; they are reported, not failed."""
    rewritten = rewritten or {}
    rows: list[dict[str, Any]] = []

    def check(path: str, sha: str, bytes_: Any = UNDEF) -> None:
        p = os.path.join(dir, path)
        if js.truthy(prop(rewritten, path)):
            rows.append({"path": path, "result": "rewritten", "detail": rewritten[path]})
            return
        if not os.path.exists(p):
            rows.append({"path": path, "result": "MISSING", "detail": "named by the pin but not present"})
            return
        buf = _read(p)
        got = sha256(buf)
        if got != sha or (bytes_ is not UNDEF and not js.strict_eq(len(buf), bytes_)):
            said = f" ({S(bytes_)} bytes)" if bytes_ is not UNDEF else ""
            rows.append({"path": path, "result": "HASH FAIL", "detail": f"the pin says {S(sha)[:12]}…{said}, found {got[:12]}… ({len(buf)} bytes)"})
        else:
            rows.append({"path": path, "result": "verified", "detail": ""})

    for a in pin["artifacts"]:
        check(a["path"], a["sha256"], prop(a, "bytes"))
    if os.path.exists(os.path.join(dir, "manifest.json")) or js.truthy(prop(rewritten, "manifest.json")):
        check("manifest.json", pin["manifest_sha256"])
    else:
        rows.append({"path": "manifest.json", "result": "MISSING", "detail": "the release manifest the pin names is not present"})
    return {"ok": all(r["result"] in ("verified", "rewritten") for r in rows), "rows": rows}


def pinned_rows(root: str, pin: dict[str, Any]) -> dict[str, Any]:
    """The pinned release's rows, read from the notebook's store and checked against the pin first."""
    d = release_dir(root, pin)
    art = next((a for a in pin["artifacts"] if a["path"] == "data.csv"), None)
    if not art:
        raise js.JSError(f"the pin for {S(pin['dataset_id'])} names no data.csv")
    path = os.path.join(d, "data.csv")
    if not os.path.exists(path):
        raise js.JSError(f"release {S(pin['release_id'])} of {S(pin['dataset_id'])} is not in this notebook's store")
    buf = _read(path)
    if sha256(buf) != art["sha256"]:
        raise js.JSError(f"the store's data.csv for {S(pin['dataset_id'])} no longer matches its pin")
    return dataset_rows(buf.decode("utf-8", "replace"))


def release_info(root: str, pin: dict[str, Any]) -> dict[str, Any] | None:
    """What the release says about itself: the pallet block of its datapackage.json, and its fields."""
    try:
        dp = loads(_read(os.path.join(release_dir(root, pin), "datapackage.json")).decode("utf-8", "replace"))
        resources = nn(prop(dp, "resources"), [])
        resource = nn(resources[0] if isinstance(resources, list) and resources else UNDEF, {})
        fields = nn(prop(prop(resource, "schema"), "fields"), [])
        return {"pallet": nn(prop(dp, "pallet"), {}), "fields": [f for f in fields if not S(prop(f, "name")).endswith("__state")], "title": nn(prop(dp, "title"), prop(pin, "title"))}
    except Exception:  # noqa: BLE001
        return None


def show_cache_file(root: str, pin_sha: str) -> str:
    """``pallet show`` for a dataset, cached by the data feature per pin so a snapshot never runs pallet."""
    return os.path.join(data_dir(root), "cache", f"show-{pin_sha[:16]}.json")


def read_show(root: str, pin_sha: str) -> Any:
    try:
        return loads(_read(show_cache_file(root, pin_sha)).decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return None


# ---- export for a package ----------------------------------------------------------------


def export_pinned(root: str, pin: dict[str, Any], *, run: Runner | None = None) -> dict[str, Any]:
    """A pinned release made ready to publish, once per pin: ``pallet export`` of that release into
    ``<notebook>/data/exports/<id>-<hash>/``, checked against the pin. Returns
    ``{dir, files, via, refused, error}``. A rights refusal (exit 6) is kept with pallet's message.
    Without pallet, a release whose pin says redistribution is allowed is copied from the store."""
    d = os.path.join(data_dir(root), "exports", f"{pin['dataset_id']}-{pin['manifest_sha256'][:16]}")
    marker = os.path.join(d, ".stringer-export.json")
    if os.path.exists(marker):
        m = loads(_read(marker).decode("utf-8", "replace"))
        return {"dir": d, **m}

    def finish(m: dict[str, Any]) -> dict[str, Any]:
        os.makedirs(d, exist_ok=True)
        with open(marker, "w", encoding="utf-8", newline="") as fh:
            fh.write(stringify(m) + "\n")
        return {"dir": d, **m}

    staging = f"{d}.tmp-{secrets.token_hex(4)}"
    via = "pallet export" if run else "release copy"
    try:
        if run:
            r = run(["export", pin["dataset_id"], "--release", pin["release_id"], "--to", staging, "--store", store_dir(root), "--json"])
            if r["code"] == 6:
                return finish({"files": [], "via": "pallet export", "refused": pallet_message(r), "error": None})
            if r["code"] != 0:
                return {"dir": None, "files": [], "via": "pallet export", "refused": None, "error": pallet_message(r) or f"pallet export exited {S(r['code'])}"}
        else:
            if prop(pin, "redistribution") != "allowed":
                return finish({"files": [], "via": "release copy", "refused": f'the pin records redistribution as "{S(nn(prop(pin, "redistribution"), "unknown"))}", and pallet is not installed to say more', "error": None})
            frm = release_dir(root, pin)
            if not os.path.exists(frm):
                return {"dir": None, "files": [], "via": "release copy", "refused": None, "error": f"release {S(pin['release_id'])} is not in this notebook's store, and pallet is not installed to export it"}
            shutil.copytree(frm, staging)
            with open(os.path.join(staging, "pin.json"), "w", encoding="utf-8", newline="") as fh:
                fh.write(stringify(pin) + "\n")
        v = verify_pin_files(staging, pin)
        if not v["ok"]:
            bad = ", ".join(f"{r['path']} {r['result']}" for r in v["rows"] if r["result"] != "verified")
            return {"dir": None, "files": [], "via": via, "refused": None, "error": f"the exported copy does not match the pin: {bad}"}
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.rename(staging, d)
        files = sorted(n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n)) and not n.startswith("."))
        return finish({"files": files, "via": via, "refused": None, "error": None})
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def pallet_message(r: Any) -> str:
    """Pallet's own words for a failure: its JSON error message, else its last line on stderr."""
    m = prop(prop(prop(r, "json"), "error"), "message")
    if js.truthy(m):
        return S(m)
    lines = [x for x in js.trim(S(nn(prop(r, "stderr"), ""))).split("\n") if x]
    line = lines[-1] if lines else ""
    return re.sub(r"\Apallet:" + js.S + "*", "", line, count=1)
