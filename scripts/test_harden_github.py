"""Tests for scripts/harden_github.py: the settings it sends, and the drift it reports."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import harden_github  # noqa: E402

R = f"repos/{harden_github.REPO}"


def good_repo():
    live = dict(harden_github.SETTINGS)
    live["security_and_analysis"] = {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
    }
    return live


def good_protection(contexts=None):
    return {
        "required_status_checks": {"contexts": harden_github.REQUIRED_CHECKS if contexts is None else contexts},
        "enforce_admins": {"enabled": True},
        "required_conversation_resolution": {"enabled": True},
        "required_linear_history": {"enabled": True},
        "allow_force_pushes": {"enabled": False},
    }


def run_check(responses, with_socket=False):
    """Run check() with canned gh answers keyed by endpoint: (ok, payload). Returns (exit, printed)."""
    def fake_gh(args, body=None):
        ok, payload = responses[args[0]]
        return ok, payload if isinstance(payload, str) else json.dumps(payload)

    out = io.StringIO()
    with mock.patch.object(harden_github, "gh", fake_gh), contextlib.redirect_stdout(out):
        code = harden_github.check(with_socket)
    return code, out.getvalue()


def healthy():
    return {
        R: (True, good_repo()),
        f"{R}/actions/permissions/workflow": (True, {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False}),
        f"{R}/branches/main/protection": (True, good_protection()),
    }


class Settings(unittest.TestCase):
    def test_merge_settings_allow_squash_only(self):
        s = harden_github.SETTINGS
        self.assertIs(s["allow_squash_merge"], True)
        for key in ("allow_merge_commit", "allow_rebase_merge", "allow_auto_merge"):
            self.assertIs(s[key], False, key)
        self.assertEqual(s["squash_merge_commit_title"], "PR_TITLE")
        self.assertEqual(s["squash_merge_commit_message"], "PR_BODY")

    def test_protection_is_strict_for_admins_too(self):
        p = harden_github.protection(False)
        self.assertIs(p["required_status_checks"]["strict"], True)
        self.assertIs(p["enforce_admins"], True)
        self.assertIs(p["required_conversation_resolution"], True)
        self.assertIs(p["required_linear_history"], True)
        self.assertIs(p["allow_force_pushes"], False)
        self.assertIs(p["allow_deletions"], False)
        self.assertEqual(p["required_pull_request_reviews"]["required_approving_review_count"], 0)

    def test_socket_checks_are_added_only_on_request(self):
        without = harden_github.protection(False)["required_status_checks"]["contexts"]
        with_ = harden_github.protection(True)["required_status_checks"]["contexts"]
        self.assertEqual(without, ["ci"])
        self.assertEqual(with_, ["ci", *harden_github.SOCKET_CHECKS])

    def test_calls_cover_the_endpoints_each_with_a_method(self):
        found = harden_github.calls(False)
        self.assertEqual(len(found), 11)
        for label, api, body in found:
            self.assertEqual(api[0], "-X", label)
            self.assertIn(api[1], ("PATCH", "PUT"), label)
        endpoints = [api[2] for _, api, _ in found]
        self.assertIn(f"{R}/branches/main/protection", endpoints)
        self.assertIn(f"{R}/private-vulnerability-reporting", endpoints)
        self.assertEqual(endpoints[0], R)

    def test_the_security_calls_send_the_settings_they_name(self):
        by_endpoint = {api[2]: (api[1], body) for _, api, body in harden_github.calls(False)}
        self.assertEqual(by_endpoint[f"{R}/topics"], ("PUT", {"names": harden_github.TOPICS}))
        self.assertEqual(by_endpoint[f"{R}/actions/permissions/workflow"], (
            "PUT", {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False}))
        self.assertEqual(by_endpoint[f"{R}/actions/permissions"], (
            "PUT", {"enabled": True, "allowed_actions": "selected"}))
        self.assertEqual(by_endpoint[f"{R}/actions/permissions/selected-actions"], (
            "PUT", {"github_owned_allowed": True, "verified_allowed": False,
                    "patterns_allowed": harden_github.ALLOWED_ACTIONS}))
        self.assertEqual(by_endpoint[f"{R}/actions/permissions/fork-pr-contributor-approval"], (
            "PUT", {"approval_policy": "all_external_contributors"}))
        self.assertEqual(by_endpoint[f"{R}/vulnerability-alerts"], ("PUT", None))
        self.assertEqual(by_endpoint[f"{R}/automated-security-fixes"], ("PUT", None))
        self.assertEqual(by_endpoint[f"{R}/private-vulnerability-reporting"], ("PUT", None))

    def test_secret_scanning_and_push_protection_are_both_enabled(self):
        body = next(b for _, api, b in harden_github.calls(False) if b and "security_and_analysis" in b)
        self.assertEqual(body["security_and_analysis"], {
            "secret_scanning": {"status": "enabled"},
            "secret_scanning_push_protection": {"status": "enabled"}})

    def test_the_repository_settings_are_the_ones_the_gate_expects(self):
        s = harden_github.SETTINGS
        self.assertIs(s["delete_branch_on_merge"], True)
        self.assertIs(s["has_wiki"], False)
        self.assertIs(s["has_projects"], False)
        self.assertEqual(s["homepage"], "https://explainables.kphutt.com")

    def test_calls_pass_the_socket_choice_to_protection(self):
        body = harden_github.calls(True)[-1][2]
        self.assertEqual(body["required_status_checks"]["contexts"][-2:], harden_github.SOCKET_CHECKS)


class Gh(unittest.TestCase):
    def run_gh(self, args, body, result):
        with mock.patch.object(harden_github.subprocess, "run", return_value=result) as run:
            return harden_github.gh(args, body), run.call_args

    def test_a_call_without_a_body_sends_no_input(self):
        (ok, text), call = self.run_gh(["x"], None, CompletedProcess([], 0, "out\n", ""))
        self.assertEqual((ok, text), (True, "out"))
        self.assertEqual(call.args[0], ["gh", "api", "x"])
        self.assertIsNone(call.kwargs["input"])

    def test_a_call_with_a_body_sends_it_as_json_on_stdin(self):
        (ok, _), call = self.run_gh(["x"], {"a": 1}, CompletedProcess([], 0, "", ""))
        self.assertTrue(ok)
        self.assertEqual(call.args[0], ["gh", "api", "x", "--input", "-"])
        self.assertEqual(call.kwargs["input"], '{"a": 1}')

    def test_output_wins_over_the_error_text_when_both_exist(self):
        (_, text), _ = self.run_gh(["x"], None, CompletedProcess([], 0, "out", "warning"))
        self.assertEqual(text, "out")

    def test_a_failure_returns_the_error_text(self):
        (ok, text), _ = self.run_gh(["x"], None, CompletedProcess([], 1, "", "boom\n"))
        self.assertEqual((ok, text), (False, "boom"))


class Check(unittest.TestCase):
    def test_no_drift_exits_zero(self):
        code, out = run_check(healthy())
        self.assertEqual((code, out), (0, "no drift\n"))

    def test_unreadable_repo_exits_two(self):
        code, out = run_check({R: (False, "HTTP 404")})
        self.assertEqual(code, 2)
        self.assertIn("could not read kphutt/explorables: HTTP 404", out)

    def test_a_changed_setting_is_reported(self):
        r = healthy()
        r[R][1]["allow_merge_commit"] = True
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("drift: allow_merge_commit is True, want False", out)
        self.assertIn("1 setting(s) differ", out)

    def test_secret_scanning_off_is_reported(self):
        r = healthy()
        r[R][1]["security_and_analysis"] = {}
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("secret_scanning is None, want 'enabled'", out)
        self.assertIn("secret_scanning_push_protection is None, want 'enabled'", out)
        self.assertIn("2 setting(s) differ", out)

    def test_a_writable_actions_token_is_reported(self):
        r = healthy()
        r[f"{R}/actions/permissions/workflow"] = (True, {"default_workflow_permissions": "write"})
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("the default Actions token is not read-only", out)

    def test_an_unreadable_actions_token_setting_is_reported(self):
        r = healthy()
        r[f"{R}/actions/permissions/workflow"] = (False, "HTTP 403")
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("drift: could not read the default Actions token setting: HTTP 403", out)
        self.assertIn("1 setting(s) differ", out)

    def test_actions_that_can_approve_pull_requests_are_reported(self):
        for value in (True, None):
            r = healthy()
            r[f"{R}/actions/permissions/workflow"] = (True, {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": value})
            code, out = run_check(r)
            self.assertEqual(code, 1, value)
            self.assertIn("drift: Actions can approve pull requests", out)

    def test_missing_protection_is_reported(self):
        r = healthy()
        r[f"{R}/branches/main/protection"] = (False, "HTTP 404")
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("no branch protection on main", out)

    def test_wrong_required_checks_are_reported(self):
        r = healthy()
        r[f"{R}/branches/main/protection"] = (True, good_protection(["other"]))
        _, out = run_check(r)
        self.assertIn("required checks are ['other'], want ['ci']", out)

    def test_socket_checks_are_wanted_only_with_the_flag(self):
        both = ["ci", *harden_github.SOCKET_CHECKS]
        r = healthy()
        r[f"{R}/branches/main/protection"] = (True, good_protection(both))
        self.assertEqual(run_check(r, with_socket=True)[0], 0)
        self.assertEqual(run_check(r, with_socket=False)[0], 1)

    def test_the_order_github_lists_the_checks_in_is_not_drift(self):
        r = healthy()
        r[f"{R}/branches/main/protection"] = (
            True, good_protection(list(reversed(["ci", *harden_github.SOCKET_CHECKS]))))
        self.assertEqual(run_check(r, with_socket=True)[0], 0)

    def test_each_protection_switch_is_reported_when_off(self):
        for key in ("enforce_admins", "required_conversation_resolution", "required_linear_history"):
            r = healthy()
            r[f"{R}/branches/main/protection"][1][key] = {"enabled": False}
            code, out = run_check(r)
            self.assertEqual(code, 1, key)
            self.assertIn(f"{key} is off", out)

    def test_allowed_force_pushes_are_reported(self):
        r = healthy()
        r[f"{R}/branches/main/protection"][1]["allow_force_pushes"] = {"enabled": True}
        code, out = run_check(r)
        self.assertEqual(code, 1)
        self.assertIn("force pushes are allowed", out)


def run_main(*args, results=None):
    """Run main() with canned gh results (one per call, default all ok). Returns (exit, printed, calls)."""
    calls = []

    def fake_gh(api, body=None):
        calls.append((api, body))
        if results is None:
            return True, ""
        return results[len(calls) - 1]

    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["harden_github.py", *args]), \
            mock.patch.object(harden_github, "gh", fake_gh), contextlib.redirect_stdout(out):
        try:
            code = harden_github.main()
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), calls


class Main(unittest.TestCase):
    def test_an_unknown_argument_exits_with_the_usage_text(self):
        code, _, calls = run_main("--nope")
        self.assertEqual(code, harden_github.__doc__)
        self.assertEqual(calls, [])

    def test_dry_run_sends_nothing_and_prints_every_call(self):
        code, out, calls = run_main("--dry-run")
        self.assertEqual((code, calls), (0, []))
        self.assertEqual(out.count("would set "), 11)
        self.assertIn("gh api -X PUT repos/kphutt/explorables/vulnerability-alerts\n", out)

    def test_applying_sends_every_call_in_order(self):
        code, out, calls = run_main()
        self.assertEqual(code, 0)
        self.assertEqual(calls, [(api, body) for _, api, body in harden_github.calls(False)])
        self.assertEqual(out.count("[ok] "), 11)

    def test_one_failure_does_not_stop_the_rest_and_fails_the_run(self):
        results = [(True, "")] * 11
        results[2] = (False, "HTTP 403")
        code, out, calls = run_main(results=results)
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 11)
        self.assertIn("[FAILED] Actions token read-only, and it cannot approve pull requests: HTTP 403", out)
        self.assertIn("1 setting(s) did not apply", out)

    def test_with_socket_reaches_the_protection_call(self):
        _, _, calls = run_main("--with-socket")
        contexts = calls[-1][1]["required_status_checks"]["contexts"]
        self.assertEqual(contexts, ["ci", *harden_github.SOCKET_CHECKS])

    def test_check_flag_runs_the_read_only_check(self):
        with mock.patch.object(harden_github, "check", return_value=7) as chk:
            code, _, calls = run_main("--check", "--with-socket")
        chk.assert_called_once_with(True)
        self.assertEqual((code, calls), (7, []))


if __name__ == "__main__":
    unittest.main()
