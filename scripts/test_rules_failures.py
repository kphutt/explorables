"""Unit tests for the failure branches of scripts/rules.py.

    python -m unittest discover -s scripts -p "test_*.py"

Each failing-input test gives one rule one bad input and checks that the rule names it, so
deleting the check makes the test fail. Three tests (a relative load, the real config, the
wanted redirect list) give good input and expect no failure. They call rules.py directly, with
a small folder or a copy of the real server config, and need no built site.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check as ce  # noqa: E402
import rules  # noqa: E402

BASE = "https://explainables.kphutt.com"
FLOOR = {"script-src": {"'self'"}}


def loads(files: dict) -> list:
    """The failures check_no_outside_loads reports for a folder holding `files`."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, text in files.items():
            (root / name).write_text(text, encoding="utf-8")
        failures = []
        rules.check_no_outside_loads(root, BASE, failures)
        return failures


class Policy(unittest.TestCase):
    def test_a_non_ascii_character_fails(self):
        problems = rules.policy_problems("default-src 'none'\u00a0; script-src 'self'", (), FLOOR)
        self.assertTrue(any("non-ASCII" in p for p in problems), problems)

    def test_a_control_character_fails(self):
        problems = rules.policy_problems("default-src 'none'\x01", (), FLOOR)
        self.assertTrue(any("non-ASCII or control" in p for p in problems), problems)

    def test_a_directive_with_no_value_fails(self):
        problems = rules.policy_problems("script-src", (), FLOOR)
        self.assertEqual(problems, ["script-src has no value"])


class Loads(unittest.TestCase):
    def test_a_video_poster_from_another_origin_fails(self):
        failures = loads({"a.html": '<video poster="https://cdn.example.com/p.png"></video>'})
        self.assertEqual(failures, ["a.html: loads https://cdn.example.com/p.png from another origin"])

    def test_an_object_from_another_origin_fails(self):
        failures = loads({"a.html": '<object data="https://cdn.example.com/o.swf"></object>'})
        self.assertEqual(failures, ["a.html: loads https://cdn.example.com/o.swf from another origin"])

    def test_a_data_url_in_a_stylesheet_fails(self):
        failures = loads({"a.css": "a { background: url(data:image/png;base64,AAAA) }"})
        self.assertEqual(len(failures), 1)
        self.assertIn("a.css: data: URL load data:image/png;base64,AAAA", failures[0])

    def test_a_data_url_in_a_page_fails(self):
        failures = loads({"a.html": '<img src="data:image/png;base64,AAAA">'})
        self.assertEqual(len(failures), 1)
        self.assertIn("a.html: data: URL load", failures[0])

    def test_a_same_origin_load_by_absolute_url_fails(self):
        failures = loads({"a.html": f'<img src="{BASE}/x.png">'})
        self.assertEqual(failures, [f"a.html: loads {BASE}/x.png by absolute URL -- use a relative one"])

    def test_a_relative_load_passes(self):
        self.assertEqual(loads({"a.html": '<img src="x.png">'}), [])


def server_failures(edit=None, text=None) -> list:
    """What check_server_headers reports for the real config, after `edit` changes its text."""
    source = ce.CONFIG.read_text(encoding="utf-8") if text is None else text
    if edit:
        edited = edit(source)
        assert edited != source, "the edit changed nothing"
        source = edited
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "server" / "sws.toml"
        config.parent.mkdir()
        config.write_text(source, encoding="utf-8")
        failures = []
        rules.check_server_headers(failures, config, ce.POLICY_FLOOR, ce.REQUIRED_DIRECTIVES,
                                   ce.REQUIRED_HEADERS, ce.REFUSED_HSTS_FLAGS)
        return failures


class ServerHeaders(unittest.TestCase):
    def test_the_real_config_passes(self):
        self.assertEqual(server_failures(), [])

    def test_an_unreadable_config_fails_and_returns_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            failures = []
            config = Path(tmp) / "server" / "sws.toml"
            self.assertIsNone(rules.check_server_headers(failures, config, ce.POLICY_FLOOR, ce.REQUIRED_DIRECTIVES,
                                                         ce.REQUIRED_HEADERS, ce.REFUSED_HSTS_FLAGS))
            self.assertEqual(len(failures), 1)
            self.assertIn("server/sws.toml could not be read", failures[0])

    def test_a_config_that_is_not_toml_fails(self):
        failures = server_failures(text="this is = = not toml")
        self.assertEqual(len(failures), 1)
        self.assertIn("could not be read", failures[0])

    def test_no_catch_all_rule_fails(self):
        failures = server_failures(lambda s: s.replace('source = "**"\n', 'source = "/only"\n', 1))
        self.assertIn('server/sws.toml: no catch-all [[advanced.headers]] rule with source = "**"', failures)

    def test_a_header_set_twice_in_different_case_fails(self):
        failures = server_failures(lambda s: s.replace('X-Frame-Options = "DENY"\n',
                                                       'X-Frame-Options = "DENY"\nx-frame-options = "SAMEORIGIN"\n', 1))
        self.assertTrue(any("sets x-frame-options twice (names differ only in case)" in f for f in failures), failures)

    def test_a_narrow_rule_may_not_override_a_security_header(self):
        failures = server_failures(lambda s: s.replace('source = "/sitemap.xml"\n',
                                                       'source = "/sitemap.xml"\nheaders.X-Frame-Options = "ALLOWALL"\n', 1))
        self.assertTrue(any("sets x-frame-options, which would override the catch-all" in f for f in failures), failures)

    def test_a_missing_permissions_policy_fails(self):
        def drop(source: str) -> str:
            return "".join(line for line in source.splitlines(keepends=True)
                           if not line.startswith("Permissions-Policy"))
        self.assertIn("server/sws.toml: no Permissions-Policy header", server_failures(drop))


class Redirects(unittest.TestCase):
    ONE = (("old.example.com", "https://new.example.com"),)

    def entry(self, host: str) -> dict:
        return rules.expected_redirects(((host, "https://new.example.com"),))[0]

    def test_the_wanted_list_passes(self):
        self.assertEqual(rules.redirect_problems("f", rules.expected_redirects(self.ONE), self.ONE), [])

    def test_a_missing_entry_is_named(self):
        problems = rules.redirect_problems("f", [], self.ONE)
        self.assertEqual(len(problems), 1)
        self.assertIn("REDIRECTS needs", problems[0])

    def test_an_extra_entry_is_named(self):
        found = [self.entry("old.example.com"), self.entry("other.example.com")]
        problems = rules.redirect_problems("f", found, self.ONE)
        self.assertEqual(len(problems), 1)
        self.assertIn("is not in REDIRECTS", problems[0])

    def test_a_list_in_another_order_fails(self):
        two = (("a.example.com", "https://new.example.com"), ("b.example.com", "https://new.example.com"))
        found = list(reversed(rules.expected_redirects(two)))
        problems = rules.redirect_problems("f", found, two)
        self.assertEqual(len(problems), 1)
        self.assertIn("is not exactly the list REDIRECTS implies", problems[0])


class References(unittest.TestCase):
    def test_an_empty_or_fragment_only_reference_is_not_a_file(self):
        root = Path("/site")
        page = root / "index.html"
        self.assertIsNone(rules.resolve_ref("", BASE, root, page))
        self.assertIsNone(rules.resolve_ref("#top", BASE, root, page))
        self.assertIsNone(rules.resolve_ref("?q=1", BASE, root, page))


if __name__ == "__main__":
    unittest.main()
