"""A stand-in for ``codex app-server``: newline-delimited JSON-RPC on stdin and stdout, in a
child process of its own, as the real one is.

A turn streams ``FAKE_STEPS`` agent messages (each item/started, two deltas, item/completed),
``FAKE_DELAY`` seconds apart, then completes. What the message says changes that:

- "slow": 60 steps, so a test can interrupt it or drop a connection mid-turn.
- "hold" (or ``FAKE_HOLD=1`` for every turn): the turn starts and then waits for ``fake/end``
  or an interrupt.
- "fail": the turn completes with status "failed" and an error.
- "die": the process exits after the first step, mid-turn.
- "needs approval": the turn asks the client to approve a command and completes with the
  decision as its last message.
- A turn with ``outputSchema`` (a one-shot question) answers ``FAKE_ANSWER`` (default
  ``{"answer": "fake"}``) unless the prompt says "never answer".

``FAKE_START_DELAY`` delays the reply to ``turn/start`` (and the turn's start), so a test can
send a message while a turn is still starting. ``FAKE_IGNORE_INTERRUPT=1`` makes interrupts do
nothing, for the shutdown test. ``turn/steer`` fails unless ``expectedTurnId`` is the thread's
active turn, as the real one does.

Test-only methods the client may call: ``fake/threads`` (every thread with its instructions),
``fake/end {threadId, status?, text?}``, ``fake/say {message}`` (emit any notification) and
``fake/replies`` (what the client answered to our requests).

Every request is appended to the file named by ``FAKE_CODEX_LOG`` with the environment
variables the agent was given.
"""
import json
import os
import sys
import threading
import time

out_lock = threading.Lock()
turns = {}  # thread id -> {"id", "stop": Event, "end": Event, "ending": {...}}
threads = []  # {"id", "instructions", "resumed", "ephemeral", "sandbox", "approvalPolicy"}
replies = {}  # request id -> result
waiting = {}  # request id -> Event
counter = [0]
env = os.environ


def say(msg):
    with out_lock:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def record(method, params):
    path = env.get("FAKE_CODEX_LOG")
    if path:
        with open(path, "a") as handle:
            handle.write(json.dumps({"method": method, "params": params, "FLIP_HOME": env.get("FLIP_HOME"),
                                     "FLIP_ACTOR": env.get("FLIP_ACTOR"), "pid": os.getpid()}) + "\n")


def next_id(prefix):
    counter[0] += 1
    return f"{prefix}{counter[0]}"


