"""Tests for ``stringer serve`` zero-config local launch."""
from __future__ import annotations

import os
from pathlib import Path

from stringer.cli import serve


def test_serve_creates_desk_and_config_and_uses_dev_mode(tmp_path: Path) -> None:
    desk = tmp_path / "my-desk"
    env: dict[str, str] = {"HOME": str(tmp_path)}
    seen: dict[str, object] = {}
    lines: list[str] = []

    def fake_server(host: str, port: int, server_env: dict[str, str]) -> None:
        seen["host"] = host
        seen["port"] = port
        seen["env"] = server_env

    code = serve(["--desk", str(desk), "--port", "9123"], env=env, run_server=fake_server, out=lines.append)
    assert code == 0
    assert desk.is_dir()
    assert (desk / ".stringer-config").is_dir()
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 9123
    assert env["STRINGER_DESK"] == str(desk)
    assert env["STRINGER_CONFIG"] == str(desk / ".stringer-config")
    assert env["STRINGER_ADMIN_MODE"] == "dev"
    assert any("http://127.0.0.1:9123/" in line for line in lines)


def test_serve_signin_mode_disables_dev_mode(tmp_path: Path) -> None:
    desk = tmp_path / "shared-desk"
    env: dict[str, str] = {"HOME": str(tmp_path), "STRINGER_ADMIN_MODE": "dev"}
    lines: list[str] = []

    code = serve(
        ["--desk", str(desk), "--signin", "--host", "0.0.0.0"],
        env=env,
        run_server=lambda _h, _p, _e: None,
        out=lines.append,
    )
    assert code == 0
    assert "STRINGER_ADMIN_MODE" not in env
    assert env["STRINGER_AUTH"] == "local"
    assert any("self-hosted sign-in links" in line for line in lines)


def test_serve_defaults_to_home_stringer(tmp_path: Path) -> None:
    env: dict[str, str] = {"HOME": str(tmp_path)}
    code = serve([], env=env, run_server=lambda _h, _p, _e: None, out=lambda _s: None)
    assert code == 0
    assert env["STRINGER_DESK"] == os.path.join(str(tmp_path), "stringer")
    assert (tmp_path / "stringer").is_dir()
