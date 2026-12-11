"""Tests for the command line of scripts/indexnow.py: snapshot, submit and the network around them."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import indexnow  # noqa: E402

ORIGIN = indexnow.ORIGIN
TEST_KEY = "test-key-" + "0" * 8


def sitemap(*pages):
    rows = "".join(f"<url><loc>{u}</loc><lastmod>{m}</lastmod></url>" for u, m in pages)
    return (f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>').encode()


class Response:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def run_main(*args, fetch=None, urlopen=None, key=TEST_KEY):
    """Run main() with the network replaced. Returns (exit, printed, requests sent)."""
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append((req, timeout))
        return urlopen(req) if urlopen else Response()

    out = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        key_file = Path(d) / "indexnow.txt"
        key_file.write_text(key + "\n", encoding="utf-8")
        with mock.patch.object(indexnow, "KEY_FILE", key_file), \
                mock.patch.object(indexnow, "fetch", fetch or (lambda url: b"")), \
                mock.patch.object(indexnow.urllib.request, "urlopen", fake_urlopen), \
                contextlib.redirect_stdout(out):
            try:
                code = indexnow.main(["indexnow.py", *args])
            except SystemExit as e:
                code = e.code
    return code, out.getvalue(), sent


class Arguments(unittest.TestCase):
    def test_wrong_arguments_exit_with_the_usage(self):
        for args in ((), ("snapshot",), ("other", "a.xml"), ("submit", "a.xml", "extra")):
            code, _, _ = run_main(*args)
            self.assertEqual(code, "usage: indexnow.py snapshot|submit BEFORE.xml", args)


class Snapshot(unittest.TestCase):
    def test_it_saves_the_live_sitemap(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return b"<live/>"

        with tempfile.TemporaryDirectory() as d:
            before = Path(d) / "before.xml"
            code, _, _ = run_main("snapshot", str(before), fetch=fetch)
            self.assertEqual((code, before.read_bytes()), (0, b"<live/>"))
        self.assertEqual(asked, [f"{ORIGIN}/sitemap.xml"])

    def test_an_unreadable_live_sitemap_saves_an_empty_file_and_says_so(self):
        def fetch(url):
            raise OSError("no route")

        with tempfile.TemporaryDirectory() as d:
            before = Path(d) / "before.xml"
            code, out, _ = run_main("snapshot", str(before), fetch=fetch)
            self.assertEqual((code, before.read_bytes()), (0, b""))
        self.assertIn("could not read the live sitemap (no route); every page will count as changed", out)


class Submit(unittest.TestCase):
    def submit(self, old, new, **kwargs):
        with tempfile.TemporaryDirectory() as d:
            before = Path(d) / "before.xml"
            if old is not None:
                before.write_bytes(old)
            return run_main("submit", str(before), fetch=lambda url: new, **kwargs)

    def test_nothing_changed_sends_nothing(self):
        page = sitemap((f"{ORIGIN}/a/", "2026-01-01"))
        code, out, sent = self.submit(page, page)
        self.assertEqual((code, sent), (0, []))
        self.assertEqual(out, "IndexNow: no page changed, nothing submitted\n")

    def test_a_changed_page_is_posted_as_json_with_the_key(self):
        old = sitemap((f"{ORIGIN}/a/", "2026-01-01"), (f"{ORIGIN}/b/", "2026-01-01"))
        new = sitemap((f"{ORIGIN}/a/", "2026-01-01"), (f"{ORIGIN}/b/", "2026-02-02"))
        code, out, sent = self.submit(old, new)
        self.assertEqual(code, 0)
        self.assertEqual(len(sent), 1)
        req, timeout = sent[0]
        self.assertEqual(timeout, 30)
        self.assertEqual(req.full_url, indexnow.ENDPOINT)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Content-type"), "application/json; charset=utf-8")
        body = json.loads(req.data)
        self.assertEqual(body["key"], TEST_KEY)
        self.assertEqual(body["urlList"], [f"{ORIGIN}/b/"])
        self.assertEqual(body["keyLocation"], f"{ORIGIN}/indexnow.txt")
        self.assertIn("IndexNow: submitted 1 URL(s), HTTP 200\n", out)
        self.assertIn(f"  {ORIGIN}/b/\n", out)

    def test_a_missing_snapshot_submits_every_page(self):
        new = sitemap((f"{ORIGIN}/a/", "x"), (f"{ORIGIN}/b/", "y"))
        _, out, sent = self.submit(None, new)
        self.assertEqual(json.loads(sent[0][0].data)["urlList"], [f"{ORIGIN}/a/", f"{ORIGIN}/b/"])
        self.assertIn("submitted 2 URL(s)", out)

    def test_the_reported_status_is_the_servers(self):
        new = sitemap((f"{ORIGIN}/a/", "x"))
        _, out, _ = self.submit(b"", new, urlopen=lambda req: Response(202))
        self.assertIn("HTTP 202", out)

    def test_a_failed_post_raises_so_the_step_fails_not_the_deploy(self):
        def refuse(req):
            raise OSError("refused")

        with self.assertRaises(OSError):
            self.submit(b"", sitemap((f"{ORIGIN}/a/", "x")), urlopen=refuse)


class Fetch(unittest.TestCase):
    def test_it_reads_the_url_with_a_timeout(self):
        sent = []

        def fake_urlopen(url, timeout=None):
            sent.append((url, timeout))
            return io.BytesIO(b"body")

        with mock.patch.object(indexnow.urllib.request, "urlopen", fake_urlopen):
            self.assertEqual(indexnow.fetch("https://example.test/x"), b"body")
        self.assertEqual(sent, [("https://example.test/x", 30)])


if __name__ == "__main__":
    unittest.main()