def message(thread_id, item, text):
    say({"method": "item/started", "params": {"threadId": thread_id, "item": {"id": item, "type": "agentMessage", "text": ""}}})
    say({"method": "item/agentMessage/delta", "params": {"threadId": thread_id, "itemId": item, "delta": text[: len(text) // 2]}})
    say({"method": "item/agentMessage/delta", "params": {"threadId": thread_id, "itemId": item, "delta": text[len(text) // 2:]}})
    say({"method": "item/completed", "params": {"threadId": thread_id, "item": {"id": item, "type": "agentMessage", "text": text}}})


def complete(thread_id, turn_id, status, error=None):
    turns.pop(thread_id, None)
    turn = {"id": turn_id, "status": status, **({"error": {"message": error}} if error else {})}
    say({"method": "turn/completed", "params": {"threadId": thread_id, "turn": turn}})


def ask_server(thread_id, turn_id, method, params):
    rid = int(next_id("")) + 9000
    event = threading.Event()
    waiting[rid] = event
    say({"method": method, "id": rid, "params": {"threadId": thread_id, "turnId": turn_id, **params}})
    event.wait(30)
    return replies.get(rid)


def run_turn(thread_id, turn_id, text, turn, schema):
    started = {"method": "turn/started", "params": {"threadId": thread_id, "turn": {"id": turn_id, "status": "inProgress"}}}
    say(started)
    stop, delay = turn["stop"], float(env.get("FAKE_DELAY", "0.05"))
    if schema is not None:
        if "never answer" in text:
            stop.wait(60)
            return complete(thread_id, turn_id, "interrupted")
        message(thread_id, f"{turn_id}-a", env.get("FAKE_ANSWER", '{"answer": "fake"}'))
        return complete(thread_id, turn_id, "completed")
    if "needs approval" in text:
        result = ask_server(thread_id, turn_id, "item/commandExecution/requestApproval",
                            {"itemId": f"{turn_id}-c", "command": "curl https://example.org", "cwd": "/", "reason": "needs the network"})
        message(thread_id, f"{turn_id}-r", f"decision: {(result or {}).get('decision')}")
        return complete(thread_id, turn_id, "completed")
    if "hold" in text or env.get("FAKE_HOLD") == "1":
        while not turn["end"].wait(0.02):
            if stop.is_set() and env.get("FAKE_IGNORE_INTERRUPT") != "1":
                return complete(thread_id, turn_id, "interrupted")
        ending = turn["ending"]
        if ending.get("text"):
            message(thread_id, next_id("i"), ending["text"])
        return complete(thread_id, turn_id, ending.get("status", "completed"), ending.get("error"))
    steps = 60 if "slow" in text else int(env.get("FAKE_STEPS", "3"))
    for n in range(steps):
        if stop.wait(delay) and env.get("FAKE_IGNORE_INTERRUPT") != "1":
            return complete(thread_id, turn_id, "interrupted")
        message(thread_id, f"{turn_id}-i{n}", f"step {n} done")
        if "die" in text:
            sys.stdout.flush()
            os._exit(3)
    if "fail" in text:
        return complete(thread_id, turn_id, "failed", "the model refused")
    complete(thread_id, turn_id, "completed")


def start_turn(rid, params):
    delay = float(env.get("FAKE_START_DELAY", "0"))
    if delay:
        time.sleep(delay)
    turn_id = next_id("u")
    turn = {"id": turn_id, "stop": threading.Event(), "end": threading.Event(), "ending": {}}
    turns[params["threadId"]] = turn
    say({"id": rid, "result": {"turn": {"id": turn_id, "status": "inProgress"}}})
    text = " ".join(i.get("text", "") for i in params.get("input", []))
    threading.Thread(target=run_turn, args=(params["threadId"], turn_id, text, turn, params.get("outputSchema")), daemon=True).start()


def main():
    for line in sys.stdin:
        msg = json.loads(line)
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if method is None:  # an answer to one of our requests
            replies[rid] = msg.get("result")
            if rid in waiting:
                waiting.pop(rid).set()
            continue
        record(method, params)
        reply = lambda result, rid=rid: say({"id": rid, "result": result})  # noqa: E731
        fail = lambda text, rid=rid: say({"id": rid, "error": {"code": -32600, "message": text}})  # noqa: E731
        if method == "initialize":
            reply({"userAgent": "fake-codex/0"})
        elif method == "model/list":
            reply({"data": [{"id": "fake-model", "isDefault": True}]})
        elif method == "thread/start":
            thread = {"id": next_id("t"), "instructions": params.get("developerInstructions"), "resumed": False,
                      "ephemeral": bool(params.get("ephemeral")), "sandbox": params.get("sandbox"),
                      "approvalPolicy": params.get("approvalPolicy")}
            threads.append(thread)
            reply({"thread": {"id": thread["id"]}})
        elif method == "thread/resume":
            if params.get("threadId") == "gone":
                fail("no rollout found")
            else:
                threads.append({"id": params["threadId"], "instructions": params.get("developerInstructions"), "resumed": True,
                                "ephemeral": False, "sandbox": None, "approvalPolicy": params.get("approvalPolicy")})
                reply({"thread": {"id": params["threadId"]}})
        elif method == "turn/start":
            threading.Thread(target=start_turn, args=(rid, params), daemon=True).start()
        elif method == "turn/steer":
            turn = turns.get(params.get("threadId"))
            if not turn or turn["id"] != params.get("expectedTurnId"):
                fail("no active turn to steer")
            else:
                reply({"turnId": turn["id"]})
        elif method == "turn/interrupt":
            turn = turns.get(params.get("threadId"))
            if turn:
                turn["stop"].set()
            reply({})
        elif method == "fake/threads":
            reply({"threads": threads, "active": {t: v["id"] for t, v in turns.items()}})
        elif method == "fake/end":
            turn = turns.get(params.get("threadId"))
            if turn:
                turn["ending"] = params
                turn["end"].set()
            reply({"ended": bool(turn)})
        elif method == "fake/say":
            say(params["message"])
            reply({})
        elif method == "fake/replies":
            reply({"replies": {str(k): v for k, v in replies.items()}})
        elif rid is not None:
            say({"id": rid, "error": {"code": -32601, "message": f"unknown method {method}"}})


if __name__ == "__main__":
    main()
