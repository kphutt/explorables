"""Tests for scripts/local_verify.py: the order of the gate, its failure path and its arguments."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import local_verify  # noqa: E402


def main_with(argv):
    """Run main() with run() recorded. Returns (result, commands, stdout)."""
    ran = []

    def fake_run(cmd, label):
        ran.append((cmd, label))

    out = io.StringIO()
    with mock.patch.object(local_verify, "run", fake_run), \
            mock.patch.object(sys, "argv", ["local_verify.py", *argv]), \
            contextlib.redirect_stdout(out):
        result = local_verify.main()
    return result, ran, out.getvalue()


class Run(unittest.TestCase):
    def call(self, code):
        err, out = io.StringIO(), io.StringIO()
        proc = mock.Mock(returncode=code)
        with mock.patch.object(local_verify.subprocess, "run", return_value=proc) as run, \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            try:
                local_verify.run(["python", "x.py", "arg"], "x failed")
                exit_code = None
            except SystemExit as e:
                exit_code = e.code
        return exit_code, run, err.getvalue(), out.getvalue()

    def test_a_passing_command_returns_quietly_and_runs_in_the_repo_root(self):
        code, run, err, out = self.call(0)
        self.assertIsNone(code)
        self.assertEqual(err, "")
        self.assertIn("$ python x.py arg", out)
        run.assert_called_once_with(["python", "x.py", "arg"], cwd=local_verify.REPO)

    def test_a_failing_command_exits_one_and_names_the_step(self):
        code, _, err, _ = self.call(3)
        self.assertEqual(code, 1)
        self.assertEqual(err, "\nlocal gate FAILED: x failed\n")

    def test_the_repo_root_is_the_parent_of_scripts(self):
        self.assertTrue((local_verify.REPO / "scripts" / "local_verify.py").is_file())


class Main(unittest.TestCase):
    def test_it_runs_the_ci_commands_in_order(self):
        result, ran, out = main_with([])
        self.assertEqual(result, 0)
        tails = [cmd[1:] for cmd, _ in ran]
        self.assertEqual(tails, [
            ["scripts/build.py"],
            ["scripts/check.py", "public"],
            ["scripts/check_workflows.py"],
            ["scripts/check_backlog.py", "explorables", "EX"],
            ["-m", "unittest", "discover", "-s", "scripts", "-p", "test_*.py"],
        ])
        self.assertTrue(all(cmd[0] == sys.executable for cmd, _ in ran))
        self.assertEqual([label for _, label in ran],
                         ["build failed", "build check failed", "workflow check failed", "backlog check failed", "unit tests failed"])
        self.assertIn("(no smoke test: pass --smoke URL)", out)

    def test_smoke_adds_the_local_smoke_test_last(self):
        result, ran, out = main_with(["--smoke", "http://127.0.0.1:8080"])
        self.assertEqual(result, 0)
        self.assertEqual(len(ran), 6)
        self.assertEqual(ran[-1][0][1:], ["scripts/smoke.py", "http://127.0.0.1:8080", "--local"])
        self.assertEqual(ran[-1][1], "smoke test failed")
        self.assertIn("and its smoke test", out)
        self.assertNotIn("no smoke test", out)

    def test_a_failed_step_stops_the_ones_after_it(self):
        ran = []

        def fake_run(cmd, label):
            ran.append(label)
            if len(ran) == 2:
                raise SystemExit(1)

        with mock.patch.object(local_verify, "run", fake_run), \
                mock.patch.object(sys, "argv", ["local_verify.py"]), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                local_verify.main()
        self.assertEqual(ran, ["build failed", "build check failed"])

    def test_other_arguments_exit_with_the_usage(self):
        for argv in (["--smoke"], ["--smoke", "a", "b"], ["--other"], ["url"], ["url", "--smoke"]):
            with self.assertRaises(SystemExit) as cm:
                main_with(argv)
            self.assertEqual(cm.exception.code, local_verify.__doc__, argv)


if __name__ == "__main__":
    unittest.main()
