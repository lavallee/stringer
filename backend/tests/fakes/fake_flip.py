"""A stand-in for the flip CLI, enough for the server's tests.

The notebook's state is ``<root>/state.json`` (claims, events). Every call is appended to
``<root>/calls.jsonl``. ``snapshot`` reports a fresh ``generated`` time on every call, as flip
does, so a test can check that an unchanged notebook keeps its revision.
"""
import json
import os
import sys
import time
from datetime import UTC, datetime


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def main(argv):
    root = actor = None
    while argv and argv[0] in ("--notebook", "--actor"):
        flag, value, argv = argv[0], argv[1], argv[2:]
        if flag == "--notebook":
            root = value
        else:
            actor = value
    if argv[:1] == ["--version"]:
        print("flip, version 0.0-fake")
        return 0
    if argv[:2] == ["kind", "list"]:
        print(json.dumps([{"id": "pursuit", "summary": "A question pursued"}]))
        return 0
    if argv[:1] == ["new"]:
        slug = argv[1]
        dest = argv[argv.index("--dest") + 1] if "--dest" in argv else slug
        title = argv[argv.index("--title") + 1] if "--title" in argv else slug
        os.makedirs(dest, exist_ok=True)
        with open(os.path.join(dest, "index.md"), "w") as handle:
            handle.write(f"---\nflip: '0.9'\nslug: {slug}\ntitle: {title}\nkind: pursuit\nupdated: '2026-12-13'\n---\n\n# {title}\n")
        with open(os.path.join(dest, "state.json"), "w") as handle:
            json.dump({"title": title, "claims": [], "events": []}, handle)
        print(dest)
        return 0
    if root is None:
        print("no notebook", file=sys.stderr)
        return 2
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({"argv": argv, "actor": actor}) + "\n")
    path = os.path.join(root, "state.json")
    with open(path) as handle:
        state = json.load(handle)
    if argv[:1] == ["snapshot"]:
        print(json.dumps({"schema": "flip-snapshot/1", "generated": now(), "root": root,
                          "notebook": {"title": state.get("title", "Test"), "kind": "pursuit"},
                          "sources": [], "claims": state["claims"], "questions": state.get("questions", []),
                          "decisions": [], "sessions": [], "forecasts": [], "commissions": [], "passed": [],
                          "leads": [], "directives": [], "log": []}))
        return 0
    if argv[:2] == ["events", "--json"]:
        print(json.dumps({"events": state["events"]}))
        return 0
    if argv[:2] == ["claim", "add"]:
        text = argv[2]
        sources = [argv[i + 1] for i, a in enumerate(argv) if a == "--source"]
        cid = f"C{len(state['claims']) + 1}"
        state["claims"].append({"id": cid, "text": text, "status": "asserted", "sources": sources, "by": actor, "at": now()})
        state["events"].append({"ts": now(), "actor": actor, "op": "claim.add", "id": cid, "text": text})
        with open(f"{path}.tmp", "w") as handle:  # then replaced in one step: a reader never sees half
            json.dump(state, handle)
        os.replace(f"{path}.tmp", path)
        print(cid)
        return 0
    if argv[:1] == ["add-source"]:
        target = argv[1] if len(argv) > 1 else ""
        if not target.startswith(("http://", "https://", "10.")) and not os.path.isfile(target):
            print(f"File not found: {target}", file=sys.stderr)
            return 1
        print("A1")
        return 0
    if argv[:1] == ["fail"]:
        for n in range(1, 10):
            print(f"line {n}", file=sys.stderr)
        return 3
    if argv[:1] == ["sleep"]:
        time.sleep(30)
        return 0
    print(f"Error: No such command '{argv[0] if argv else ''}'.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
