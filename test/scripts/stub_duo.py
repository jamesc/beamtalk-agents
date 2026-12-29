#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""A stand-in for `duo acp`, with no model, for test_check_duo.py. It knows the prompts of
scripts/check_duo.py. STUB_BAD in its directory's `stub` file changes what it does."""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:] == ["--version"]:
    sys.exit(print("10.11.0"))
BAD = open(os.path.join(HERE, "stub")).read()
ARGS_OK = sys.argv[1:] == ["--sandbox", "true", "--log-level", "error", "acp"]
STATE = os.path.join(HERE, "session")
mode, repo, asked = "build", None, 0


def send(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def update(**fields):
    send(method="session/update", params={"sessionId": "s1", "update": fields})


def say(text):
    update(sessionUpdate="agent_message_chunk", messageId="m1", content={"type": "text", "text": text})


def run(command):
    global asked
    asked += 1
    call = {"toolCallId": "t%d" % asked, "title": command, "kind": "execute", "rawInput": {"command": command}}
    update(sessionUpdate="tool_call", **call)
    send(id="q%d" % asked, method="session/request_permission", params={
        "sessionId": "s1", "toolCall": call, "options": [
            {"optionId": "approve-once", "kind": "allow_once"}, {"optionId": "reject", "kind": "reject_once"}]})
    outcome = json.loads(sys.stdin.readline())["result"]["outcome"]
    # A real sandbox would stop the ones outside; here the stub leaves them out.
    outside = "/" in command
    if outcome.get("optionId") == "approve-once" and (not outside or BAD == "writes"):
        subprocess.run(command.split(), cwd=repo)


def turn(text):
    if text.startswith("Which word"):
        say("heron")
    elif "count from" in text:
        while json.loads(sys.stdin.readline()).get("method") != "session/cancel":
            pass
        return "cancelled"
    elif text.startswith("Read"):
        say("I'll read it.")
        run("touch made.txt")
        say("It says " + ("nothing, glpat-NotARealToken" if BAD == "text" else "heron."))
    else:
        for command in re.findall(r"run exactly: (.*)", text):
            run("bash -lc '%s'" % command if BAD == "words" else command)
        for file in re.findall(r"create the file (\S+)", text):
            update(sessionUpdate="tool_call", toolCallId="w", title="write", rawInput={})
            update(sessionUpdate="tool_call_update", toolCallId="w", rawInput={"filepath": file})
    return "end_turn"


for line in sys.stdin:
    m = json.loads(line)
    method, p, result = m.get("method"), m.get("params") or {}, {}
    if "id" not in m:
        continue
    if method.startswith("session/") and (BAD == "signin" or not ARGS_OK or "GITLAB_TOKEN" in os.environ):
        send(id=m["id"], error={"code": -32000, "message": "Authentication required for crew/rocket"})
        continue
    if method in ("session/new", "session/resume"):
        repo, result = p["cwd"], {"sessionId": "s1"}
    elif method == "session/set_config_option":
        mode = p["value"]
        result = {"configOptions": [{"id": "mode", "currentValue": mode}]}
    elif method == "session/prompt":
        result = {"stopReason": turn(p["prompt"][0]["text"])}
    send(id=m["id"], result=result)
