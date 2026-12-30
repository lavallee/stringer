"""The environment the agent runs in.

Two things are arranged so that the sandbox, not good behaviour, keeps the agent's hands off
the machine's flip setup:

- FLIP_HOME is an overlay: every entry of the real flip home is a symlink to it, so the agent
  reads the real configuration but cannot write it (the real directory is outside its writable
  roots). Only flip's small state files are real copies it may change.
- If the workbench was pointed at a particular flip binary, the agent gets that same one first
  on PATH through a directory holding nothing else. Putting the binary's own directory on PATH
  would also swap in its Python, and the machine's fetchers with it.
"""
from __future__ import annotations

import os
import shutil

#: flip's own state files: the agent's copies may change; everything else in flip's home is configuration.
FLIP_STATE = {".fetch-hosts.json", "index.jsonl"}


def _home(environ: dict[str, str]) -> str:
    return environ.get("HOME") or os.path.expanduser("~")


def flip_home_overlay(state_dir: str) -> str:
    return os.path.join(state_dir, "flip-home")


def agent_env(state_dir: str, environ: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if environ is None else environ)
    real = env["FLIP_HOME"] if "FLIP_HOME" in env else os.path.join(_home(env), ".flip")
    overlay = flip_home_overlay(state_dir)
    os.makedirs(overlay, exist_ok=True)
    for name in os.listdir(overlay):
        path = os.path.join(overlay, name)
        if os.path.islink(path):
            os.unlink(path)
    for name in os.listdir(real) if os.path.exists(real) else []:
        to = os.path.join(overlay, name)
        if name in FLIP_STATE:
            if not os.path.exists(to):
                shutil.copyfile(os.path.join(real, name), to)
        elif not os.path.exists(to):
            os.symlink(os.path.join(real, name), to)
    path = env.get("PATH", "")
    flip_bin = env.get("STRINGER_FLIP")
    if flip_bin and os.path.isabs(flip_bin):
        bin_dir = os.path.join(state_dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        try:
            os.unlink(os.path.join(bin_dir, "flip"))
        except OSError:
            pass
        os.symlink(flip_bin, os.path.join(bin_dir, "flip"))
        path = f"{bin_dir}{os.pathsep}{path}"
    return {**env, "PATH": path, "FLIP_HOME": overlay, "FLIP_ACTOR": env.get("STRINGER_AGENT_ACTOR", "agent:codex")}


def writable_roots(notebook: str, state_dir: str, environ: dict[str, str] | None = None) -> list[str]:
    """Where a turn may write: the notebook, the flip home overlay and flip's capture cache."""
    env = os.environ if environ is None else environ
    return [notebook, flip_home_overlay(state_dir), os.path.join(_home(dict(env)), ".cache", "flip")]
