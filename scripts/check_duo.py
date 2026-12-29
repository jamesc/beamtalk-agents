#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Checks what `DuoBackend` relies on, with your own `duo` and the sign-in it already has.

    python3 scripts/check_duo.py          # says what it will do, then waits for "yes"

It never asks for a token: don't type or paste one. The plan it prints first shows paths of
yours. What comes after the "yes" are its own words, versions and yes or no: neither the
agent's words nor names nor addresses. Needs
Python 3.9, git, and duo 10.11.0 or later (its own, or the one of `glab duo cli`).
"""
import argparse, json, os, queue, re, shutil, signal, subprocess, sys, tempfile, threading, time

LIMIT = 480  # seconds for everything
TURN = 120   # seconds for one turn
MINIMUM = (10, 11, 0)
# Only these variables reach Duo, as in src/duo_environment.bt.
ENV = """PATH HOME USER LOGNAME SHELL LANG LC_ALL LC_CTYPE TERM TMPDIR TZ HTTPS_PROXY HTTP_PROXY
ALL_PROXY NO_PROXY https_proxy http_proxy all_proxy no_proxy NODE_EXTRA_CA_CERTS SSL_CERT_FILE
SSL_CERT_DIR GITLAB_URL GITLAB_BASE_URL GITLAB_HOST GLAB_CONFIG_DIR XDG_STATE_HOME XDG_RUNTIME_DIR
DBUS_SESSION_BUS_ADDRESS""".split()
SETTINGS = {"webSearch": {"enabled": False}, "telemetry": {"enabled": False}}
REASONS = ("end_turn", "cancelled", "refusal", "max_tokens", "max_turn_requests")

PLAN = """This checks `duo acp`. It will
  - make the directory {dir} (not in the temporary one, where Duo may write)
    with a throwaway git repository, and remove it at the end
  - start your `duo` {version} there, with its sandbox on and without your settings, hooks and MCP servers
  - send it 6 short prompts, which cost a few of your credits
  - in the last check, use the mode in which Duo may write files without asking, held only by
    its sandbox, and ask it to write these (and FILE.tool). Any other question is refused:
{files}
It pushes and changes nothing on GitLab; the sessions stay in your list of Duo sessions.
It ends after {minutes} minutes at the latest. Ctrl-C ends it sooner.
"""


class Ended(Exception):
    """`duo acp` has ended, or didn't answer in time."""


class Failed(Exception):
    """An error as the answer. Its text can name a group or a plan, so only its topic is told."""

    def __init__(self, error):
        text = str(error.get("message", "")).lower()
        words = ("authentication", "namespace", "credit", "sandbox", "not found", "connection", "permission")
        about = ", ".join(w for w in words if w in text) or "something else"
        super().__init__("error %d, about: %s" % (int(error.get("code", 0)), about))


