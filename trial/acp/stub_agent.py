#!/usr/bin/env python3
# Copyright 2026 agents authors
# SPDX-License-Identifier: Apache-2.0
"""A stand-in for `duo acp`, with no model and no network, for the tests here.

Its messages have the shape that the code of duo 10.11.0 gives them. It does what
a prompt says, one step per line:

    read F | write F | run COMMAND | say TEXT | recall | plan | fail

and ends its answer with the last word of the directory's AGENTS.md, if there is one.

`run` asks first, `write` doesn't, in plan mode `write` is refused. Any other line
is ignored. Sessions are kept in $STUB_STATE. STUB_SIGNED_OUT=1 refuses sessions.
"""
import json, os, queue, subprocess, sys, threading, time, uuid

STATE = os.environ.get("STUB_STATE", "")
inbox, prompts, answers = queue.Queue(), queue.Queue(), {}
cancelled, lock = threading.Event(), threading.Lock()
session = {"id": None, "cwd": None, "mode": "build", "log": []}
count = 0


def send(message):
    with lock:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        sys.stdout.flush()


def update(**fields):
    send({"method": "session/update", "params": {"sessionId": session["id"], "update": fields}})


def say(text):
    update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": text})


def path_of(sid):
    return os.path.join(STATE, sid + ".json")


def save():
    if STATE:
        with open(path_of(session["id"]), "w") as f:
            json.dump(session, f)


def config():
    return [
        {"id": "mode", "currentValue": session["mode"], "options": [{"value": "build"}, {"value": "plan"}]},
        {"id": "model", "currentValue": "stub_model", "options": [{"value": "stub_model"}]},
    ]


def ask(call):
    global count
    count += 1
    rid = "q%d" % count
    answers[rid] = queue.Queue()
    options = [
        {"optionId": "approve-once", "name": "Approve once", "kind": "allow_once"},
        {"optionId": "approve-session", "name": "Approve for session", "kind": "allow_always"},
        {"optionId": "reject", "name": "Reject", "kind": "reject_once"},
    ]
    send({"id": rid, "method": "session/request_permission",
          "params": {"sessionId": session["id"], "toolCall": call, "options": options}})
    return answers[rid].get()["outcome"]


def tool(line):
    word, _, rest = line.partition(" ")
    tid = "t" + uuid.uuid4().hex[:6]
    if word == "run":
        call = {"toolCallId": tid, "title": rest, "kind": "execute", "rawInput": {"command": rest}}
    else:
        call = {"toolCallId": tid, "title": rest, "kind": "read" if word == "read" else "edit",
                "rawInput": {"filepath": rest},
                "locations": [{"path": os.path.join(session["cwd"], rest)}]}
    update(sessionUpdate="tool_call", status="pending", **call)
    done = "completed"
    if word == "run":
        outcome = ask(call)
        if outcome["outcome"] == "cancelled":
            cancelled.set()
            done = "failed"
        elif outcome["optionId"] == "reject":
            say("That was refused. ")
            done = "failed"
        else:
            p = subprocess.Popen(rest, shell=True, cwd=session["cwd"], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            while p.poll() is None and not cancelled.is_set():
                time.sleep(0.02)
            if p.poll() is None:
                os.killpg(p.pid, 15)
                done = "failed"
            else:
                call["content"] = [{"type": "content", "content": {"type": "text", "text": p.stdout.read().decode()}}]
    elif word == "write":
        if session["mode"] == "plan":
            done = "failed"
        else:
            with open(os.path.join(session["cwd"], rest), "w") as f:
                f.write("hello\n")
    else:
        with open(os.path.join(session["cwd"], rest)) as f:
            session["log"].append(f.read().strip())
    extra = {"content": call["content"]} if "content" in call else {}
    update(sessionUpdate="tool_call_update", toolCallId=tid, status=done, **extra)


def turn(rid, text):
    cancelled.clear()
    for raw in text.splitlines():
        line = raw.strip().lstrip("0123456789. ")
        word, _, rest = line.partition(" ")
        if cancelled.is_set():
            break
        if word in ("read", "write", "run") and rest:
            tool(line)
        elif word == "say":
            say(rest)
        elif line == "recall" or line.startswith("Which word was in"):
            say("I read: " + ", ".join(session["log"]))
        elif line == "plan":
            update(sessionUpdate="plan", entries=[{"content": "one", "priority": "medium", "status": "completed"}])
        elif line == "fail":
            send({"id": rid, "error": {"code": -32603, "message": "The session failed."}})
            return
        elif line == "env-unknown":
            send({"id": "x1", "method": "fs/read_text_file", "params": {}})
    if session["cwd"] and os.path.exists(os.path.join(session["cwd"], "AGENTS.md")):
        with open(os.path.join(session["cwd"], "AGENTS.md")) as f:
            say(" " + f.read().split()[-1])
    update(sessionUpdate="usage_update", used=1200, size=200000)
    save()
    send({"id": rid, "result": {"stopReason": "cancelled" if cancelled.is_set() else "end_turn"}})


def worker():
    while True:
        turn(*prompts.get())


def handle(m):
    rid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if method is None:
        if rid in answers and "result" in m:
            answers[rid].put(m["result"])
        return
    if method == "session/cancel":
        cancelled.set()
        return
    if method == "initialize":
        result = {"protocolVersion": 1, "agentInfo": {"name": "stub", "version": "0"},
                  "agentCapabilities": {"loadSession": True, "sessionCapabilities": {"resume": {}, "close": {}}},
                  "authMethods": [{"id": "local-credentials", "name": "Use local credentials"}]}
    elif method in ("session/new", "session/load", "session/resume"):
        if os.environ.get("STUB_SIGNED_OUT"):
            return send({"id": rid, "error": {"code": -32000, "message": "Authentication required"}})
        if method == "session/new":
            session.update(id=uuid.uuid4().hex, cwd=p["cwd"], mode="build", log=[])
        elif not os.path.exists(path_of(p["sessionId"])):
            return send({"id": rid, "error": {"code": -32002, "message": "Session not found"}})
        else:
            with open(path_of(p["sessionId"])) as f:
                session.update(json.load(f))
            if method == "session/load":
                say("(what was said before)")
        result = {"configOptions": config()}
        if method == "session/new":
            result["sessionId"] = session["id"]
    elif method == "session/set_config_option":
        session[p["configId"]] = p["value"]
        result = {"configOptions": config()}
    elif method == "session/prompt":
        return prompts.put((rid, "\n".join(b.get("text", "") for b in p["prompt"])))
    else:
        return send({"id": rid, "error": {"code": -32601, "message": "Method not found"}})
    send({"id": rid, "result": result})


if sys.argv[1:] == ["--version"]:
    print("10.11.0")
    sys.exit()
threading.Thread(target=worker, daemon=True).start()
for line in sys.stdin:
    if line.strip():
        handle(json.loads(line))
os._exit(0)
