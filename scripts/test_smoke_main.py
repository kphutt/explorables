"""Tests for smoke.main: each check it makes against a running copy, one good and one bad answer.

The site is a dictionary of answers built from the real pages (the landing page, the 404 page,
the slugs and images on disk) and the real header rule in server/sws.toml, so the good case is
what a correct server returns. Each bad case changes one answer and expects main to name it.
The network is replaced: fetch, the compression probe and the method and redirect checks (which
test_smoke.py covers against a real local server).
"""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import smoke  # noqa: E402

BASE = "http://site.test"
ORIGIN = smoke.ORIGIN
PAGES = Path(__file__).resolve().parent.parent / "pages"
SLUGS = smoke.slugs()
HTML = {"Content-Type": "text/html"}


def answer(status, content_type, body=b"", **extra):
    headers = {**smoke.expected_headers(), "Content-Type": content_type, **extra}
    return status, headers, body


def make_site():
    """Every answer a correct server gives, by path."""
    home = (PAGES / "index.html").read_bytes()
    not_found = (PAGES / "404.html").read_bytes()
    locs = "".join(f"<url><loc>{ORIGIN}{p}</loc></url>" for p in ["/"] + [f"/{s}/" for s in SLUGS])
    sitemap = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>'.encode()
    site = {
        "/": answer(200, "text/html", home),
        "/index.css": answer(200, "text/css"),
        "/indexnow.txt": answer(200, "text/plain"),
        "/robots.txt": answer(200, "text/plain", f"User-agent: *\nSitemap: {ORIGIN}/sitemap.xml\n".encode()),
        "/sitemap.xml": answer(200, "application/xml", sitemap),
        "": answer(404, "text/html", not_found),  # anything else
    }
    for slug in SLUGS:
        site[f"/{slug}/"] = answer(200, "text/html", b"<html></html>")
    for image in smoke.landing_images(home.decode()):
        site[image] = answer(200, "image/svg+xml")
    return site