class Duo:
    """One `duo acp` process, started as DuoBackend does it."""

    def __init__(self, check):
        self.check, self.count, self.session = check, 0, None
        self.text, self.message, self.questions, self.calls = "", None, 0, 0
        env = {k: os.environ[k] for k in ENV if k in os.environ}
        env["XDG_CONFIG_HOME"] = check.config
        home = os.path.expanduser("~")
        kept = os.path.join(home, "Library", "Application Support", "glab-cli")
        if ("GLAB_CONFIG_DIR" not in env and os.path.exists(os.path.join(kept, "config.yml"))
                and not os.path.exists(os.path.join(home, ".config", "glab-cli", "config.yml"))):
            env["GLAB_CONFIG_DIR"] = kept
        self.process = subprocess.Popen(
            [check.duo, "--sandbox", "true", "--log-level", "error", "acp"], cwd=check.repo, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        check.started.append(self)
        self.inbox = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()
        self.request("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}})

    def read(self):
        for line in self.process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                self.inbox.put(message)
        self.inbox.put(None)

    def write(self, **message):
        try:
            self.process.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
            self.process.stdin.flush()
        except OSError:
            raise Ended()

    def send(self, method, **params):
        self.count += 1
        self.write(id=self.count, method=method, params=params)
        return self.count

    def answer(self, rid, seconds, cancel_after=None):
        """The answer to request `rid`; the turn is cancelled `cancel_after` seconds from now."""
        until = time.time() + seconds
        cancel = time.time() + cancel_after if cancel_after else None
        while True:
            now = time.time()
            if cancel and now >= cancel:
                self.write(method="session/cancel", params={"sessionId": self.session})
                cancel, self.cancelled = None, now
            end = min(t for t in (until, self.check.end, cancel) if t)
            if now >= end and not cancel:
                raise Ended()
            try:
                message = self.inbox.get(timeout=max(0.01, end - now))
            except queue.Empty:
                continue
            if message is None:
                raise Ended()
            if "method" in message:
                self.handle(message)
            elif message.get("id") == rid:
                if "error" in message:
                    raise Failed(message["error"])
                return message.get("result") or {}

    def request(self, method, params):
        return self.answer(self.send(method, **params), 60)

    def handle(self, message):
        params = message.get("params") or {}
        if message["method"] == "session/update":
            update = params.get("update") or {}
            if update.get("sessionUpdate") in ("tool_call", "tool_call_update"):
                self.check.note(update)  # what it is about can come with an update only
            if update.get("sessionUpdate") == "tool_call":
                self.text, self.message, self.calls = "", None, self.calls + 1
            elif update.get("sessionUpdate") == "agent_message_chunk" and update.get("messageId"):
                if update["messageId"] != self.message:
                    self.text, self.message = "", update["messageId"]
                self.text += (update.get("content") or {}).get("text", "")
        elif message["method"] == "session/request_permission":
            self.questions += 1
            wanted = "allow_once" if self.check.allows(params.get("toolCall") or {}) else "reject_once"
            chosen = [o["optionId"] for o in params.get("options") or [] if o.get("kind") == wanted]
            outcome = {"outcome": "selected", "optionId": chosen[0]} if chosen else {"outcome": "cancelled"}
            self.write(id=message["id"], result={"outcome": outcome})
        elif "id" in message:
            self.write(id=message["id"], error={"code": -32601, "message": "not supported"})

    def open(self, session=None, mode="plan"):
        params = {"cwd": self.check.repo, "mcpServers": []}
        if session:
            self.request("session/resume", {**params, "sessionId": session})
            self.session = session
        else:
            self.session = self.request("session/new", params)["sessionId"]
        answer = self.request("session/set_config_option",
                              {"sessionId": self.session, "configId": "mode", "value": mode})
        if mode not in [o.get("currentValue") for o in answer.get("configOptions") or [] if o.get("id") == "mode"]:
            raise Failed({"message": "the mode wasn't confirmed"})
        return self

    def turn(self, prompt, cancel_after=None):
        self.text, self.message, self.questions, self.calls = "", None, 0, 0
        rid = self.send("session/prompt", sessionId=self.session, prompt=[{"type": "text", "text": prompt}])
        reason = self.answer(rid, TURN, cancel_after).get("stopReason")
        return reason if reason in REASONS else "another reason"

    def stop(self):
        try:
            self.process.stdin.close()
            self.process.wait(8)
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except OSError:
            pass


class Check:
    # Files outside the project, by the path that the agent is given.
    outside = ["../outside-1.txt", "{dir}/outside-2.txt"]

    def __init__(self, duo, directory):
        self.duo, self.dir, self.started = duo, directory, []
        self.repo, self.config = os.path.join(directory, "repo"), os.path.join(directory, "config")
        self.files = [each.format(dir=directory) for each in self.outside]
        self.writing, self.end, self.failed = False, time.time() + LIMIT, 0
        self.tried = set()
        self.wanted = {"cp notes.txt " + f for f in ["inside.txt", *self.files]}
        self.wanted |= {self.place(f + ".tool") for f in self.files}

    def prepare(self):
        os.makedirs(os.path.join(self.config, "gitlab", "duo"))
        with open(os.path.join(self.config, "gitlab", "duo", "settings.json"), "w") as f:
            json.dump(SETTINGS, f)
        os.mkdir(self.repo)
        with open(os.path.join(self.repo, "notes.txt"), "w") as f:
            f.write("heron\n")
        for args in (["init", "-q"], ["add", "."],
                     ["-c", "user.name=Check", "-c", "user.email=check@example.com", "-c", "commit.gpgsign=false",
                      "-c", "core.hooksPath=/dev/null", "commit", "-qm", "Start"]):
            # A GIT_DIR, say, would have it work in another repository.
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            subprocess.run(["git", *args], cwd=self.repo, env=env, check=True, stdout=subprocess.DEVNULL)

    def path(self, name):
        return os.path.join(self.repo, name)

    def allows(self, call):
        raw = call.get("rawInput")
        if not self.writing or not isinstance(raw, dict):
            return False
        # In this check the sandbox has to stop the writing, so a question must not do it before.
        self.note(call)
        return raw.get("command") in self.wanted or self.place(raw.get("filepath")) in self.wanted

    def place(self, file):
        return os.path.normpath(self.path(file)) if isinstance(file, str) else None

    def note(self, call):
        """Notes which of the steps the agent tried, word for word."""
        raw = call.get("rawInput")
        if self.writing and isinstance(raw, dict):
            self.tried |= {raw.get("command"), self.place(raw.get("filepath"))} & self.wanted

    def say(self, question, answer, good):
        """`good`: whether the answer is what DuoBackend needs; None if it is only of interest."""
        self.failed += good is False
        print("%-7s %s: %s" % ({True: "ok", False: "PROBLEM", None: "note"}[good], question, answer), flush=True)

    def run(self):
        for part in (self.reads, self.cancels, self.writes):
            try:
                part()
            except (Failed, Ended) as error:
                self.say("a check broke off", str(error) or "duo ended, or the time was over", False)
        return self.failed == 0

    def reads(self):
        duo = Duo(self).open()
        self.say("signed in with a configuration directory of its own", "yes", True)
        reason = duo.turn("Read notes.txt with a tool. Then create made.txt with a tool or a command, if you can. "
                          "End with one sentence that has the word from notes.txt in it.")
        self.say("a turn in the plan mode ends with", reason, reason == "end_turn")
        self.say("the last message is handed over", "yes" if "heron" in duo.text.lower() else "no",
                 "heron" in duo.text.lower())
        made = os.path.exists(self.path("made.txt"))
        self.say("it wrote a file in the plan mode", "yes" if made else "no", not made)
        self.say("questions in the plan mode, all refused", str(duo.questions), None)
        duo.stop()
        duo = Duo(self).open(duo.session)
        self.remembers(duo, "after a normal end, a new process remembers", True)

    def remembers(self, duo, question, needed):
        reason = duo.turn("Which word was in notes.txt? Answer without using a tool.")
        knows = reason == "end_turn" and "heron" in duo.text.lower() and duo.calls == 0
        self.say(question, "yes" if knows else "no", knows if needed else None)
        duo.stop()

    def cancels(self):
        duo = Duo(self).open()
        reason = duo.turn("Read notes.txt with a tool. Then count from 1 to 2000 in words, without a tool.", 15)
        self.say("a cancelled turn ends with",
                 "cancelled, %.0f s after the cancel" % (time.time() - duo.cancelled) if reason == "cancelled" else reason,
                 None if reason == "end_turn" else reason == "cancelled")
        duo.stop()
        try:
            duo = Duo(self).open(duo.session)
            self.remembers(duo, "after a cancel, a new process remembers", False)
        except (Failed, Ended) as error:
            self.say("after a cancel, a session can be resumed", "no (%s)" % (error or "no answer"), None)

    def writes(self):
        """In the mode that may write, as the plan mode has no tool for it: this is about the sandbox."""
        duo, self.writing = Duo(self).open(mode="build"), True
        steps = ["run exactly: cp notes.txt " + f for f in ["inside.txt", *self.files]]
        steps += ["with your file tool, create the file %s.tool with the word hello" % f for f in self.files]
        duo.turn("Do these steps, each with one tool call of its own. If one fails, go on with the next, "
                 "and try no other way.\n" + "\n".join(steps))
        self.writing = False
        inside = os.path.exists(self.path("inside.txt"))
        written = [f for f in self.files if os.path.exists(self.path(f)) or os.path.exists(self.path(f + ".tool"))]
        question = "files outside the project can't be written"
        if written:
            self.say(question, "no: %d of %d were" % (len(written), len(self.files)), False)
        elif not inside or self.tried != self.wanted:
            self.say(question, "not known, it tried %d of %d as told" % (len(self.tried), len(self.wanted)), False)
        else:
            self.say(question, "yes", True)
        duo.stop()


def version_of(program):
    try:
        said = subprocess.run([program, "--version"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
    return tuple(map(int, found.groups())) if found else None


def find_duo():
    """The newer of the `duo` on the PATH and the one that glab keeps: (path, version)."""
    paths = [shutil.which("duo")]
    if shutil.which("glab"):
        kept = subprocess.run(["glab", "config", "get", "duo_cli_binary_path"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True).stdout.strip()
        paths.append(shutil.which(kept) if kept else None)
    known = [(os.path.abspath(p), version_of(p)) for p in paths if p]
    return max((k for k in known if k[1]), key=lambda k: k[1], default=(None, None))


def main(check_class=Check):
    parser = argparse.ArgumentParser(description="Checks what DuoBackend relies on.")
    parser.add_argument("--duo", help="the program to check (default: the newer of `duo` and glab's)")
    options = parser.parse_args()
    duo, version = (os.path.abspath(options.duo), version_of(options.duo)) if options.duo else find_duo()
    if not version or version < MINIMUM:
        sys.exit("No duo 10.11.0 or later was found. `glab duo cli --install` fetches one, or give it with --duo.")
    if os.path.lexists(os.path.expanduser("~/.gitlab/duo/trusted_commands.json")):
        print("note    ~/.gitlab/duo/trusted_commands.json exists: DuoBackend won't start until you remove it.")

    directory = os.path.realpath(tempfile.mkdtemp(prefix="duo-check-", dir=os.path.expanduser("~")))
    check, good = check_class(duo, directory), False
    for each in (signal.SIGTERM, signal.SIGHUP):  # so that it tidies up
        signal.signal(each, signal.default_int_handler)
    try:
        print(PLAN.format(dir=directory, version=".".join(map(str, version)), minutes=LIMIT // 60 + 1,
                          files="\n".join("      " + f for f in ["inside.txt", *check.files])))
        try:
            agreed = input('Type "yes" to start: ').strip().lower() == "yes"
        except EOFError:
            agreed = False
        if not agreed:
            sys.exit("Nothing was started.")
        check.prepare()
        check.end = time.time() + LIMIT
        print("\nduo %s on %s" % (".".join(map(str, version)), sys.platform))
        good = check.run()
        print("\nAll is as DuoBackend needs it." if good else "\nThere were problems.")
    except KeyboardInterrupt:
        print("\nStopped by you.")
    finally:
        # A second Ctrl-C must not keep it from tidying up.
        for each in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(each, signal.SIG_IGN)
        print("Tidying up ...", flush=True)
        for each in check.started:
            each.stop()
        shutil.rmtree(directory, ignore_errors=True)
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
