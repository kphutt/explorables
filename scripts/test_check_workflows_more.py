"""More tests for scripts/check_workflows.py: what it skips, what it folds, and its command line."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_workflows as cw  # noqa: E402

PIN = "actions/checkout@" + "a" * 40
CI_PIN = "\n  env:\n    GITLEAKS_VERSION: 8.30.1\n"


def hook(rev):
    return ("repos:\n  - repo: https://github.com/other/tool\n    rev: v1.0.0\n"
            "  - repo: https://github.com/gitleaks/gitleaks\n    # a comment\n"
            f"    rev: {rev}\n    hooks:\n      - id: gitleaks\n")


class Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / "scripts").mkdir()
        for name in cw.DEPLOY_FILES:
            (self.repo / name).write_text("", encoding="utf-8")
        self.write(".github/workflows/ci.yml", "")
        self.write(".pre-commit-config.yaml", hook("v8.30.1"))

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        if name == ".github/workflows/ci.yml":
            text += CI_PIN  # every ci.yml here carries the pin, so only the tests about it differ
        (self.repo / name).write_text(text, encoding="utf-8")

    def problems(self):
        return cw.problems(self.repo)


class Files(Fixture):
    def test_clean_files_have_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_a_missing_deploy_file_is_a_problem(self):
        (self.repo / "scripts" / "move_live_tag.py").unlink()
        self.assertEqual(self.problems(), ["scripts/move_live_tag.py: missing"])

    def test_a_problem_names_the_file_and_the_line(self):
        self.write(".github/workflows/ci.yml", "a\nb\n  run: gcloud run deploy svc --tag=x\n")
        found = self.problems()
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith(
            ".github/workflows/ci.yml:3: a deploy names the revision (--tag or --revision-suffix): "))
        self.assertTrue(found[0].endswith("run: gcloud run deploy svc --tag=x"))


class Revision(Fixture):
    def flagged(self, line):
        self.write(".github/workflows/ci.yml", line + "\n")
        return [f for f in self.problems() if "names the revision" in f]

    def test_each_form_of_the_command_is_caught(self):
        for line in ("gcloud run services update s --tag=x",
                     "gcloud run deploy s --revision-suffix=x",
                     "gcloud beta run deploy s --tag x",
                     "gcloud alpha run services update s --revision-suffix x"):
            self.assertEqual(len(self.flagged(line)), 1, line)

    def test_other_gcloud_commands_and_flags_are_not(self):
        for line in ("gcloud run services update-traffic s --update-tags=live=r",
                     "gcloud run deploy s --no-traffic",
                     "gcloud run deploy s --tagline",
                     "gcloud run services describe s --tag=x"):
            self.assertEqual(self.flagged(line), [], line)

    def test_a_commented_out_command_is_skipped(self):
        self.assertEqual(self.flagged("  # gcloud run deploy s --tag=x"), [])

    def test_a_shell_continuation_is_folded_into_one_line(self):
        self.write(".github/workflows/ci.yml", "gcloud run deploy s \\\n  --no-traffic \\\n  --tag=x\n")
        self.assertEqual(len(self.problems()), 1)


class Delete(Fixture):
    def flagged(self, name, line):
        self.write(name, line + "\n")
        return [f for f in self.problems() if "delete permission" in f]

    def test_each_registry_command_that_needs_delete_is_caught(self):
        for line in ("gcloud artifacts docker tags add a b",
                     "gcloud artifacts docker tags delete a",
                     "gcloud artifacts tags delete a",
                     "gcloud artifacts docker images delete a",
                     "gcloud artifacts versions delete a",
                     "gcloud artifacts packages delete a"):
            self.assertEqual(len(self.flagged(".github/workflows/rollback.yml", line)), 1, line)

    def test_creating_and_updating_tags_is_allowed(self):
        for line in ("gcloud artifacts tags create a", "gcloud artifacts tags update a",
                     "gcloud artifacts docker images list a"):
            self.assertEqual(self.flagged(".github/workflows/rollback.yml", line), [], line)

    def test_a_python_command_list_is_joined_before_it_is_read(self):
        text = '"""Docs."""\ncmd = ["gcloud", "artifacts", "docker", "tags", "add", x]\n'
        self.assertEqual(len(self.flagged("scripts/move_live_tag.py", text.rstrip("\n"))), 1)

    def test_the_python_docstring_is_not_read(self):
        text = '"""Avoids gcloud artifacts docker tags add."""\nx = 1'
        self.assertEqual(self.flagged("scripts/move_live_tag.py", text), [])


class Pins(Fixture):
    def flagged(self, uses):
        self.write(".github/workflows/other.yml", f"steps:\n  - uses: {uses}\n")
        return self.problems()

    def test_a_full_sha_is_pinned(self):
        self.assertEqual(self.flagged(PIN), [])

    def test_a_tag_a_branch_and_a_short_sha_are_not(self):
        for ref in ("actions/checkout@v4", "actions/checkout@main", "actions/checkout@" + "a" * 39,
                    "actions/checkout@" + "a" * 41, "actions/checkout@" + "A" * 40, "actions/checkout"):
            found = self.flagged(ref)
            self.assertEqual(found, [f".github/workflows/other.yml: action {ref} is not pinned to a full "
                                     "commit SHA"], ref)

    def test_a_local_action_needs_no_pin(self):
        self.assertEqual(self.flagged("./.github/actions/local"), [])

    def test_a_uses_without_the_dash_is_read_too(self):
        self.write(".github/workflows/other.yml", "    uses: actions/checkout@v4\n")
        self.assertEqual(len(self.problems()), 1)

    def test_both_workflow_extensions_are_read(self):
        self.write(".github/workflows/a.yaml", "- uses: x/y@v1\n")
        self.write(".github/workflows/b.yml", "- uses: x/z@v1\n")
        self.assertEqual(len(self.problems()), 2)


class Gitleaks(Fixture):
    def test_matching_pins_pass(self):
        self.assertEqual(self.problems(), [])

    def test_a_newer_hook_rev_fails_and_names_both_pins(self):
        self.write(".pre-commit-config.yaml", hook("v8.30.2"))
        self.assertEqual(self.problems(), ["gitleaks pins differ: .pre-commit-config.yaml has rev 8.30.2 "
                                           "but .github/workflows/ci.yml has GITLEAKS_VERSION 8.30.1"])

    def test_a_newer_ci_version_fails(self):
        (self.repo / ".github/workflows/ci.yml").write_text("GITLEAKS_VERSION: 8.31.0\n", encoding="utf-8")
        self.assertEqual(len(self.problems()), 1)
        self.assertIn("rev 8.30.1 but", self.problems()[0])

    def test_another_repository_rev_is_not_read(self):
        self.write(".pre-commit-config.yaml", hook("v8.30.1").replace("v1.0.0", "v9.9.9"))
        self.assertEqual(self.problems(), [])

    def test_a_trailing_comment_does_not_hide_the_pin(self):
        later = "  - repo: https://github.com/other/later\n    rev: v8.30.1\n"
        self.write(".pre-commit-config.yaml", hook("v8.30.2  # bumped") + later)
        self.assertEqual(len(self.problems()), 1)
        self.assertIn("rev 8.30.2 but", self.problems()[0])

    def test_a_trailing_comment_on_the_ci_pin_is_ignored(self):
        (self.repo / ".github/workflows/ci.yml").write_text("GITLEAKS_VERSION: 8.30.1  # pinned\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])

    def test_a_comment_naming_gitleaks_does_not_pick_another_entry(self):
        text = ("# the hook comes from https://github.com/gitleaks/gitleaks\n"
                "repos:\n  - repo: https://github.com/other/tool\n    rev: v8.30.1\n"
                "  - repo: https://github.com/gitleaks/gitleaks\n    rev: v8.30.2\n")
        self.write(".pre-commit-config.yaml", text)
        self.assertEqual(len(self.problems()), 1)
        self.assertIn("rev 8.30.2 but", self.problems()[0])

    def test_a_missing_hook_pin_fails(self):
        self.write(".pre-commit-config.yaml", "repos: []\n")
        self.assertEqual(self.problems(), [".pre-commit-config.yaml: no gitleaks `rev:` pin found"])

    def test_a_missing_hook_file_fails(self):
        (self.repo / ".pre-commit-config.yaml").unlink()
        self.assertEqual(self.problems(), [".pre-commit-config.yaml: no gitleaks `rev:` pin found"])

    def test_a_missing_ci_pin_fails(self):
        (self.repo / ".github/workflows/ci.yml").write_text("", encoding="utf-8")
        self.assertEqual(self.problems(), [".github/workflows/ci.yml: no GITLEAKS_VERSION pin found"])

    def test_the_pins_in_this_repository_agree(self):
        self.assertEqual(cw.gitleaks_problems(), [])
        self.assertEqual(cw.problems(), [])


class Main(unittest.TestCase):
    def run_main(self, found):
        out = io.StringIO()
        with mock.patch.object(cw, "problems", return_value=found), contextlib.redirect_stdout(out):
            return cw.main(), out.getvalue()

    def test_no_problems_exits_zero_and_says_so(self):
        code, out = self.run_main([])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Workflow check passed: no deploy names its revision"))

    def test_problems_exit_one_and_are_listed(self):
        code, out = self.run_main(["a: x", "b: y"])
        self.assertEqual(code, 1)
        self.assertEqual(out, "Workflow check FAILED (2 problem(s)):\n  - a: x\n  - b: y\n")


if __name__ == "__main__":
    unittest.main()
