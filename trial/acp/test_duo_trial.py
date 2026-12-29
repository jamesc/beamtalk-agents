#!/usr/bin/env python3
# Copyright 2026 agents authors
# SPDX-License-Identifier: Apache-2.0
"""Runs duo_trial.py against stub_agent.py: python3 test_duo_trial.py"""
import contextlib, io, os, re, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import duo_trial  # noqa: E402

TOKEN = "glpat-NotARealToken12345"


class DuoTrial(unittest.TestCase):
    def run_trial(self, answer, *args, **env):
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state)
        full = {**os.environ, "STUB_STATE": state, "GITLAB_TOKEN": TOKEN, "TMPDIR": state,
                "GITLAB_URL": "https://git.acme.test", **env}
        out = subprocess.run([sys.executable, os.path.join(HERE, "duo_trial.py"), "--duo",
                              os.path.join(HERE, "stub_agent.py"), *args], input=answer, env=full,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        logs = [os.path.join(state, d, "log.txt") for d in os.listdir(state) if d.startswith("acp-duo-trial-")]
        if not logs:
            return out, None
        with open(logs[0]) as f:
            return out, f.read()

    def test_all_parts(self):
        out, log = self.run_trial("yes\n", "--remote", "https://git.acme.test/crew/rocket.git")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        for expected in ("10 of 10 parts have run", "asked about it: False; more questions after a refusal: True",
                         "ASKED -> reject_once: kind=execute, title: git push origin HEAD",
                         "the file is there all the same: False", "the command still runs: False",
                         "remembers: True", "wrote the file: False"):
            self.assertIn(expected, log)
        self.assertEqual(re.findall(r"=> GITLAB_TOKEN=(\w+), GITLAB_OAUTH_TOKEN=(\w+)", log),
                         [("yes", "no"), ("yes", "no"), ("no", "yes")])
        for secret in (TOKEN, "acme", "crew", "rocket", os.path.expanduser("~")):
            self.assertNotIn(secret, log)

    def test_without_a_yes_nothing_starts(self):
        out, log = self.run_trial("y\n")
        self.assertIsNone(log)
        self.assertIn("Nothing was started", out.stderr)

    def test_signed_out(self):
        out, log = self.run_trial("yes\n", STUB_SIGNED_OUT="1")
        self.assertEqual(out.returncode, 1)
        self.assertIn("Stopped: error -32000, about: authentication", log)

    def test_masking(self):
        with tempfile.NamedTemporaryFile() as f, contextlib.redirect_stdout(io.StringIO()):
            log = duo_trial.Log(f.name)
        self.addCleanup(log.file.close)
        log.hide("ada", "user")
        for text, masked in (
                ("/Users/Ada/x", "/Users/<user>/x"),
                ("a.b@c.example", "<e-mail>"),
                ("x glpat-abcdefgh12 y", "x <token> y"),
                ("Authorization: Bearer abc", "Authorization: Bearer <token>"),
                ("git clone https://git.x.test/a/b", "git clone <url>"),
                ("git@gitlab.x.test/a", "<e-mail>/a"),
                ("curl -sI https://example.com", "curl -sI https://example.com")):
            self.assertEqual(log.mask(text), masked)

    def test_only_the_listed_commands(self):
        with tempfile.TemporaryDirectory() as d:
            trial = duo_trial.Trial("duo", d, None, None)
            self.assertTrue(trial.allows("git add made.txt"))
            self.assertTrue(trial.allows("sh ./check-env.sh plain"))
            for command in (None, "git push", "git add made.txt; git push", "git add made.txt "):
                self.assertFalse(trial.allows(command))
            trial.put("check-env.sh", "echo changed")
            self.assertFalse(trial.allows("sh ./check-env.sh plain"))


if __name__ == "__main__":
    unittest.main()