class Main(unittest.TestCase):
    def run_main(self, site, *args, sources=(), compression="gzip", problems=None, slugs=None, methods=(), certs=()):
        """Run main against `site`; returns (exit, output). `problems` stands in for the method and redirect checks."""
        def fetch(url, attempts=1):
            path = url[len(BASE):] if url.startswith(BASE) else url[len(ORIGIN):]
            if path.strip("/") in SLUGS and not path.endswith("/"):
                return (slugs or {}).get(path, (301, {"Location": path + "/"}, b""))
            return site.get(path, site[""])
        out = io.StringIO()
        argv = ["smoke.py", *(args or (BASE,))]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(smoke, "fetch", side_effect=fetch), \
                mock.patch.object(smoke, "content_encoding", return_value=compression), \
                mock.patch.object(smoke, "method_problems", return_value=list(methods)), \
                mock.patch.object(smoke, "source_paths", return_value=list(sources)), \
                mock.patch.object(smoke, "redirect_problems", return_value=problems or []) as redirects, \
                mock.patch.object(smoke, "cert_problems", return_value=list(certs)) as certs, \
                contextlib.redirect_stdout(out):
            code = smoke.main()
        self.redirects, self.certs = redirects, certs
        return code, out.getvalue()

    def assert_fails(self, site, text, **kwargs):
        code, out = self.run_main(site, **kwargs)
        self.assertEqual(code, 1, out)
        self.assertIn(text, out)

    def test_a_correct_site_passes(self):
        code, out = self.run_main(make_site())
        self.assertEqual(code, 0, out)
        self.assertIn(f"Smoke test passed against {BASE}", out)
        self.assertIn(f"{len(SLUGS)} explainable(s) linked from the landing page", out)

    def test_a_trailing_slash_on_the_base_is_ignored(self):
        code, out = self.run_main(make_site(), BASE + "/")
        self.assertEqual(code, 0, out)

    def test_the_landing_page_must_be_200(self):
        site = make_site()
        site["/"] = answer(503, "text/html", site["/"][2])
        self.assert_fails(site, "/: status 503, expected 200")

    def test_an_etag_means_the_switch_did_not_take_effect(self):
        site = make_site()
        site["/"][1]["ETag"] = '"x"'
        self.assert_fails(site, "has an ETag header")

    def test_x_robots_tag_on_any_page_fails(self):
        site = make_site()
        site["/index.css"][1]["X-Robots-Tag"] = "noindex"
        self.assert_fails(site, "/index.css: X-Robots-Tag 'noindex', expected none")

    def test_a_changed_header_is_named(self):
        site = make_site()
        site["/index.css"][1]["X-Frame-Options"] = "SAMEORIGIN"
        self.assert_fails(site, "/index.css: X-Frame-Options is 'SAMEORIGIN'")

    def test_a_missing_header_is_named(self):
        site = make_site()
        del site["/indexnow.txt"][1]["Cache-Control"]
        self.assert_fails(site, "/indexnow.txt: Cache-Control is None")

    def test_a_wrong_content_type_is_named(self):
        site = make_site()
        site["/index.css"][1]["Content-Type"] = "text/plain"
        self.assert_fails(site, "/index.css: Content-Type 'text/plain', expected text/css")

    def test_health_metrics_and_the_root_readme_must_be_404(self):
        for path in ("/health", "/metrics", "/README.md"):
            with self.subTest(path=path):
                site = make_site()
                site[path] = answer(200, "text/html")
                self.assert_fails(site, f"{path}: status 200, expected 404")

    def test_robots_txt_must_name_the_sitemap(self):
        site = make_site()
        site["/robots.txt"] = answer(200, "text/plain", b"User-agent: *\n")
        self.assert_fails(site, f"/robots.txt has no 'Sitemap: {ORIGIN}/sitemap.xml' line")

    def test_a_sitemap_that_is_not_xml_is_named(self):
        site = make_site()
        site["/sitemap.xml"] = answer(200, "application/xml", b"<urlset>")
        self.assert_fails(site, "/sitemap.xml is not valid XML")

    def test_a_sitemap_url_off_the_origin_is_named(self):
        site = make_site()
        body = site["/sitemap.xml"][2].replace(ORIGIN.encode(), b"https://other.test", 1)
        site["/sitemap.xml"] = answer(200, "application/xml", body)
        self.assert_fails(site, "which is not under " + ORIGIN)

    def test_a_sitemap_without_the_landing_page_is_named(self):
        site = make_site()
        body = site["/sitemap.xml"][2].replace(f"<url><loc>{ORIGIN}/</loc></url>".encode(), b"")
        site["/sitemap.xml"] = answer(200, "application/xml", body)
        self.assert_fails(site, "sitemap does not list the landing page")

    def test_every_sitemap_url_is_fetched_and_must_be_200(self):
        site = make_site()
        site[f"/{SLUGS[0]}/"] = answer(500, "text/html")
        self.assert_fails(site, f"/{SLUGS[0]}/: status 500, expected 200")

    def test_an_explainable_missing_from_the_sitemap_is_named(self):
        site = make_site()
        body = site["/sitemap.xml"][2].replace(f"<url><loc>{ORIGIN}/{SLUGS[0]}/</loc></url>".encode(), b"")
        site["/sitemap.xml"] = answer(200, "application/xml", body)
        self.assert_fails(site, f"sitemap does not list /{SLUGS[0]}/")

    def test_an_explainable_the_landing_page_does_not_link_is_named(self):
        site = make_site()
        home = site["/"][2].replace(f'href="/{SLUGS[0]}/"'.encode(), b'href="/elsewhere/"')
        site["/"] = answer(200, "text/html", home)
        self.assert_fails(site, f"the landing page has no link to /{SLUGS[0]}/")

    def test_a_landing_image_that_is_missing_is_named(self):
        site = make_site()
        image = smoke.landing_images(site["/"][2].decode())[0]
        site[image] = answer(404, "text/html")
        self.assert_fails(site, f"{image}: status 404, expected 200")

    def test_a_readme_in_an_explainable_must_be_404(self):
        site = make_site()
        site[f"/{SLUGS[0]}/README.md"] = answer(200, "text/markdown")
        self.assert_fails(site, f"/{SLUGS[0]}/README.md: status 200, expected 404")

    def test_a_slug_without_a_slash_must_redirect_to_exactly_the_slash(self):
        a, b = SLUGS[:2]
        code, out = self.run_main(make_site(), slugs={f"/{a}": (302, {"Location": f"/{a}/"}, b""),
                                                      f"/{b}": (301, {"Location": "/elsewhere/"}, b"")})
        self.assertEqual(code, 1)
        self.assertIn(f"/{a}: status 302 Location '/{a}/', expected a redirect to exactly /{a}/", out)
        self.assertIn(f"/{b}: status 301 Location '/elsewhere/'", out)

    def test_the_shared_folder_must_not_be_listed(self):
        site = make_site()
        site[f"/{smoke.SHARED}/"] = answer(200, "text/html")
        self.assert_fails(site, f"/{smoke.SHARED}/: status 200, expected 404")

    def test_a_method_problem_is_a_failure(self):
        self.assert_fails(make_site(), "POST /: status 200, expected 405", methods=["POST /: status 200, expected 405"])

    def test_a_served_source_file_is_named(self):
        site = make_site()
        site["/x/src/a.js"] = answer(200, "text/javascript")
        self.assert_fails(site, "/x/src/a.js: status 200, expected 404", sources=["/x/src/a.js"])

    def test_a_hidden_source_file_that_is_404_passes(self):
        code, out = self.run_main(make_site(), sources=["/x/src/a.js"])
        self.assertEqual(code, 0, out)
        self.assertIn("1 source", out)

    def test_the_404_page_must_be_the_one_in_pages(self):
        real = (PAGES / "404.html").read_bytes()
        broken = {
            "title": real.replace(b"<title>Not found</title>", b"<title>x</title>"),
            "stylesheet": real.replace(b'href="/index.css"', b'href="/other.css"'),
            "noindex": real.replace(b'<meta name="robots" content="noindex">', b""),
            "inline style": real + b"<style>a{}</style>",
        }
        for name, body in broken.items():
            self.assertNotEqual(body, real, name)
            with self.subTest(name):
                site = make_site()
                site[""] = answer(404, "text/html", body)
                self.assert_fails(site, "404 response is not pages/404.html")

    def test_text_files_must_come_back_compressed(self):
        self.assert_fails(make_site(), "not compressed (Content-Encoding '')", compression="")

    def test_every_failure_is_listed_with_a_count(self):
        site = make_site()
        site["/index.css"] = answer(500, "text/css")
        site["/health"] = answer(200, "text/html")
        code, out = self.run_main(site)
        self.assertEqual(code, 1)
        self.assertIn(f"Smoke test FAILED against {BASE} (2 problem(s))", out)

    def test_local_checks_each_redirect_with_the_first_slug(self):
        code, out = self.run_main(make_site(), BASE, "--local")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.redirects.call_args_list,
                         [mock.call(BASE, host, origin, SLUGS[0], True) for host, origin in smoke.REDIRECTS])
        self.certs.assert_not_called()
        self.assertIn(f"{len(smoke.REDIRECTS)} redirect(s)", out)

    def test_without_local_the_redirects_are_not_checked(self):
        code, out = self.run_main(make_site())
        self.assertEqual(code, 0, out)
        self.redirects.assert_not_called()
        self.assertIn("0 redirect(s)", out)

    def test_a_redirect_problem_fails_the_run(self):
        code, out = self.run_main(make_site(), BASE, "--local", problems=["old host answered wrong"])
        self.assertEqual(code, 1)
        self.assertIn("old host answered wrong", out)

    def test_edge_uses_the_live_origin_and_checks_certificates(self):
        code, out = self.run_main(make_site(), "--edge")
        self.assertEqual(code, 0, out)
        self.assertIn(f"Smoke test passed against {ORIGIN}", out)
        self.redirects.assert_called()
        self.assertFalse(self.redirects.call_args[0][4], "edge asks the live host, not a Host header")
        self.certs.assert_called_once_with([host for host, _ in smoke.REDIRECTS])

    def test_a_certificate_problem_fails_the_run(self):
        code, out = self.run_main(make_site(), "--edge", certs=["old.test: certificate expires in 3.0 days"])
        self.assertEqual(code, 1)
        self.assertIn("old.test: certificate expires in 3.0 days", out)

    def test_the_arguments_are_checked(self):
        for args in ((), (BASE, "extra"), ("--edge", BASE), ("--edge", "--local")):
            with self.subTest(args=args), mock.patch.object(sys, "argv", ["smoke.py", *args]):
                with self.assertRaises(SystemExit) as caught:
                    smoke.main()
                self.assertIn("Smoke-test a running copy", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
