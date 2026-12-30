"""The role checks and ``stringer doctor``: the doctor's text, JSON and exit
codes on a faked machine are held to recorded outputs."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from recorded import recorded
from stringer.cli import doctor
from stringer.logic.roles import ROLES, parse_config_show, parse_version, version_at_least
from stringer.roles import check_roles, doctor_fails, program_of
from stringer.roles import run as default_run

CONFIG_WITH = """[fetchers]
  web  flip-fetch {url} {dest}
[research]
  find  flip-research find {query}
  ask   flip-research ask {query}
flip runs these verbatim.
"""
CONFIG_WITHOUT = """[fetchers]
  web  flip-fetch {url} {dest}
flip runs these verbatim.
"""


def machine(cmds, programs=None):
    """A fake machine: ``cmds`` maps "bin arg arg" to a result, or to nothing (binary absent)."""
    calls = []
    bins = {k.split(" ")[0] for k in cmds}

    async def run(binary, args, **_):
        key = " ".join([binary, *args])
        calls.append(key)
        hit = cmds.get(key)
        if hit is None:
            return ({"ok": False, "code": 2, "stdout": "", "stderr": "usage error"} if binary in bins
                    else {"ok": False, "missing": True, "stdout": "", "stderr": ""})
        return {"ok": True, "code": 0, "stderr": "", **({"stdout": hit} if isinstance(hit, str) else hit)}

    def which(p):
        return p in programs if programs is not None else True

    return run, which, calls


GOOD = {
    "flip --version": "flip, version 0.26.0",
    "flip config show": CONFIG_WITH,
    "codex --version": "codex-cli 0.171.0",
    "codex login status": "Logged in using ChatGPT",
    "pallet --version": "pallet 0.1.0",
    "vizier --version": "vizier 0.2.0",
    "vizier show --help": "Usage: vizier show",
    "toucan --version": "0.19.0",
}


async def check(cmds, programs=None, env=None):
    run, which, _ = machine(cmds, programs)
    states = await check_roles(env={"PATH": "", **(env or {})}, run=run, which=which)
    return {s["id"]: s for s in states}


def without(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def test_every_declared_role_has_the_documented_fields():
    assert [r["id"] for r in ROLES] == ["flip", "agent", "capture", "research.find", "research.ask", "data", "figures", "map", "publish"]
    for r in ROLES:
        for k in ["purpose", "filledBy", "check", "without", "openDefault", "fix"]:
            assert r[k], f"{r['id']}.{k}"
    assert [r["id"] for r in ROLES if r["required"]] == ["flip"]


async def test_with_everything_in_place_every_role_is_ready_and_no_probe_spends_anything():
    run, which, calls = machine(GOOD)
    states = await check_roles(env={"PATH": ""}, run=run, which=which)
    assert all(s["state"] == "ready" for s in states), [s for s in states if s["state"] != "ready"]
    assert all(s["fix"] == "" for s in states)
    for c in calls:
        assert re.search(r"--version|--help|config show|login status", c)


async def test_flip_absent_is_missing_old_is_broken_unreadable_is_broken():
    s1 = await check({})
    assert s1["flip"]["state"] == "missing"
    assert s1["research.find"]["state"] == "broken"  # cannot tell without flip
    s2 = await check({**GOOD, "flip --version": "flip, version 0.25.9"})
    assert s2["flip"]["state"] == "broken"
    assert re.search(r"older than the 0\.26\.0", s2["flip"]["detail"])
    assert (await check({**GOOD, "flip --version": "banana"}))["flip"]["state"] == "broken"
    assert (await check({**GOOD, "flip --version": "flip, version 0.30.1"}))["flip"]["state"] == "ready"


async def test_flip_honours_stringer_flip():
    s = await check({"myflip --version": "flip, version 0.26.0", "myflip config show": CONFIG_WITH}, env={"STRINGER_FLIP": "myflip"})
    assert s["flip"]["state"] == "ready"
    assert s["capture"]["state"] == "ready"


async def test_agent_missing_installed_but_signed_out_ready():
    assert (await check(without(GOOD, "codex --version", "codex login status")))["agent"]["state"] == "missing"
    out = await check({**GOOD, "codex login status": {"ok": False, "code": 1, "stdout": "", "stderr": "Not logged in"}})
    assert out["agent"]["state"] == "broken"
    assert out["agent"]["fix"] == "codex login"
    assert (await check(GOOD))["agent"]["state"] == "ready"


async def test_research_roles_follow_the_flip_config():
    absent = await check({**GOOD, "flip config show": CONFIG_WITHOUT})
    for rid in ["research.find", "research.ask"]:
        assert absent[rid]["state"] == "missing"
        assert re.fullmatch(r'\[research\]\n(find|ask) = "flip-research (find|ask) \{query\}"', absent[rid]["fix"])
    assert absent["capture"]["state"] == "ready"
    present = await check(GOOD)
    assert present["research.find"]["state"] == "ready" and present["research.ask"]["state"] == "ready"
    gone = await check(GOOD, programs=["flip-fetch"])
    assert gone["research.find"]["state"] == "broken"
    assert "flip-research was not found" in gone["research.find"]["detail"]
    assert gone["capture"]["state"] == "ready"


async def test_capture_no_fetchers_is_missing_with_the_init_fix_no_config_at_all_too():
    none = await check({**GOOD, "flip config show": {"ok": False, "code": 1, "stdout": "", "stderr": "config.toml does not exist"}})
    assert none["capture"]["state"] == "missing"
    assert none["capture"]["fix"] == "flip config init"
    assert none["flip"]["state"] == "ready"
    empty = await check({**GOOD, "flip config show": "[research]\n  find  x {query}\n"})
    assert empty["capture"]["state"] == "missing"


async def test_data_and_map_absent_present_failing():
    s = await check(without(GOOD, "pallet --version", "toucan --version"))
    assert s["data"]["state"] == "optional-missing" and s["map"]["state"] == "optional-missing"
    assert (await check(GOOD))["data"]["state"] == "ready"
    boom = {"ok": False, "code": 1, "stdout": "", "stderr": "boom"}
    assert (await check({**GOOD, "pallet --version": boom, "pallet --help": boom}))["data"]["state"] == "broken"


async def test_figures_absent_show_missing_show_present_and_no_version_flag():
    rest = without(GOOD, "vizier --version", "vizier show --help")
    assert (await check(rest))["figures"]["state"] == "optional-missing"
    a = await check(without(GOOD, "vizier show --help"))
    assert a["figures"]["state"] == "optional-missing"
    assert "no show command" in a["figures"]["detail"]
    assert (await check(GOOD))["figures"]["state"] == "ready"
    no_flag = await check({**rest, "vizier --help": "Usage: vizier", "vizier show --help": "Usage: vizier show"})
    assert no_flag["figures"]["state"] == "ready"
    assert "no --version flag" in no_flag["figures"]["detail"]


async def test_publish_default_good_no_dir_missing_program():
    assert (await check(GOOD))["publish"]["state"] == "ready"
    assert (await check(GOOD, env={"STRINGER_PUBLISH_COMMAND": "upload {dir}"}))["publish"]["state"] == "ready"
    assert (await check(GOOD, env={"STRINGER_PUBLISH_COMMAND": "upload now"}))["publish"]["state"] == "broken"
    gone = await check(GOOD, programs=["flip-fetch", "flip-research"], env={"STRINGER_PUBLISH_COMMAND": "upload {dir}"})
    assert gone["publish"]["state"] == "broken"


async def test_a_runner_that_throws_never_takes_the_check_down():
    async def nope(*a, **k):
        raise RuntimeError("nope")
    states = await check_roles(env={}, run=nope, which=lambda p: False)
    assert len(states) == len(ROLES)
    assert all(s["state"] in ("ready", "missing", "broken", "optional-missing") for s in states)


def test_parsers():
    assert parse_config_show(CONFIG_WITH) == {"fetchers": {"web": "flip-fetch {url} {dest}"},
                                              "research": {"find": "flip-research find {query}", "ask": "flip-research ask {query}"}}
    assert parse_version("flip, version 0.26.0") == [0, 26, 0]
    assert version_at_least([0, 26, 0], [0, 26, 0]) and version_at_least([1, 0, 0], [0, 26, 0]) and not version_at_least([0, 25, 9], [0, 26, 0])
    assert program_of("FOO=1 uv run x {query}") == "uv"


async def test_doctor_exit_codes_text_json_shape_init():
    async def run(cmds, argv, env=None):
        lines = []
        r, which, _ = machine(cmds)
        code = await doctor(argv, check=lambda: check_roles(env={"PATH": "", **(env or {})}, run=r, which=which), out=lines.append)
        return code, "\n".join(lines)

    code, text = await run(GOOD, [])
    assert code == 0 and "The workbench can run" in text
    code, text = await run({}, [])
    assert code == 1 and re.search(r"MISSING\s+flip", text)
    assert (await run({**GOOD, "flip --version": "flip, version 0.1.0"}, []))[0] == 1
    # only optional roles absent: still exit 0
    no_data = without(GOOD, "pallet --version")
    code, text = await run(no_data, [])
    assert code == 0 and re.search(r"not set\s+data", text)
    as_json = json.loads((await run(no_data, ["--json"]))[1])
    assert as_json["ok"] is True
    assert len(as_json["roles"]) == len(ROLES)
    assert sorted(as_json["roles"][0]) == ["detail", "fix", "id", "purpose", "required", "state", "title", "without"]
    assert json.loads((await run({}, ["--json"]))[1])["ok"] is False
    code, text = await run({}, ["--init"])
    assert code == 0
    assert 'find = "flip-research find {query}"' in text and 'ask = "flip-research ask {query}"' in text
    assert doctor_fails([{"required": True, "state": "ready"}, {"required": False, "state": "broken"}]) is False


async def test_the_default_runner_reports_missing_failing_and_timed_out_programs(tmp_path):
    assert (await default_run("no-such-program-here", [], env={"PATH": str(tmp_path)}))["missing"] is True
    script = tmp_path / "slow"
    script.write_text("#!/bin/sh\necho out; echo err >&2; exit 3\n")
    script.chmod(0o755)
    got = await default_run(str(script), [], env={"PATH": str(tmp_path)})
    assert got == {"ok": False, "code": 3, "stdout": "out\n", "stderr": "err\n", "missing": False}
    script.write_text("#!/bin/sh\nsleep 5\n")
    assert (await default_run(str(script), [], env={}, timeout=0.2))["ok"] is False


# --- the doctor as a command, on faked machines ---------------------------------------------------------------

def fake_bin(folder: Path, programs: dict[str, str]) -> Path:
    """Shell scripts that print what each probe should see. ``programs`` maps a name to a body."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in programs.items():
        path = folder / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
    return folder


