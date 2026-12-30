"""The hub: a file change bumps the revision once, an unchanged notebook does not, and the
picture is served with its ETag and a 304 when nothing changed."""
import asyncio
import subprocess

from starlette.testclient import TestClient
from stringer.app import create_app
from stringer.flip import Flip
from stringer.hub import Hub, ignored
from support import SLUG, calls, scratch  # noqa: F401


def add_claim_from_a_terminal(scratch, text):  # noqa: F811
    subprocess.run([scratch.flip, "--notebook", str(scratch.root), "--actor", "human:terminal", "claim", "add", text],
                   check=True, capture_output=True, env=scratch.env)


async def wait_for(predicate, seconds=5.0):
    for _ in range(int(seconds / 0.02)):
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out")


async def watching(hub, scratch, seconds=15.0):  # noqa: F811
    """Wait until the hub's watcher reports changes. The watcher starts in the background and,
    on a loaded machine, can take longer than any fixed sleep to begin watching; a change made
    before then is never seen (this was the test's race). A probe file that flip does not read
    shows it is live without changing the picture."""
    pokes = []
    poke = hub.poke
    hub.poke = lambda: (pokes.append(1), poke())
    probe = scratch.root / "watch-probe.txt"
    try:
        for i in range(int(seconds / 0.2)):
            probe.write_text(str(i))
            await asyncio.sleep(0.2)
            if pokes:
                break
        else:
            raise AssertionError("the watcher never reported a change")
        await asyncio.sleep(hub.debounce + 0.2)
        await wait_for(lambda: hub._task is None or hub._task.done(), seconds)
    finally:
        hub.poke = poke


async def test_a_file_change_bumps_the_revision_once(scratch):  # noqa: F811
    hub = Hub(SLUG, str(scratch.root), Flip(scratch.flip, scratch.env), debounce=0.1)
    sub = hub.subscribe()
    try:
        await hub.refresh()
        assert hub.rev == 1
        first = hub.etag
        await watching(hub, scratch)
        assert hub.rev == 1, "a file flip does not read changes nothing"
        add_claim_from_a_terminal(scratch, "Pipes are lead")
        await wait_for(lambda: hub.rev == 2, 15.0)
        await asyncio.sleep(0.6)  # nothing more arrives for the same change
        assert hub.rev == 2 and hub.etag != first
        assert [c["id"] for c in hub.picture["snapshot"]["claims"]] == ["C1"]
        seen = []
        while not sub.queue.empty():
            seen.append(sub.queue.get_nowait())
        assert seen == [{"type": "rev", "rev": 1, "changed": ["picture", "trail", "mine"]},
                        {"type": "rev", "rev": 2, "changed": ["picture", "trail", "mine"]}]
    finally:
        await hub.close()


async def test_an_unchanged_snapshot_keeps_its_revision_and_bytes(scratch):  # noqa: F811
    hub = Hub(SLUG, str(scratch.root), Flip(scratch.flip, scratch.env), watch=False)
    await hub.refresh()
    body, etag = hub.body, hub.etag
    await hub.refresh()  # flip reports a new `generated` time every call
    assert (hub.rev, hub.body, hub.etag) == (1, body, etag)


async def test_refreshes_asked_for_together_are_folded(scratch):  # noqa: F811
    hub = Hub(SLUG, str(scratch.root), Flip(scratch.flip, scratch.env), watch=False)
    await asyncio.gather(*(hub.refresh() for _ in range(5)))
    snapshots = [c for c in calls(scratch.root) if c["argv"] == ["snapshot"]]
    assert len(snapshots) == 1  # every refresh asked before the build began is served by it


def test_the_watch_ignores_flips_own_caches(tmp_path):
    root = str(tmp_path)
    assert ignored(root, f"{root}/.flip/counts.json")
    assert ignored(root, f"{root}/.git/index")
    assert ignored(root, f"{root}/sources/viewcache/a.html")
    assert not ignored(root, f"{root}/claims/c1.md")


def test_picture_has_an_etag_and_answers_304(scratch):  # noqa: F811
    with TestClient(create_app(scratch.settings(), dev=True, watch=False)) as client:
        first = client.get(f"/api/nb/{SLUG}/picture")
        assert first.status_code == 200
        etag = first.headers["etag"]
        assert set(first.json()) == {"snapshot", "trail", "leads", "guidance", "basis", "story"}
        again = client.get(f"/api/nb/{SLUG}/picture", headers={"If-None-Match": etag})
        assert again.status_code == 304 and again.headers["etag"] == etag
        assert client.get(f"/api/nb/{SLUG}/picture", headers={"If-None-Match": '"other"'}).status_code == 200
        missing = client.get("/api/nb/nothing-here/picture")
        assert missing.status_code == 404 and "nothing-here" in missing.json()["error"]


def test_the_desk_lists_its_notebooks(scratch):  # noqa: F811
    with TestClient(create_app(scratch.settings(), dev=True, watch=False)) as client:
        desk = client.get("/api/desk").json()
        assert [n["slug"] for n in desk["notebooks"]] == [SLUG]
        assert desk["actor"] == "human:dev" and "claim.add" in desk["actions"]
        assert desk["flip"] == "flip, version 0.0-fake" and desk["kinds"][0]["id"] == "pursuit"
