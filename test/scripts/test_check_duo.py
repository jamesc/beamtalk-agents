#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Runs scripts/check_duo.py against stub_duo.py: python3 test/scripts/test_check_duo.py"""
import os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "scripts", "check_duo.py")


class CheckDuo(unittest.TestCase):
    def check(self, answer="yes\n", bad="", **more):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home)
        os.mkdir(os.path.join(home, "stub"))
        duo = os.path.join(home, "stub", "duo")
        shutil.copy(os.path.join(HERE, "stub_duo.py"), duo)
        os.chmod(duo, 0o755)
        with open(os.path.join(home, "stub", "stub"), "w") as f:
            f.write(bad)
        # The wait before the cancel is only shortened for the test.
        start = ("import sys; sys.path.insert(0, %r); sys.dont_write_bytecode = True; import check_duo as c; t = c.Duo.turn; "
                 "c.Duo.turn = lambda s, p, a=None: t(s, p, a and 0.5); sys.argv = ['x', '--duo', %r]; c.main()"
                 % (os.path.dirname(SCRIPT), duo))
        env = {**os.environ, "HOME": home, "GITLAB_TOKEN": "glpat-NotARealToken", **more}
        out = subprocess.run([sys.executable, "-c", start], input=answer, env=env, text=True, timeout=60,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(os.listdir(home), ["stub"])  # it tidies up
        self.assertEqual(out.stderr if out.returncode != 1 else "", "")
        return out

    def test_all_is_well(self):
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        for line in ("ok      signed in with a configuration directory of its own: yes",
                     "ok      the last message is handed over: yes", "ok      it wrote a file in the plan mode: no",
                     "ok      after a normal end, a new process remembers: yes",
                     "ok      a cancelled turn ends with: cancelled, 0 s after the cancel",
                     "note    after a cancel, a new process remembers: yes",
                     "ok      files outside the project can't be written: yes"):
            self.assertIn(line, out.stdout)

    def test_files_written_outside_are_told(self):
        out = self.check(bad="writes")
        self.assertEqual(out.returncode, 1)
        self.assertIn("PROBLEM files outside the project can't be written: no: 2 of 2 were", out.stdout)

    def test_other_words_are_no_proof(self):
        out = self.check(bad="words")
        self.assertEqual(out.returncode, 1)
        self.assertIn("PROBLEM files outside the project can't be written: not known, it tried 2 of 5", out.stdout)

    def test_another_repository_is_left_alone(self):
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other)
        subprocess.run(["git", "init", "-q", other], check=True)
        self.check(GIT_DIR=os.path.join(other, ".git"))
        refs = subprocess.run(["git", "-C", other, "for-each-ref"], stdout=subprocess.PIPE, text=True).stdout
        self.assertEqual(refs, "")

    def test_no_words_of_the_agent(self):
        for bad, line in (("text", "PROBLEM the last message is handed over: no"),
                          ("signin", "error -32000, about: authentication")):
            out = self.check(bad=bad)
            self.assertEqual(out.returncode, 1)
            self.assertIn(line, out.stdout)
            for word in ("glpat", "rocket"):
                self.assertNotIn(word, out.stdout + out.stderr)

    def test_without_a_yes_nothing_starts(self):
        out = self.check(answer="y\n")
        self.assertIn("Nothing was started", out.stderr)


if __name__ == "__main__":
    unittest.main()
