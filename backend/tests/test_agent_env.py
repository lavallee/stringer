"""The agent's environment: the flip home overlay and the single-binary PATH directory."""
import os

from stringer.agent.env import agent_env, writable_roots


def test_the_agent_reads_the_real_flip_configuration_through_links_and_owns_only_state_files(tmp_path):
    home, state = tmp_path / "flip", tmp_path / "state"
    (home / "kinds").mkdir(parents=True)
    (home / "config.toml").write_text("real")
    (home / "index.jsonl").write_text("{}\n")
    environ = {"PATH": "/usr/bin", "FLIP_HOME": str(home), "STRINGER_FLIP": "/opt/somewhere/bin/flip", "HOME": str(tmp_path)}
    env = agent_env(str(state), environ)
    overlay = state / "flip-home"
    assert env["FLIP_HOME"] == str(overlay)
    assert os.readlink(overlay / "config.toml") == str(home / "config.toml")
    assert os.readlink(overlay / "kinds") == str(home / "kinds")
    assert not (overlay / "index.jsonl").is_symlink()
    # Changing its own state copy leaves the real one alone.
    (overlay / "index.jsonl").write_text("changed")
    assert (home / "index.jsonl").read_text() == "{}\n"
    # The pinned flip is first on PATH, alone in its directory.
    assert env["PATH"].split(":")[0] == str(state / "bin")
    assert os.readlink(state / "bin" / "flip") == "/opt/somewhere/bin/flip"
    assert os.listdir(state / "bin") == ["flip"]
    assert env["FLIP_ACTOR"] == "agent:codex"
    agent_env(str(state), environ)  # idempotent
    assert (overlay / "index.jsonl").read_text() == "changed"


def test_a_flip_found_on_path_is_left_alone(tmp_path):
    env = agent_env(str(tmp_path / "state"), {"PATH": "/usr/bin", "STRINGER_FLIP": "flip", "HOME": str(tmp_path),
                                              "STRINGER_AGENT_ACTOR": "agent:other"})
    assert env["PATH"] == "/usr/bin" and env["FLIP_ACTOR"] == "agent:other"
    assert env["FLIP_HOME"] == str(tmp_path / "state" / "flip-home")


def test_a_turn_may_write_the_notebook_the_overlay_and_flips_cache(tmp_path):
    assert writable_roots("/nb", str(tmp_path), {"HOME": "/h"}) == ["/nb", str(tmp_path / "flip-home"), "/h/.cache/flip"]


def test_the_overlay_follows_the_real_home_and_keeps_the_agents_own_state(tmp_path):
    home, state = tmp_path / "flip", tmp_path / "state"
    home.mkdir()
    (home / "config.toml").write_text("real")
    (home / "plugins.toml").write_text("real")
    (home / ".fetch-hosts.json").write_text("{}")
    environ = {"PATH": "/usr/bin", "FLIP_HOME": str(home), "HOME": str(tmp_path)}
    agent_env(str(state), environ)
    overlay = state / "flip-home"
    assert sorted(os.listdir(overlay)) == [".fetch-hosts.json", "config.toml", "plugins.toml"]
    assert not (overlay / ".fetch-hosts.json").is_symlink()
    (overlay / ".fetch-hosts.json").write_text('{"agent": 1}')
    # Configuration removed from the real home leaves the overlay; the agent's state copy stays.
    (home / "plugins.toml").unlink()
    (home / ".fetch-hosts.json").write_text('{"changed": 1}')
    agent_env(str(state), environ)
    assert sorted(os.listdir(overlay)) == [".fetch-hosts.json", "config.toml"]
    assert (overlay / ".fetch-hosts.json").read_text() == '{"agent": 1}'


def test_without_flip_home_the_users_own_is_read(tmp_path):
    (tmp_path / ".flip").mkdir()
    (tmp_path / ".flip" / "config.toml").write_text("x")
    env = agent_env(str(tmp_path / "state"), {"PATH": "/usr/bin", "HOME": str(tmp_path)})
    assert os.readlink(tmp_path / "state" / "flip-home" / "config.toml") == str(tmp_path / ".flip" / "config.toml")
    assert env["HOME"] == str(tmp_path) and env["FLIP_ACTOR"] == "agent:codex"
    assert agent_env(str(tmp_path / "s2"), {"PATH": "/usr/bin", "HOME": str(tmp_path / "nowhere")})["FLIP_HOME"].endswith("flip-home")
