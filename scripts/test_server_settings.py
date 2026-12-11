"""Unit tests for the rule that every server feature explainables do not use stays off.

    python -m unittest discover -s scripts -p "test_*.py"

Each test starts from a copy of the real server config, turns one feature back on, leaves it
out or misspells it, and checks the gate names it.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check as ce  # noqa: E402
import rules  # noqa: E402

# A value that turns each feature back on.
ON = {
    "health": True,
    "metrics": True,
    "maintenance-mode": True,
    "accept-markdown": True,
    "cors-allow-origins": "https://example.com",
    "basic-auth": "user:$2y$05$hash",
    "page-fallback": "index.html",
    "directory-listing": True,
    "directory-listing-download": ["targz"],
    "compression-static": True,
    "follow-symlinks": True,
    "tls": True,
    "http2": True,
    "https-redirect": True,
    "use-relative-root": True,
    "etag": True,
    "log-remote-address": True,
    "log-x-real-ip": True,
    "log-forwarded-for": True,
    "log-trace-context": True,
}

NAME = "server/sws.toml"
OLD = "old.example.com"
NEW = "https://new.example.com"
PAIRS = ((OLD, NEW),)


class Settings(unittest.TestCase):
    def setUp(self):
        # The real config, and a copy without its redirects, so each test below can add the
        # exact list it is about.
        self.real = tomllib.loads(ce.CONFIG.read_text(encoding="utf-8"))
        self.parsed = copy.deepcopy(self.real)
        self.parsed["advanced"].pop("redirects", None)

    def problems(self, parsed=None, redirects=()) -> list:
        return rules.server_settings_problems(NAME, parsed or self.parsed, redirects)

    def test_beta5_tuning_keys_may_be_written_out_but_are_not_required(self):
        for key, value in (("max-header-size", 16384), ("max-connections", 0), ("ipv6-only", False)):
            with self.subTest(key=key):
                self.assertEqual(self.changed(key, value), [])

    def test_beta5_tuning_keys_with_a_loosening_value_fail(self):
        for key, value in (("max-header-size", 16385), ("max-header-size", 1073741824), ("max-header-size", 0),
                           ("max-header-size", "big"), ("max-header-size", True), ("max-header-size", 1.5),
                           ("max-connections", 1), ("max-connections", -1), ("max-connections", "0"),
                           ("max-connections", False), ("ipv6-only", "yes"), ("ipv6-only", 1)):
            with self.subTest(key=key, value=value):
                found = self.changed(key, value)
                self.assertEqual(len(found), 1, found)
                self.assertIn(f"{key} must be", found[0])

    def test_the_tuning_keys_at_the_edges_of_their_bounds_pass(self):
        for key, value in (("max-header-size", 1), ("max-header-size", 16384), ("max-connections", 0),
                           ("ipv6-only", True)):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.changed(key, value), [])

    def changed(self, key, value=None, remove=False) -> list:
        parsed = copy.deepcopy(self.parsed)
        if remove:
            del parsed["general"][key]
        else:
            parsed["general"][key] = value
        return self.problems(parsed)

    def assertNames(self, problems, needle):
        self.assertTrue(any(needle in p for p in problems), f"no problem mentioning {needle!r}: {problems}")

    def test_the_real_config_passes(self):
        self.assertEqual(self.problems(self.real, tuple(ce.REDIRECTS)), [])

    def test_the_real_config_without_its_redirects_passes_with_none_listed(self):
        self.assertEqual(self.problems(), [])

    def test_the_old_name_redirects_to_the_new_one(self):
        self.assertEqual(ce.ORIGIN, "https://explainables.kphutt.com")
        self.assertEqual(list(ce.REDIRECTS), [("explorables.kphutt.com", "https://explainables.kphutt.com")])
        self.assertEqual(self.real["advanced"]["redirects"], [{
            "host": "explorables.kphutt.com", "source": "/{**}",
            "destination": "https://explainables.kphutt.com/$1", "kind": 301}])

    def test_every_feature_on_fails(self):
        self.assertEqual(set(ON), set(rules.SERVER_FEATURES_OFF), "ON must cover every feature the gate turns off")
        for key, value in ON.items():
            with self.subTest(key=key):
                self.assertNames(self.changed(key, value), f"{key} is {value!r}")

    def test_every_feature_left_out_fails(self):
        for key in rules.SERVER_FEATURES_OFF:
            with self.subTest(key=key):
                self.assertNames(self.changed(key, remove=True), f"{key} must be set")

    def test_off_written_with_the_wrong_type_fails(self):
        # 0 == False in Python, and SWS would reject "false" for a bool, but neither is the
        # value the gate means, so neither passes.
        self.assertNames(self.changed("health", 0), "health is 0")
        self.assertNames(self.changed("cors-allow-origins", []), "cors-allow-origins is []")

    def test_a_key_is_either_off_or_allowed(self):
        # A key in both lists reads as free to set, though the gate holds it off.
        self.assertEqual(set(rules.SERVER_FEATURES_OFF) & rules.SERVER_KEYS_ALLOWED, set())

    def test_unknown_key_fails(self):
        self.assertNames(self.changed("rewrites", True), "rewrites is not a key this gate knows")

    def test_misspelled_key_fails(self):
        # SWS would warn about helth and keep health at its default.
        parsed = copy.deepcopy(self.parsed)
        parsed["general"]["helth"] = parsed["general"].pop("health")
        problems = self.problems(parsed)
        self.assertNames(problems, "helth is not a key this gate knows")
        self.assertNames(problems, "health must be set")

    def test_v2_key_fails(self):
        self.assertNames(self.changed("ignore-hidden-files", True), "ignore-hidden-files is not a key")

    def test_unknown_section_fails(self):
        parsed = copy.deepcopy(self.parsed)
        parsed["extra"] = {}
        self.assertNames(self.problems(parsed), "[extra] is not a section")

    def test_advanced_features_fail(self):
        for table in ("rewrites", "redirects", "virtual-hosts", "memory-cache"):
            with self.subTest(table=table):
                parsed = copy.deepcopy(self.parsed)
                parsed["advanced"][table] = [{"source": "/a", "destination": "/b"}]
                self.assertNames(self.problems(parsed), f"[advanced.{table}]")

    def with_redirects(self, entries):
        parsed = copy.deepcopy(self.parsed)
        parsed["advanced"]["redirects"] = entries
        return parsed

    def exact(self, **change):
        entry = {"host": OLD, "source": "/{**}", "destination": f"{NEW}/$1", "kind": 301}
        entry.update(change)
        return entry

    def test_the_exact_redirect_list_passes(self):
        self.assertEqual(self.problems(self.with_redirects([self.exact()]), PAIRS), [])

    def test_a_listed_redirect_missing_from_the_config_fails(self):
        self.assertNames(self.problems(None, PAIRS), "[advanced.redirects] is missing")
        self.assertNames(self.problems(self.with_redirects([]), PAIRS), "REDIRECTS needs")

    def test_a_configured_redirect_not_listed_fails(self):
        self.assertNames(self.problems(self.with_redirects([self.exact()])), "[advanced.redirects]")
        extra = self.exact(host="other.example.com")
        self.assertNames(self.problems(self.with_redirects([self.exact(), extra]), PAIRS), "is not in REDIRECTS")

    def test_a_redirect_that_differs_fails(self):
        for label, change in (("302", {"kind": 302}), ("wildcard host", {"host": "*"}),
                              ("other source", {"source": "/a"}), ("other destination", {"destination": NEW}),
                              ("extra key", {"extra": 1})):
            with self.subTest(label):
                self.assertNames(self.problems(self.with_redirects([self.exact(**change)]), PAIRS), "REDIRECTS")

    def test_a_wrong_table_fails_even_with_the_right_redirects(self):
        parsed = self.with_redirects([self.exact()])
        parsed["advanced"]["rewrites"] = [{"source": "/a", "destination": "/b"}]
        self.assertNames(self.problems(parsed, PAIRS), "[advanced.rewrites]")

    def test_idle_timeout_zero_fails(self):
        self.assertNames(self.changed("idle-timeout", 0), "idle-timeout must be set")

    def test_idle_timeout_negative_fails(self):
        self.assertNames(self.changed("idle-timeout", -1), "idle-timeout must be set")

    def test_idle_timeout_left_out_fails(self):
        self.assertNames(self.changed("idle-timeout", remove=True), "idle-timeout must be set")

    def test_idle_timeout_not_a_number_fails(self):
        self.assertNames(self.changed("idle-timeout", True), "idle-timeout must be set")
        self.assertNames(self.changed("idle-timeout", "30"), "idle-timeout must be set")

    def test_idle_timeout_of_one_passes(self):
        self.assertEqual(self.changed("idle-timeout", 1), [])


class Wired(unittest.TestCase):
    """The gate runs the rule on the file it is given, not on parsed data."""

    def edited(self, old: str, new: str) -> list:
        with tempfile.TemporaryDirectory() as tmp:
            server = Path(tmp) / "server"
            server.mkdir()
            config = server / "sws.toml"
            text = ce.CONFIG.read_text(encoding="utf-8")
            self.assertIn(old, text)
            config.write_text(text.replace(old, new, 1), encoding="utf-8")
            failures = []
            ce.check_server(failures, config)
            return failures

    def test_the_gate_passes_the_real_config(self):
        failures = []
        ce.check_server(failures)
        self.assertEqual(failures, [])

    def test_the_gate_reads_its_config(self):
        failures = self.edited("health = false", "health = true")
        self.assertTrue(any("health is True" in f for f in failures), failures)

    def test_the_gate_checks_idle_timeout(self):
        failures = self.edited("idle-timeout = 30", "idle-timeout = 0")
        self.assertTrue(any("idle-timeout must be set" in f for f in failures), failures)

    def test_the_gate_refuses_redirects(self):
        rule = '\n[[advanced.redirects]]\nsource = "/a"\ndestination = "/b"\nkind = 301\n'
        failures = self.edited("[advanced]\n", "[advanced]\n" + rule)
        self.assertTrue(any("[advanced.redirects]" in f for f in failures), failures)

    def test_a_file_it_cannot_read_fails(self):
        failures = []
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "server").mkdir()
            rules.check_server_settings(failures, Path(tmp) / "server" / "missing.toml")
        self.assertTrue(any("could not be read" in f for f in failures), failures)

    def test_the_gate_reads_REDIRECTS(self):
        # check.py compares the file with the list in scripts/build.py, so a list that differs
        # from what the file carries fails, in either direction.
        old = ce.REDIRECTS
        try:
            ce.REDIRECTS = list(PAIRS)
            listed_other = []
            ce.check_server(listed_other)
            ce.REDIRECTS = []
            listed_none = []
            ce.check_server(listed_none)
        finally:
            ce.REDIRECTS = old
        self.assertTrue(any("REDIRECTS needs" in f for f in listed_other), listed_other)
        self.assertTrue(any("[advanced.redirects] turns on a feature" in f for f in listed_none), listed_none)

    def test_the_default_allows_only_headers(self):
        rule = '\n[[advanced.redirects]]\nsource = "/a"\ndestination = "/b"\nkind = 301\n'
        with tempfile.TemporaryDirectory() as tmp:
            server = Path(tmp) / "server"
            server.mkdir()
            config = server / "sws.toml"
            config.write_text(ce.CONFIG.read_text(encoding="utf-8").replace("[advanced]\n", "[advanced]\n" + rule, 1),
                              encoding="utf-8")
            failures = []
            rules.check_server_settings(failures, config)
        self.assertTrue(any("[advanced.redirects]" in f for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
