"""Unit tests for smoke.py: refused methods, OPTIONS, redirects, landing-page links, the --edge checks and their arguments.

    python -m unittest discover -s scripts -p "test_*.py"

The server tests run a small local HTTP server that answers like the real one, or deliberately
differs, and check smoke.py names the difference. The --edge tests stand in for the network.
"""

from __future__ import annotations

import contextlib
import io
import re
import ssl
import sys
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import smoke  # noqa: E402

OLD = "old.example.com"
NEW = "https://new.example.com"


def serve(refuse=smoke.REFUSED_METHODS, options=(204, smoke.ALLOW), redirect=True, location=None, status=301, hsts=None):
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
                value = smoke.expected_headers()[smoke.HSTS] if hsts is None else hsts
                if value:
                    self.send_header(smoke.HSTS, value)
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

    def test_the_301_must_carry_the_catch_all_hsts(self):
        for hsts in ("", "max-age=1"):
            with self.subTest(hsts=hsts):
                problems = self.check(self.start(hsts=hsts))
                self.assertEqual(len(problems), 2, problems)
                self.assertIn("Strict-Transport-Security is", problems[0])


class Edge(unittest.TestCase):
    def test_edge_asks_the_live_old_host_itself(self):
        asked = []

        def fake(method, url, host=None):
            asked.append((method, url, host))
            return 301, {"Location": NEW + url[len("https://" + OLD):], smoke.HSTS: smoke.expected_headers()[smoke.HSTS]}

        with mock.patch.object(smoke, "request", fake):
            self.assertEqual(smoke.redirect_problems("https://unused.example.com", OLD, NEW, "page", local=False), [])
        self.assertEqual(asked, [("GET", f"https://{OLD}/", None), ("GET", f"https://{OLD}/page/?x=1", None)])

    def test_a_certificate_must_have_more_than_the_threshold_left(self):
        days = {"ok.example.com": smoke.CERT_DAYS + 1, "edge.example.com": smoke.CERT_DAYS, "low.example.com": 1}
        problems = smoke.cert_problems(list(days), days.get)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(problems[0].startswith("edge.example.com: certificate expires"), problems)
        self.assertTrue(problems[1].startswith("low.example.com: certificate expires"), problems)

    def test_a_certificate_that_does_not_verify_fails(self):
        def broken(host):
            raise ssl.SSLCertVerificationError("bad cert")

        problems = smoke.cert_problems(["bad.example.com"], broken)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("could not be verified", problems[0])

    def test_edge_takes_no_url_and_no_local(self):
        for argv in (["--edge", "https://x.example.com"], ["--edge", "--local"], [], ["a", "b"]):
            with self.subTest(argv=argv), mock.patch.object(sys, "argv", ["smoke.py", *argv]):
                with self.assertRaises(SystemExit) as cm:
                    smoke.main()
                self.assertEqual(cm.exception.code, smoke.__doc__)

    def test_a_server_that_does_not_answer_is_a_fail_line_not_a_traceback(self):
        server, base = serve()
        server.shutdown()
        server.server_close()  # the port now refuses connections
        with self.assertRaises(SystemExit) as cm:
            smoke.request("GET", base + "/")
        self.assertTrue(str(cm.exception.code).startswith("FAIL: GET "), cm.exception.code)


class LandingLinks(unittest.TestCase):
    def test_every_explainable_on_disk_is_linked_from_the_real_landing_page(self):
        landing = (smoke.SOURCE / "index.html").read_text(encoding="utf-8")
        self.assertTrue(smoke.slugs())
        self.assertEqual(smoke.unlinked(landing, smoke.slugs()), [])

    def test_a_missing_or_inexact_link_is_named(self):
        landing = '<a href="/one/">One</a> <a href="/two">Two</a> <a href="/three/x.html">Three</a>'
        self.assertEqual(smoke.unlinked(landing, ["one", "two", "three", "four"]), ["two", "three", "four"])


class LandingImages(unittest.TestCase):
    def test_img_and_source_urls_are_found(self):
        landing = ('<picture><source media="(x)" srcset="/a/still.svg"><img src="/a/live.svg" alt=""></picture>'
                   '<img src="https://other.example/x.png" alt="">')
        self.assertEqual(smoke.landing_images(landing), ["/a/live.svg", "/a/still.svg"])

    def test_every_real_landing_image_exists_on_disk(self):
        landing = (smoke.SOURCE / "index.html").read_text(encoding="utf-8")
        images = smoke.landing_images(landing)
        self.assertIn("/assets/previews/super-element-still.svg", images)
        for image in images:
            self.assertTrue((smoke.SOURCE / image.lstrip("/")).is_file(), image)

    def test_every_animated_card_has_a_reduced_motion_still(self):
        landing = (smoke.SOURCE / "index.html").read_text(encoding="utf-8")
        previews = smoke.SOURCE / "assets" / "previews"
        cards = re.findall(r"<li class=\"card\">.*?</li>", landing, re.S)
        self.assertTrue(cards, "the landing page has no cards")
        for card in cards:
            img = re.search(r'<img\b[^>]*\ssrc="/assets/previews/([a-z0-9-]+)\.svg"', card)
            if not img:
                continue
            slug = img.group(1)
            with self.subTest(card=slug):
                self.assertIn("<picture>", card, f"the {slug} card is not wrapped in <picture>")
                source = f'<source media="(prefers-reduced-motion: reduce)" srcset="/assets/previews/{slug}-still.svg">'
                self.assertIn(source, card)
                self.assertLess(card.index("<source"), card.index("<img"))
                moving = (previews / f"{slug}.svg").read_text(encoding="utf-8")
                self.assertIn("<animateTransform", moving)
                self.assertNotIn("<animate", (previews / f"{slug}-still.svg").read_text(encoding="utf-8"))

    def test_card_animations_redraw_only_when_the_pose_changes(self):
        # Chromium repaints a smooth animation, or any <animate> of an attribute, on every frame.
        # A discrete animateTransform repaints only at its steps (pages/assets/README.md).
        previews = smoke.SOURCE / "assets" / "previews"
        for svg in sorted(previews.glob("*.svg")):
            text = svg.read_text(encoding="utf-8")
            with self.subTest(svg=svg.name):
                self.assertNotRegex(text, r"<animate[\s>/]|<animateMotion|<set[\s>/]")
                for tag in re.findall(r"<animateTransform\b[^>]*>", text):
                    self.assertIn('calcMode="discrete"', tag)


class LocalVerify(unittest.TestCase):
    def test_the_smoke_step_passes_local_as_ci_does(self):
        import local_verify

        ran = []
        with (mock.patch.object(local_verify, "run", lambda cmd, label: ran.append(cmd)),
              mock.patch.object(sys, "argv", ["local_verify.py", "--smoke", "http://127.0.0.1:8080"]),
              contextlib.redirect_stdout(io.StringIO()) as out):  # main() prints "local gate passed"; nothing ran
            local_verify.main()
        self.assertEqual(ran[-1][1:], ["scripts/smoke.py", "http://127.0.0.1:8080", "--local"])
        self.assertIn("and its smoke test", out.getvalue())


if __name__ == "__main__":
    unittest.main()