def answer(cases: dict[str, str]) -> str:
    """A body that prints by its arguments: ``{"--version": "text", "*": "exit 2"}``."""
    lines = ['case "$*" in']
    for args, action in cases.items():
        lines.append(f'  {"*" if args == "*" else repr(args)}) {action} ;;')
    lines.append("esac")
    return "\n".join(lines) + "\n"


def say(text: str) -> str:
    return "printf '%s\\n' " + " ".join(repr(line) for line in text.splitlines())


MACHINES = {
    "everything": {
        "flip": answer({"--version": say("flip, version 0.26.0"), "config show": say(CONFIG_WITH)}),
        "flip-fetch": "", "flip-research": "",
        "codex": answer({"--version": say("WARNING: banner\ncodex-cli 0.171.0"), "login status": say("Logged in using ChatGPT")}),
        "pallet": answer({"--version": say("pallet 0.1.0")}),
        "vizier": answer({"--version": say("vizier 0.2.0"), "show --help": say("Usage: vizier show")}),
        "toucan": answer({"--version": say("0.19.0")}),
    },
    "sparse": {
        "flip": answer({"--version": say("flip, version 0.25.1"), "*": "echo 'config.toml does not exist' >&2; exit 1"}),
        "codex": answer({"--version": say("codex-cli 0.1.0"), "*": "echo 'Not logged in' >&2; exit 1"}),
        "vizier": answer({"--help": say("Usage: vizier"), "*": "exit 2"}),
        "pallet": "echo boom >&2; exit 1\n",
    },
    "nothing": {},
}


@pytest.mark.parametrize("name", sorted(MACHINES))
@pytest.mark.parametrize("argv", [[], ["--json"], ["--init"]])
def test_the_doctor_says_what_was_recorded(tmp_path, name, argv):
    folder = fake_bin(tmp_path / "bin", MACHINES[name])
    env = {"PATH": str(folder), "HOME": str(tmp_path), "STRINGER_PUBLISH_COMMAND": "upload {dir}" if name == "sparse" else ""}
    env = {k: v for k, v in env.items() if v}
    got = subprocess.run([sys.executable, "-m", "stringer.cli", "doctor", *argv], capture_output=True, check=False, text=True, timeout=120,
                         env={**env, "PYTHONPATH": os.pathsep.join(sys.path)}, cwd=tmp_path)
    want = recorded("doctor")[" ".join([name, *argv])]
    assert (got.returncode, got.stdout) == (want["code"], want["stdout"]), got.stderr
