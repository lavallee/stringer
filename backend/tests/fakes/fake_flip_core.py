"""The fake flip with the rest of what the core routes call: the whole snapshot from
``state.json`` (sources, questions, passed, leads, directives, log, notebook), ``new``,
``source read``, ``claim status``, ``directive add``, ``question list|add``, ``log`` and
``transcript read``. Anything else falls through to ``fake_flip.py``.

``new`` is run outside a notebook, so its calls go to ``<desk>/desk-calls.jsonl`` (the
working directory the server runs it in).
"""
import json
import os
import runpy
import sys

BASE = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_flip.py"))
now = BASE["now"]


def save(path, state):
    # In one step, so a `snapshot` running at the same moment never reads half a file.
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as handle:
        json.dump(state, handle)
    os.replace(tmp, path)


def main(argv):
    full = list(argv)
    root = actor = None
    while argv and argv[0] in ("--notebook", "--actor"):
        flag, value, argv = argv[0], argv[1], argv[2:]
        if flag == "--notebook":
            root = value
        else:
            actor = value
    if argv[:1] == ["new"]:
        with open(os.path.join(os.getcwd(), "desk-calls.jsonl"), "a") as log:
            log.write(json.dumps({"argv": argv, "actor": actor}) + "\n")
        slug = argv[1]
        opts = dict(zip(argv[2::2], argv[3::2]))
        dest = opts["--dest"]
        os.makedirs(dest)
        with open(os.path.join(dest, "index.md"), "w") as handle:
            handle.write(f"---\nflip: '0.9'\nslug: {slug}\ntitle: {opts['--title']}\nkind: {opts['--kind']}\n---\n")
        questions = [{"id": "Q1", "text": opts["--title"], "status": "open"}] if opts["--kind"] == "pursuit" else []
        save(os.path.join(dest, "state.json"), {"title": opts["--title"], "claims": [], "events": [], "questions": questions})
        print(f"created {dest}")
        return 0
    handled = argv[:1] in (["snapshot"], ["log"]) or argv[:2] in (["source", "read"], ["claim", "status"], ["directive", "add"],
                                                                  ["question", "list"], ["question", "add"], ["transcript", "read"])
    if root is None or not handled:
        return BASE["main"](full)
    path = os.path.join(root, "state.json")
    with open(path) as handle:
        state = json.load(handle)
    with open(os.path.join(root, "calls.jsonl"), "a") as log:
        log.write(json.dumps({"argv": argv, "actor": actor}) + "\n")
    if argv[:1] == ["snapshot"]:
        print(json.dumps({"schema": "flip-snapshot/1", "generated": now(), "root": root,
                          "notebook": state.get("notebook") or {"title": state.get("title", "Test"), "kind": "pursuit"},
                          "sources": state.get("sources", []), "claims": state["claims"], "questions": state.get("questions", []),
                          "decisions": state.get("decisions", []), "sessions": [], "forecasts": [], "commissions": [],
                          "passed": state.get("passed", []), "leads": state.get("leads", []),
                          "directives": state.get("directives", []), "log": state.get("log", [])}))
        return 0
    if argv[:2] == ["source", "read"]:
        for s in state.get("sources", []):
            if s["id"] == argv[2]:
                s.setdefault("read_by", []).append({"actor": actor, "ts": now()})
        state["events"].append({"ts": now(), "actor": actor, "op": "source.read", "id": argv[2]})
    elif argv[:2] == ["claim", "status"]:
        for c in state["claims"]:
            if c["id"] == argv[2]:
                c["status"] = argv[3]
        state["events"].append({"ts": now(), "actor": actor, "op": "claim.status", "id": argv[2], "to": argv[3]})
    elif argv[:2] == ["directive", "add"]:
        n = len(state.setdefault("directives", [])) + 1
        state["directives"].append({"id": f"DR{n}", "text": argv[2], "state": "active", "actor": actor, "ts": now()})
        state["events"].append({"ts": now(), "actor": actor, "op": "directive.add", "id": f"DR{n}", "text": argv[2]})
    elif argv[:3] == ["question", "list", "--json"]:
        print(json.dumps(state.get("questions", [])))
        return 0
    elif argv[:2] == ["question", "add"]:
        questions = state.setdefault("questions", [])
        questions.append({"id": f"Q{len(questions) + 1}", "text": argv[2], "status": "open"})
    elif argv[:1] == ["log"]:
        state.setdefault("log", []).append({"ts": now(), "text": argv[1], "actor": actor})
    elif argv[:2] == ["transcript", "read"]:
        print(json.dumps({"transcript": argv[2], "anchor": argv[3], "text": "What was said."}))
        return 0
    save(path, state)
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
