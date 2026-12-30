"""The flip runner against a fake flip binary, and the desk listing."""
import asyncio

import pytest
from stringer.flip import Flip, FlipError, describe, list_notebooks, snapshot, trail
from support import calls, fake_flip_binary, make_notebook, scratch  # noqa: F401


async def test_runs_flip_in_the_notebook_with_the_actor(scratch):  # noqa: F811
    flip = Flip(scratch.flip, scratch.env)
    out = await flip.run(str(scratch.root), ["claim", "add", "Pipes are lead", "--source", "A1"], actor="human:ada")
    assert out.strip() == "C1"
    assert calls(scratch.root)[-1] == {"argv": ["claim", "add", "Pipes are lead", "--source", "A1"], "actor": "human:ada"}


async def test_an_argument_is_never_split_or_interpreted(scratch):  # noqa: F811
    flip = Flip(scratch.flip, scratch.env)
    text = "it's $HOME; `rm -rf /` && echo \"x\""
    await flip.run(str(scratch.root), ["claim", "add", text])
    assert calls(scratch.root)[-1]["argv"][2] == text


async def test_a_failure_carries_the_last_six_lines_flip_printed(scratch):  # noqa: F811
    flip = Flip(scratch.flip, scratch.env)
    with pytest.raises(FlipError) as caught:
        await flip.run(str(scratch.root), ["fail"])
    assert str(caught.value) == "\n".join(f"line {n}" for n in range(4, 10))
    assert caught.value.code == 3


async def test_a_slow_flip_is_stopped_at_the_timeout(scratch):  # noqa: F811
    flip = Flip(scratch.flip, scratch.env)
    started = asyncio.get_running_loop().time()
    with pytest.raises(FlipError, match="timed out"):
        await flip.run(str(scratch.root), ["sleep"], timeout=0.5)
    assert asyncio.get_running_loop().time() - started < 5


async def test_a_missing_binary_is_a_flip_error(scratch):  # noqa: F811
    with pytest.raises(FlipError):
        await Flip(str(scratch.tmp / "no-such-flip"), scratch.env).run(str(scratch.root), ["snapshot"])


async def test_snapshot_and_trail(scratch):  # noqa: F811
    flip = Flip(scratch.flip, scratch.env)
    await flip.run(str(scratch.root), ["claim", "add", "Pipes are lead"], actor="human:ada")
    snap = await snapshot(flip, str(scratch.root))
    assert [c["id"] for c in snap["claims"]] == ["C1"]
    rows = trail(snap)
    assert rows[-1]["verb"] == "Asserted" and rows[-1]["text"] == "Pipes are lead" and rows[-1]["ref"] == "C1"


def test_describe_speaks_a_reporters_words():
    assert describe({"op": "claim.status", "to": "verified"}) == {"verb": "Banked", "text": ""}
    assert describe({"op": "claim.status", "from": "asserted", "to": "needs-2nd"})["text"] == "asserted to needs-2nd"
    assert describe({"op": "claim.recheck"})["verb"] == "Re-checked"
    assert describe({"op": "thing.made_up"})["verb"] == "thing made up"


def test_lists_notebooks_newest_first_one_level_down(tmp_path):
    make_notebook(tmp_path, "older")
    beat = tmp_path / "beat"
    beat.mkdir()
    newer = make_notebook(beat, "newer")
    (newer / "index.md").write_text((newer / "index.md").read_text().replace("2026-11-20", "2026-11-22"))
    (tmp_path / ".hidden").mkdir()
    found = list_notebooks(str(tmp_path))
    assert [n["slug"] for n in found] == ["newer", "older"]
    assert found[0]["path"] == str(newer) and found[0]["title"] == "Pipes"
