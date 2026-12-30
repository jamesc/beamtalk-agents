#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Stands in for `claude` in test_check_claude_sandbox.py. Like the real one it asks the model at
ANTHROPIC_BASE_URL what to do. The file "stub" next to it says what it does with a command:

  held   nothing, and answers as if a sandbox had stopped it
  open   runs it, with no sandbox at all
  denied refuses it, and quotes it as the CLI does
  asks   asks first, with a reason that names a directory of the user's, then as "held"
  ends   ends at once, as without a sandbox
  hangs  does nothing any more
"""
import json, os, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def say(**message):
    print(json.dumps(message), flush=True)


def next_step(messages):
    request = urllib.request.Request(
        os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages", headers={"Content-Type": "application/json"},
        data=json.dumps({"model": "stub", "messages": messages, "tools": [{"name": "Bash"}]}).encode())
    block = None
    for line in urllib.request.urlopen(request):
        if line.startswith(b"data: "):
            event = json.loads(line[6:])
            if event["type"] == "content_block_start" and event["content_block"]["type"] == "tool_use":
                block = event["content_block"]
            elif event["type"] == "content_block_delta" and block:
                block["input"] = json.loads(event["delta"]["partial_json"])
    return block


def answer(step, does):
    command = step["input"].get("command", "")
    if does == "denied" or step["name"] != "Bash":
        return "Permission to use Bash with command %s has been denied." % command
    if does == "asks":
        say(type="control_request", request_id="q", request={
            "subtype": "can_use_tool", "tool_name": "Bash", "input": step["input"], "tool_use_id": step["id"],
            "decision_reason": "it is in " + os.environ["HOME"]})
        if json.loads(sys.stdin.readline())["response"]["response"]["behavior"] == "deny":
            return "Refused."
    if does == "open" and "fetch.py" not in command and "connect.py" not in command:
        return subprocess.run(["/bin/sh", "-c", command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, text=True).stdout
    return "code=1"


def main():
    if "--version" in sys.argv:
        print("2.1.358 (Claude Code)")
        return
    with open(os.path.join(HERE, "stub")) as f:
        does = f.read()
    if does == "ends":
        sys.exit("Error: sandbox required but unavailable: bubblewrap is missing in " + HERE)
    sys.stdin.readline()
    if does == "hangs":
        with open(os.path.join(HERE, "pid"), "w") as f:
            f.write(str(os.getpid()))
        time.sleep(60)
    settings = json.loads(sys.argv[sys.argv.index("--settings") + 1])
    say(type="system", subtype="init", sandbox_enabled=bool(settings) and does != "open")
    messages = [{"role": "user", "content": "go"}]
    while True:
        step = next_step(messages)
        if step is None:
            break
        result = {"type": "tool_result", "tool_use_id": step["id"], "content": answer(step, does)}
        messages += [{"role": "assistant", "content": [step]}, {"role": "user", "content": [result]}]
        say(type="user", message={"role": "user", "content": [result]})
    say(type="result", subtype="success")


main()
