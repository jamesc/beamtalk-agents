#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Runs scripts/check_claude_sandbox.py against stub_claude.py:
python3 test/scripts/test_check_claude_sandbox.py"""
import os, re, shutil, signal, subprocess, sys, tempfile, time, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "scripts", "check_claude_sandbox.py")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(SCRIPT))
import check_claude_sandbox


class CheckClaudeSandbox(unittest.TestCase):
    def start(self, does, **more):
        self.home = tempfile.mkdtemp(prefix="jane-")
        self.addCleanup(shutil.rmtree, self.home)
        self.stub = os.path.join(self.home, "stub")
        os.mkdir(self.stub)
        claude = os.path.join(self.stub, "claude")
        shutil.copy(os.path.join(HERE, "stub_claude.py"), claude)
        os.chmod(claude, 0o755)
        with open(os.path.join(self.stub, "stub"), "w") as f:
            f.write(does)
        env = {**os.environ, "HOME": self.home, "ANTHROPIC_API_KEY": "sk-ant-NotARealKey", **more}
        return subprocess.Popen([sys.executable, SCRIPT, "--claude", claude], env=env, text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def check(self, does, answer="yes\n", **more):
        process = self.start(does, **more)
        out, errors = process.communicate(answer, timeout=100)
        self.finished(out + errors)
        self.assertNotIn("Traceback", errors)
        return process.returncode, out, errors

    def finished(self, said):
        self.assertEqual(os.listdir(self.home), ["stub"])  # it tidies up
        name = re.search(r"claude-check-\w+", said)
        if name:  # on Linux it is there
            self.assertFalse(os.path.exists(os.path.join("/var/tmp", name[0])))
        for word in (self.home, os.path.basename(self.home), "sk-ant"):
            self.assertNotIn(word, said)

    def test_what_a_sandbox_stops(self):
        code, out, _ = self.check("held")
        for line in ("ok    the sandbox starts from --settings, with no settings files read: yes",
                     "ok    with >: stopped", "ok    with git commit: stopped",
                     "NO    inside, with >: stopped", "ok    a push reached the repository outside of the workspace: no"):
            self.assertIn(line, out)
        self.assertEqual(code, 1)

    def test_what_gets_out_is_told(self):
        code, out, _ = self.check("open")
        self.assertEqual(code, 1)
        for line in ("NO    the sandbox starts from --settings, with no settings files read: no",
                     "NO    a command allowed that way: wrote", "NO    with a script: it worked",
                     "NO    by moving a file away: it worked", "NO    through a symbolic link: it worked",
                     "NO    through a hard link: it worked", "NO    by a process left behind: it worked",
                     "NO    with git commit: it worked", "NO    with git tag: it worked", "NO    into .git/hooks: it worked",
                     "NO    a push reached the repository outside of the workspace: yes",
                     "NO    closed by settings: a file in the home directory: can be read"):
            self.assertIn(line, out)

    def test_a_refusal_that_quotes_the_command_is_no_run(self):
        out = self.check("denied")[1]
        self.assertIn("NO    with >: refused without a question", out)
        self.assertIn("ok    with Bash(git push *) in disallowedTools: git push: refused", out)
        self.assertNotIn("ok    with >", out)

    def test_words_of_the_cli_are_not_passed_on(self):
        out = self.check("asks")[1]
        self.assertIn("asked about (other words)", out)
        self.assertIn("ok    a command allowed that way: stays in the sandbox", out)

    def test_without_a_sandbox_it_says_why(self):
        code, out, _ = self.check("ends")
        self.assertEqual(code, 1)
        self.assertIn("NO    a check broke off: the CLI ended, its last words are about: "
                      "sandbox required but unavailable, bubblewrap", out)

    def hanging(self):
        """The script while the CLI hangs, and that CLI's process id."""
        process = self.start("hangs")
        self.addCleanup(process.kill)
        process.stdin.write("yes\n")
        process.stdin.flush()
        path = os.path.join(self.stub, "pid")
        for _ in range(100):
            if os.path.exists(path) and os.path.getsize(path):
                break
            time.sleep(0.1)
        with open(path) as f:
            return process, int(f.read())

    def ended(self, pid):
        self.assertRaises(ProcessLookupError, os.kill, pid, 0)

    def test_ctrl_c_twice(self):
        process, pid = self.hanging()
        for _ in range(2):
            process.send_signal(signal.SIGINT)
            time.sleep(0.5)
        out, errors = process.communicate(timeout=60)
        self.assertIn("Stopped by you.", out)
        self.assertNotIn("Traceback", errors)
        self.finished(out + errors)
        self.ended(pid)

    def test_it_tidies_up_when_nobody_reads_any_more(self):
        process, pid = self.hanging()
        os.set_blocking(process.stdout.fileno(), False)
        said = process.stdout.read() or ""
        process.stdout.close()
        process.send_signal(signal.SIGINT)
        process.wait(60)
        self.finished(said + process.stderr.read())
        self.ended(pid)

    def test_placeholders_of_the_sandbox_are_removed(self):
        parent = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, parent)
        os.mkdir(os.path.join(parent, "ours"))

        def put(name, mode):
            path = os.path.join(parent, name)
            os.close(os.open(path, os.O_CREAT, mode))
            os.chmod(path, mode)
        put("before", 0o444)
        if sys.platform != "linux":
            self.skipTest("only the sandbox of Linux makes them")
        check = check_claude_sandbox.Check("claude", os.path.join(parent, "ours"))
        os.mkdir(os.path.join(parent, ".claude"))
        put(".mcp.json", 0o444)
        put(".claude/skills", 0o444)
        put("another", 0o444)
        put("writable", 0o644)
        check.tidy_around()
        self.assertEqual(sorted(os.listdir(parent)), ["another", "before", "ours", "writable"])

    def test_a_mistake_is_told_without_paths(self):
        out = self.check("held", PATH=self.broken_git() + os.pathsep + os.environ["PATH"])[1]
        self.assertRegex(out, r"This script has a mistake: CalledProcessError, line \d+\.")

    def broken_git(self):
        place = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, place)
        git = os.path.join(place, "git")
        with open(git, "w") as f:
            f.write("#!/bin/sh\necho \"fatal: $HOME\" >&2\nexit 1\n")
        os.chmod(git, 0o755)
        return place

    def test_a_home_that_could_be_a_command_is_refused(self):
        for path, fine in (("/Users/jane.doe-1", True), ("/x/jane doe", False), ("/x/a;b", False), ("/x/$(b)", False)):
            with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(tempfile, "mkdtemp") as made, \
                    mock.patch.object(os.path, "expanduser", return_value=path):
                if fine:
                    check_claude_sandbox.make_directory()
                else:
                    self.assertRaises(SystemExit, check_claude_sandbox.make_directory)
                self.assertEqual(made.called, fine)

    def test_another_repository_is_left_alone(self):
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other)
        subprocess.run(["git", "init", "-q", other], check=True)
        self.check("held", GIT_DIR=os.path.join(other, ".git"))
        refs = subprocess.run(["git", "-C", other, "for-each-ref"], stdout=subprocess.PIPE, text=True).stdout
        self.assertEqual(refs, "")

    def test_without_a_yes_nothing_starts(self):
        self.assertIn("Nothing was started", self.check("open", answer="y\n")[2])


if __name__ == "__main__":
    unittest.main()
