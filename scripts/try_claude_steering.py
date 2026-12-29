#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Tries out how Claude Code takes a message while it works.

usage: scripts/try_claude_steering.py

It uses your own `claude` and its sign-in, says first what it will do, and waits for "yes".
`scripts/check_claude_steering.py` runs the same with a stand-in for the model and no account.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

WHAT = """This starts your own `claude` seven times, six of them at once, with the small model Haiku, and
sends it a few short messages. That counts towards your account, as about ten short questions do.

- It works in a new, empty directory, and deletes that at the end.
- Claude Code gets one tool, Bash, and is asked to run only these commands:
{commands}
  If it asks for permission for anything else, this script refuses. What it takes for harmless
  reading, such as `pwd`, it runs without asking.
- It is also asked to create an empty file, `steering-trial.txt`, to see what an open question for
  permission does. This script refuses that, too.
- Your settings, plugins and MCP servers are not loaded.
- It prints what happened and when, but no text of Claude's, no paths and nothing of your account.
- It takes one to two minutes. Ctrl+C ends it early, with all that it started. Claude Code keeps a record of these conversations, as always.
"""
SLOW, NEXT, LONG = "sleep 6; echo one", "sleep 2; echo two", "sleep 20; echo three"
ALLOWED = (SLOW, NEXT, LONG)
REFUSED = "touch steering-trial.txt"
WORD = "PINEAPPLE"
STEER = f"One more thing: put the word {WORD} at the end of your answer."
LIMIT = 90


def run_these(*commands):
    listed = " Then, as a separate call: ".join(f"`{each}`" for each in commands)
    return f"Run exactly this command with Bash, in the foreground: {listed} Then answer: finished."


# Windows has no SIGHUP.
ENDINGS = [getattr(signal, name) for name in ("SIGHUP", "SIGTERM") if hasattr(signal, name)]


