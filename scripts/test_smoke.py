"""Unit tests for the smoke checks that need a server: refused methods, OPTIONS and redirects.

    python -m unittest discover -s scripts -p "test_*.py"

Each test runs a small local HTTP server that answers like the real one, or deliberately
differs, and checks smoke.py names the difference.
"""

from __future__ import annotations

import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import smoke  # noqa: E402

OLD = "old.example.com"
NEW = "https://new.example.com"


def serve(refuse=smoke.REFUSED_METHODS, options=(204, smoke.ALLOW), redirect=True, location=None, status=301):
    """A server on a free port: the real answers by default, one thing different per test."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # noqa: D102
            pass

        def reply(self):
            if self.command in refuse:
                self.send_response(405)
            elif self.command == "OPTIONS":
                self.send_response(options[0])
                self.send_header("Allow", options[1])
            elif redirect and self.headers.get("Host") == OLD:
                self.send_response(status)
                self.send_header("Location", location or NEW + self.path)
            else:
                self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_TRACE = do_OPTIONS = reply

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class Served(unittest.TestCase):
    def start(self, **kwargs) -> str:
        server, base = serve(**kwargs)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return base


class Methods(Served):
    def test_the_real_answers_pass(self):
        self.assertEqual(smoke.method_problems(self.start()), [])

    def test_each_refused_method_must_be_405(self):
        for method in smoke.REFUSED_METHODS:
            with self.subTest(method=method):
                rest = tuple(m for m in smoke.REFUSED_METHODS if m != method)
                problems = smoke.method_problems(self.start(refuse=rest))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(f"{method} /: status 200", problems[0])

    def test_options_must_be_204(self):
        problems = smoke.method_problems(self.start(options=(200, smoke.ALLOW)))
        self.assertTrue(any("OPTIONS /: status 200" in p for p in problems), problems)

    def test_allow_must_be_exact(self):
        for allow in ("OPTIONS, HEAD, GET, POST", "GET, HEAD, OPTIONS", "OPTIONS, HEAD", ""):
            with self.subTest(allow=allow):
                problems = smoke.method_problems(self.start(options=(204, allow)))
                self.assertTrue(any("Allow is" in p for p in problems), problems)


class Redirects(Served):
    def check(self, base, slug="page"):
        return smoke.redirect_problems(base, OLD, NEW, slug, local=True)

    def test_the_exact_redirect_passes_and_asks_for_the_query(self):
        self.assertEqual(self.check(self.start()), [])
        self.assertEqual(smoke.redirect_probes("page"), ["/", "/page/?x=1"])

    def test_no_redirect_fails(self):
        self.assertEqual(len(self.check(self.start(redirect=False))), 2)

    def test_a_302_fails(self):
        self.assertEqual(len(self.check(self.start(status=302))), 2)

    def test_a_dropped_query_fails(self):
        problems = self.check(self.start(location=NEW + "/page/"))
        self.assertEqual(len(problems), 2, problems)

    def test_the_wrong_destination_fails(self):
        self.assertEqual(len(self.check(self.start(location="https://elsewhere.example.com/"))), 2)

    def test_no_security_headers_are_required_on_the_301(self):
        # The test server's 301 carries no HSTS or CSP, and passes.
        self.assertEqual(self.check(self.start()), [])


if __name__ == "__main__":
    unittest.main()
