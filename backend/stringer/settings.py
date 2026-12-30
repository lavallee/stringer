"""Where the server finds the desk, its own state and flip.

The environment variables:

- ``STRINGER_DESK``    the desk directory (default ``~/stringer``)
- ``STRINGER_CONFIG``  stringer's own state: agent threads, transcripts, caches (default
                       ``~/.config/stringer``). Two servers must never share one.
- ``STRINGER_FLIP``    the flip binary (default ``flip`` on PATH)
- ``STRINGER_ADMIN_MODE=dev``  wheelhouse's development identity (read by ``wheelhouse.Admin``)
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _abspath(path: str) -> str:
    # os.path.abspath, like Node's path.resolve, does not follow symlinks. Notebook paths are
    # keys in threads.json, so they must be spelled the way the first version spelled them.
    return os.path.abspath(os.path.expanduser(path))


@dataclass(frozen=True)
class Settings:
    desk: str
    config_dir: str
    flip: str = "flip"
    environ: dict[str, str] = field(default_factory=lambda: dict(os.environ), repr=False)

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if environ is None else environ)
        home = env.get("HOME") or os.path.expanduser("~")
        return cls(
            desk=_abspath(env.get("STRINGER_DESK") or os.path.join(home, "stringer")),
            config_dir=_abspath(env.get("STRINGER_CONFIG") or os.path.join(home, ".config", "stringer")),
            flip=env.get("STRINGER_FLIP") or "flip",
            environ=env,
        )