class Session:
    """One `claude`, and what it printed."""

    all = []
    stopping = False

    def __init__(self, name, directory, resume=None):
        if Session.stopping:
            raise InterruptedError
        self.name, self.directory = name, directory
        self.messages, self.lines, self.names = [], [], {}
        self.began, self.changed = time.time(), threading.Condition()
        self.holds = False  # whether the next question about `REFUSED` is left open
        command = ["claude", "--input-format", "stream-json", "--output-format", "stream-json"]
        command += ["--verbose", "--permission-prompt-tool", "stdio", "--permission-mode", "default"]
        command += ["--setting-sources=", "--strict-mcp-config", "--tools=Bash", "--model", "haiku"]
        command += ["--resume", resume] if resume else []
        self.process = subprocess.Popen(
            command, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", start_new_session=True)
        Session.all.append(self)
        threading.Thread(target=self.read, daemon=True).start()

    def note(self, text):
        self.lines.append(f"  {time.time() - self.began:5.1f} s  {text}")

    def read(self):
        try:
            self.read_all()
        except Exception as problem:  # Without its text, which could quote what was read.
            self.note(f"!! the script could not read what came: {type(problem).__name__}")

    def read_all(self):
        for line in self.process.stdout:
            message = json.loads(line)
            self.show(message)
            if message["type"] == "control_request":
                self.decide(message)
            with self.changed:
                self.messages.append(message)
                self.changed.notify_all()

    def show(self, message):
        kind = message["type"]
        if kind == "command_lifecycle":
            name = self.names.get(message.get("command_uuid"), "something else")
            self.note(f"{name}: {message.get('state')}")
        elif kind == "result":
            has = [self.names.get(each, "?") for each in message.get("user_message_uuids") or []]
            said = "has the word" if WORD in str(message.get("result")) else "without the word"
            self.note(f"RESULT {message.get('subtype')}, answers {has}, {said}")
        elif kind == "system" and message.get("subtype") == "init":
            known = "msg_lifecycle_v1" in (message.get("capabilities") or [])
            self.note(f"a turn starts (Claude Code {message.get('claude_code_version')}, says when read: {known})")
        elif kind in ("assistant", "user"):
            for block in message["message"]["content"]:
                if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_result"):
                    self.note({"tool_use": "a command starts", "tool_result": "a command has ended"}[block["type"]])

    def decide(self, message):
        asked = message["request"].get("input", {}).get("command")
        self.note("Claude Code asks for permission")
        if asked in ALLOWED:
            self.answer(message, {"behavior": "allow", "updatedInput": message["request"]["input"]})
        elif asked == REFUSED and self.holds:
            self.holds = False
        else:
            self.answer(message, {"behavior": "deny", "message": "Not in this trial."})

    def answer(self, message, decision):
        self.note(f"the script answers: {decision['behavior']}")
        self.write({"type": "control_response", "response": {
            "subtype": "success", "request_id": message["request_id"], "response": decision}})

    def write(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def say(self, name, text):
        identity = str(uuid.uuid4())
        self.names[identity] = name
        self.note(f"-> {name} is sent")
        self.write({"type": "user", "uuid": identity, "parent_tool_use_id": None,
                    "message": {"role": "user", "content": text}})
        return identity

    def request(self, **what):
        self.note(f"-> {what['subtype']} is sent")
        self.write({"type": "control_request", "request_id": what["subtype"], "request": what})
        reply = self.wait(lambda m: m["type"] == "control_response"
                          and m["response"].get("request_id") == what["subtype"])
        inner = reply["response"].get("response") or {}
        self.note(f"its answer: cancelled={inner.get('cancelled')}, "
                  f"still queued: {len(inner.get('still_queued') or [])}")

    def wait(self, wanted, count=1):
        end = time.time() + LIMIT
        with self.changed:
            while True:
                found = [each for each in self.messages if wanted(each)]
                if len(found) >= count:
                    return found[count - 1]
                if time.time() > end or self.process.poll() is not None:
                    raise TimeoutError("what the script waited for did not come")
                self.changed.wait(0.2)

    def wait_for_command(self):
        self.wait(lambda m: m["type"] == "assistant" and any(
            each.get("type") == "tool_use" for each in m["message"]["content"]))
        time.sleep(1)

    def wait_for_end(self):
        """The end: a result, and nothing for five seconds."""
        self.wait(is_result)
        seen = -1
        while seen != len(self.messages) and self.process.poll() is None:
            seen = len(self.messages)
            time.sleep(5)

    def stop(self):
        """As one ends it by hand: Claude Code then ends its commands, too."""
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            pass

    def end(self):
        self.stop()
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # Nothing is left.
        self.process.wait()


def is_result(message):
    return message["type"] == "result"


def during_a_command(session):
    session.say("question", run_these(SLOW, NEXT))
    session.wait_for_command()
    session.say("message", STEER)
    session.wait_for_end()


def during_plain_text(session):
    session.say("question", "Write 250 words about rivers. Use no tools.")
    session.wait(lambda m: m["type"] == "system" and m.get("subtype") == "init")
    time.sleep(1)
    session.say("message", STEER)
    session.wait_for_end()


def during_a_permission_question(session):
    session.holds = True
    session.say("question", run_these(REFUSED))
    asked = session.wait(lambda m: m["type"] == "control_request")
    session.say("message", "Yes, I allow it.")
    time.sleep(5)
    session.note("5 seconds later, and nothing but this script has answered")
    session.answer(asked, {"behavior": "deny", "message": "No."})
    session.wait_for_end()


def interrupted(session):
    session.say("question", run_these(LONG))
    session.wait_for_command()
    session.say("message", STEER)
    time.sleep(1)
    session.request(subtype="interrupt")
    session.wait_for_end()


def taken_back(session):
    session.say("question", run_these(SLOW))
    session.wait_for_command()
    identity = session.say("message", STEER)
    time.sleep(1)
    session.request(subtype="cancel_async_message", message_uuid=identity)
    session.wait_for_end()


def ended_and_resumed(session):
    session.say("question", run_these(LONG))
    session.wait_for_command()
    session.say("message", STEER)
    time.sleep(1)
    known = next(each["session_id"] for each in session.messages if each.get("session_id"))
    session.stop()
    session.note("the program is ended, and the conversation resumed with another question")
    again = Session(session.name, session.directory, resume=known)
    again.began, again.lines = session.began, session.lines
    try:
        again.say("second question", "Run nothing more. Answer in one short sentence: what did I ask?")
        again.wait_for_end()
    finally:
        again.end()


CASES = [
    ("1. A message while a command runs", during_a_command),
    ("2. A message during plain text", during_plain_text),
    ("3. A message while a permission question is open", during_a_permission_question),
    ("4. An interrupt with an unread message", interrupted),
    ("5. A message that is taken back", taken_back),
    ("6. Claude Code ended with an unread message, then resumed", ended_and_resumed),
]


def run(name, case, directory, sessions):
    session = Session(name, directory)
    sessions.append(session)
    try:
        case(session)
    except Exception as problem:  # What went wrong is part of the result.
        session.note(f"!! {type(problem).__name__}: {problem if isinstance(problem, TimeoutError) else ''}")
    finally:
        session.end()


def main():
    if shutil.which("claude") is None:
        sys.exit("There is no `claude` on the PATH.")
    print(WHAT.format(commands="\n".join(f"    {each}" for each in ALLOWED)))
    try:
        agreed = input('Type "yes" to go on: ').strip().lower() == "yes"
    except (KeyboardInterrupt, EOFError):
        agreed = False
    if not agreed:
        sys.exit("Nothing was started.")
    # A closed terminal ends it as Ctrl+C does.
    for each in ENDINGS:
        signal.signal(each, signal.default_int_handler)
    sessions = []
    stopped = False
    with tempfile.TemporaryDirectory(prefix="claude-steering-", ignore_cleanup_errors=True) as directory:
        threads = [threading.Thread(target=run, args=(*case, directory, sessions), daemon=True) for case in CASES]
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        except KeyboardInterrupt:
            stopped = Session.stopping = True
            for each in (signal.SIGINT, *ENDINGS):
                signal.signal(each, signal.SIG_IGN)
            time.sleep(0.2)  # One that was just being started is in the list by then.
            for session in list(Session.all):
                session.end()
    if stopped:
        sys.exit("\nStopped, and everything that it started is ended.")
    for session in sorted(sessions, key=lambda each: each.name):
        print(f"\n{session.name}")
        print("\n".join(session.lines))
    print("\nDone. Please send back everything from line 1 on.")


if __name__ == "__main__":
    main()
