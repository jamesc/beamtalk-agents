#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Checks how the real `claude` takes a message while it works, without an account.

usage: scripts/check_claude_steering.py

It runs `try_claude_steering.py` with a home of its own, a key that is none, and a stand-in for
the model on 127.0.0.1, and compares what came with what `ClaudeBackend steer:` relies on. Run it
again after an update of the CLI. It takes about half a minute.
"""

import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid

TRIAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "try_claude_steering.py")

# In each case, in this order. "message" is the one sent while the agent works.
EXPECTED = {
    1: ["-> message is sent", "message: queued", "a command has ended", "message: started", "a command starts",
        "RESULT success, answers ['question', 'message'], has the word"],
    2: ["-> message is sent", "message: queued", "RESULT success, answers ['question'], without the word",
        "message: started", "RESULT success, answers ['message'], has the word"],
    3: ["-> message is sent", "message: queued", "5 seconds later", "the script answers: deny", "message: started"],
    4: ["message: queued", "still queued: 1", "RESULT error_during_execution", "message: started",
        "RESULT success, answers ['message'], has the word"],
    5: ["message: queued", "message: cancelled", "its answer: cancelled=True",
        "RESULT success, answers ['question'], without the word"],
    6: ["message: queued", "the program is ended", "second question: started",
        "RESULT success, answers ['second question'], without the word"],
}
# How often a turn ends, and what must not happen.
RESULTS = {1: 1, 2: 2, 3: 1, 4: 2, 5: 1, 6: 1}
NEVER = {3: "the script answers: allow", 5: "message: started", 6: "message: started"}


def texts_of(message):
    content = message["content"]
    if isinstance(content, str):
        return [content]
    return [each["text"] for each in content if each["type"] == "text"]


def reply_to(messages):
    """The next command of the question, else a text, with the word if anybody asked for it."""
    asked = [text for each in messages if each["role"] == "user" for text in texts_of(each)]
    commands = [each for text in asked if "Run exactly" in text for each in re.findall(r"`([^`]+)`", text)]
    used = sum(block["type"] == "tool_use" for each in messages if isinstance(each["content"], list)
               for block in each["content"])
    if used < len(commands) and not any("Run nothing more" in text for text in asked):
        return "command", commands[used]
    return "text", "finished" + (" PINEAPPLE" if any("PINEAPPLE" in text for text in asked) else "")


class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if "messages" not in body or "count_tokens" in self.path:
            self.send_error(404)
            return
        kind, value = reply_to(body["messages"])
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            self.stream(body["model"], kind, value)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def event(self, kind, **data):
        self.wfile.write(f"event: {kind}\ndata: {json.dumps(dict(type=kind, **data))}\n\n".encode())
        self.wfile.flush()

    def stream(self, model, kind, value):
        self.event("message_start", message={
            "id": "msg_" + uuid.uuid4().hex, "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
        if kind == "text":
            block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": value}
            time.sleep(3)
        else:
            block = {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex, "name": "Bash", "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps({"command": value})}
        self.event("content_block_start", index=0, content_block=block)
        self.event("content_block_delta", index=0, delta=delta)
        self.event("content_block_stop", index=0)
        stop = "end_turn" if kind == "text" else "tool_use"
        self.event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 1})
        self.event("message_stop")


def problems_in(number, lines):
    rest = iter(lines)
    missing = [each for each in EXPECTED[number] if not any(each in line for line in rest)]
    found = [f"not seen, or not in this order: {missing[0]}"] if missing else []
    ends = sum("RESULT" in line for line in lines)
    if ends != RESULTS[number]:
        found.append(f"{ends} results instead of {RESULTS[number]}")
    if number in NEVER and any(NEVER[number] in line for line in lines):
        found.append(f"seen, but must not be: {NEVER[number]}")
    return found


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix="claude-steering-home-", ignore_cleanup_errors=True) as home:
        environment = {
            "PATH": os.environ["PATH"], "HOME": home, "ANTHROPIC_API_KEY": "no-key",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_AUTOUPDATER": "1"}
        out = subprocess.run([sys.executable, TRIAL], input="yes\n", env=environment, text=True,
                             stdout=subprocess.PIPE, check=True).stdout
    print(out)
    cases = {int(each[0]): each.splitlines() for each in re.split(r"\n(?=\d\. )", out)[1:]}
    failed = False
    for number in EXPECTED:
        for problem in problems_in(number, cases.get(number, [])):
            failed = True
            print(f"case {number}: {problem}")
    sys.exit("Not as `ClaudeBackend steer:` needs it." if failed else print("All as expected."))


if __name__ == "__main__":
    main()
