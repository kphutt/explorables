#!/usr/bin/env python3
"""Smoke-test a running copy of explainables.kphutt.com: every page answers, every header is right.

The workflow runs it against the container on the CI runner, and against the Cloud Run
candidate revision before it gets any traffic.

    python scripts/smoke.py http://127.0.0.1:8080
    python scripts/smoke.py https://cand-abc123---explorables-xyz-uw.a.run.app
    python scripts/smoke.py http://127.0.0.1:8080 --local   # also checks each redirect, by Host header
    python scripts/smoke.py --edge                          # the live origin and each live old host

What it checks, against BASE:
  - the landing page and its stylesheet return 200;
  - indexnow.txt, the IndexNow key, returns 200;
  - robots.txt and sitemap.xml return 200, robots.txt names the sitemap, and every URL the
    sitemap lists returns 200 with no X-Robots-Tag, so it can be found in search;
  - every pages/<slug>/ is in the sitemap, the landing page links to it (href="/<slug>/"),
    and /<slug> redirects to exactly /<slug>/;
  - every README path is a 404: the READMEs are for the repository and never served. So is
    every file of an explainable's readable sources (pages/<slug>/src/);
  - a missing page returns 404 with pages/404.html, not the server's built-in page;
  - the feature switches in server/sws.toml took effect: the landing page has no ETag, and
    /health and /metrics are 404s;
  - HTML, CSS, JavaScript and SVG come back compressed when the browser asks for it;
  - every one of those responses carries exactly the headers of the catch-all rule in
    server/sws.toml, Cache-Control included. The expected values are read from that file,
    so the config is the one place they are written down;
  - POST, PUT, DELETE, PATCH and TRACE on / are 405, and OPTIONS is 204 with exactly
    "Allow: OPTIONS, HEAD, GET" (the server hard-codes that list, so an image that widens it
    fails here);
  - a folder with no index page (/assets/) is a 404, not a listing;
  - for each (old host, new origin) in REDIRECTS (scripts/build.py): with --local, a request to
    the server at BASE carrying the old host as Host, and with --edge, a request to the live old
    host itself, answers 301 with Location <new origin><same path and query>, for / and for a
    page with a query string. The 301 must carry the catch-all rule's
    Strict-Transport-Security, which the rule's scope = "all" sends on it. --edge also needs
    the old host's certificate to be valid for more than 14 days. With REDIRECTS empty none of
    this checks anything.

Standard library only.
"""

from __future__ import annotations

import re
import socket
import ssl
import sys
import time
import tomllib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build import ORIGIN, REDIRECTS, SHARED, SOURCES  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "server" / "sws.toml"
SOURCE = REPO / "pages"

USER_AGENT = "explorables-smoke"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D102 -- see a redirect, don't follow it
        return None


OPENER = urllib.request.build_opener(NoRedirect)

# Statuses worth waiting out on a fresh URL: a candidate's tagged hostname can answer 404
# or 5xx from Google's front end for a few seconds after it is created, and a cold
# instance can answer 5xx while it starts.
TRANSIENT = {404, 429, 500, 502, 503, 504}


def fetch(url: str, attempts: int = 1):
    """GET without following redirects. Returns (status, headers, body).

    With attempts > 1, connection errors and TRANSIENT statuses are retried, three seconds
    apart, and the last answer is returned.
    """
    last = None
    for attempt in range(attempts):
        try:
            with OPENER.open(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=20) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            last = (e.code, e.headers, e.read())
            if e.code not in TRANSIENT or attempt == attempts - 1:
                return last
        except (urllib.error.URLError, OSError) as e:
            last = e
        time.sleep(3)
    if isinstance(last, tuple):
        return last
    raise SystemExit(f"FAIL: {url} did not answer after {attempts} attempt(s): {last}")


HSTS = "Strict-Transport-Security"


def expected_headers() -> dict:
    config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    for rule in config["advanced"]["headers"]:
        if rule["source"] == "**":
            return dict(rule["headers"])
    sys.exit(f"FAIL: no catch-all '**' header rule in {CONFIG}")


# The server compresses every text type (svg counts, by its +xml suffix) but not woff2, and
# skips bodies under 200 bytes (static-web-server 3.0.0-beta.5, src/compression.rs
# and src/exts/mime.rs). So these are the files to check, and the size below which a file is not.
COMPRESSED_SUFFIXES = (".html", ".css", ".js", ".svg")
MIN_COMPRESS_SIZE = 200


def served(path: Path) -> bool:
    """True for a file under pages/ the build copies: not a README, a dot-file or a source."""
    parts = path.relative_to(SOURCE).parts
    return (path.is_file() and path.name.lower() != "readme.md"
            and not any(part.startswith(".") for part in parts)
            and not (len(parts) > 2 and parts[1] == SOURCES))


def compressed_paths() -> list[str]:
    """URL paths of every file the server should compress, read from pages/."""
    return sorted("/" + p.relative_to(SOURCE).as_posix() for p in SOURCE.rglob("*")
                  if served(p) and p.suffix in COMPRESSED_SUFFIXES and p.stat().st_size >= MIN_COMPRESS_SIZE)


def source_paths() -> list[str]:
    """URL paths of every readable source file, none of which may be served."""
    return sorted("/" + p.relative_to(SOURCE).as_posix() for p in SOURCE.glob(f"*/{SOURCES}/**/*") if p.is_file())


def content_encoding(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "br, gzip"})
    with urllib.request.urlopen(request, timeout=20) as r:
        return r.headers.get("Content-Encoding") or ""


def slugs() -> list[str]:
    return sorted(p.name for p in SOURCE.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name != SHARED)


def unlinked(landing: str, found: list[str]) -> list[str]:
    """The slugs the landing page has no link to, by an href of exactly /<slug>/."""
    hrefs = set(re.findall(r"""href=["']([^"']*)["']""", landing))
    return [slug for slug in found if f"/{slug}/" not in hrefs]


def landing_images(landing: str) -> list[str]:
    """Every same-origin image the landing page names, in <img src> and in <source srcset>."""
    urls = re.findall(r"""<img\b[^>]*\ssrc\s*=\s*["']([^"']+)["']""", landing, re.I)
    for srcset in re.findall(r"""<source\b[^>]*\ssrcset\s*=\s*["']([^"']+)["']""", landing, re.I):
        urls += [c.split()[0] for c in srcset.split(",") if c.strip()]
    return sorted({u for u in urls if u.startswith("/")})


ALLOW = "OPTIONS, HEAD, GET"
REFUSED_METHODS = ("POST", "PUT", "DELETE", "PATCH", "TRACE")
CERT_DAYS = 14


def request(method: str, url: str, host: str | None = None):
    """One request with the given method, redirects not followed. Returns (status, headers).

    host, if given, is sent as the Host header, so a local server can be asked as an old name.
    """
    headers = {"User-Agent": USER_AGENT}
    if host:
        headers["Host"] = host
    try:
        with OPENER.open(urllib.request.Request(url, method=method, headers=headers), timeout=20) as r:
            return r.status, r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.headers
    except (urllib.error.URLError, OSError) as e:
        raise SystemExit(f"FAIL: {method} {url} did not answer: {e}")


def method_problems(base: str) -> list[str]:
    problems = []
    for method in REFUSED_METHODS:
        got, _ = request(method, base + "/")
        if got != 405:
            problems.append(f"{method} /: status {got}, expected 405")
    got, headers = request("OPTIONS", base + "/")
    if got != 204:
        problems.append(f"OPTIONS /: status {got}, expected 204")
    if headers.get("Allow") != ALLOW:
        problems.append(f"OPTIONS /: Allow is {headers.get('Allow')!r}, expected {ALLOW!r}")
    return problems


def redirect_probes(slug: str | None) -> list[str]:
    """Paths to ask an old host for: the landing page, and a page with a query string."""
    return ["/"] + ([f"/{slug}/?x=1"] if slug else [])


def redirect_problems(base: str, host: str, origin: str, slug: str | None, local: bool) -> list[str]:
    """Each probe path answers 301 to the same path and query on origin.

    local: ask the server at base, with host as the Host header. Otherwise ask https://host.
    The 301 must also carry the catch-all rule's Strict-Transport-Security value, read from
    server/sws.toml: the rule's scope = "all" sends it on a redirect.
    """
    problems = []
    hsts = expected_headers()[HSTS]
    for path in redirect_probes(slug):
        url = base + path if local else f"https://{host}{path}"
        got, headers = request("GET", url, host if local else None)
        want = origin + path
        if got != 301 or headers.get("Location") != want:
            problems.append(f"{host}{path}: status {got} Location {headers.get('Location')!r}, expected 301 to {want}")
        if got == 301 and headers.get(HSTS) != hsts:
            problems.append(f"{host}{path}: {HSTS} is {headers.get(HSTS)!r} on the 301, expected {hsts!r}")
    return problems


def cert_days_left(host: str) -> float:
    """Days until the certificate the server presents for host expires. Raises if it does not verify."""
    with socket.create_connection((host, 443), timeout=20) as sock:
        with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls:
            return (ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"]) - time.time()) / 86400


def cert_problems(hosts: list[str], days_left=cert_days_left) -> list[str]:
    """Each host's certificate verifies and has more than CERT_DAYS days left."""
    problems = []
    for host in hosts:
        try:
            left = days_left(host)
        except (OSError, ssl.SSLError, KeyError) as e:
            problems.append(f"{host}: certificate could not be verified: {e}")
            continue
        if left <= CERT_DAYS:
            problems.append(f"{host}: certificate expires in {left:.1f} days, expected more than {CERT_DAYS}")
    return problems


def main() -> int:
    args = sys.argv[1:]
    local = "--local" in args
    edge = "--edge" in args
    args = [a for a in args if a not in ("--local", "--edge")]
    if (edge and (args or local)) or (not edge and len(args) != 1):
        sys.exit(__doc__)
    base = ORIGIN if edge else args[0].rstrip("/")
    want = expected_headers()
    failures = []

    def check(path, status=200, content_type=None, attempts=1):
        got, headers, body = fetch(base + path, attempts)
        if got != status:
            failures.append(f"{path}: status {got}, expected {status}")
        if headers.get("X-Robots-Tag") is not None:
            failures.append(f"{path}: X-Robots-Tag {headers.get('X-Robots-Tag')!r}, expected none")
        for name, value in want.items():
            if headers.get(name) != value:
                failures.append(f"{path}: {name} is {headers.get(name)!r}, expected {value!r}")
        if content_type and not (headers.get("Content-Type") or "").startswith(content_type):
            failures.append(f"{path}: Content-Type {headers.get('Content-Type')!r}, expected {content_type}")
        return headers, body

    # A cold instance or a tagged URL still being set up gets about thirty seconds.
    home_headers, home = check("/", content_type="text/html", attempts=10)
    # Proof that the feature switches in the config took effect, not just that the file says
    # so: a renamed key is only warned about, and the server falls back to its default.
    if "ETag" in home_headers:
        failures.append("/: has an ETag header, so etag = false did not take effect")
    check("/health", status=404, content_type="text/html")
    check("/metrics", status=404, content_type="text/html")
    check("/index.css", content_type="text/css")
    check("/README.md", status=404, content_type="text/html")

    check("/indexnow.txt", content_type="text/plain")
    _, robots = check("/robots.txt", content_type="text/plain")
    if f"Sitemap: {ORIGIN}/sitemap.xml" not in robots.decode("utf-8", "replace").splitlines():
        failures.append(f"/robots.txt has no 'Sitemap: {ORIGIN}/sitemap.xml' line")
    _, sitemap = check("/sitemap.xml", content_type="application/xml")
    try:
        locs = [(e.text or "").strip() for e in ET.fromstring(sitemap).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    except ET.ParseError as e:
        locs = []
        failures.append(f"/sitemap.xml is not valid XML: {e}")
    paths = []
    for loc in locs:
        if not loc.startswith(ORIGIN + "/"):
            failures.append(f"sitemap lists {loc}, which is not under {ORIGIN}")
            continue
        paths.append(loc[len(ORIGIN):])
        check(paths[-1], content_type="text/html")
    if "/" not in paths:
        failures.append("sitemap does not list the landing page")

    found = slugs()
    for image in landing_images(home.decode("utf-8", "replace")):
        check(image, content_type="image/")
    for slug in unlinked(home.decode("utf-8", "replace"), found):
        failures.append(f"/: the landing page has no link to /{slug}/")
    for slug in found:
        if f"/{slug}/" not in paths:
            failures.append(f"sitemap does not list /{slug}/")
        check(f"/{slug}/README.md", status=404, content_type="text/html")
        got, headers, _ = fetch(f"{base}/{slug}")
        location = headers.get("Location", "")
        if got not in (301, 308) or location != f"/{slug}/":
            failures.append(f"/{slug}: status {got} Location {location!r}, expected a redirect to exactly /{slug}/")

    # No index page, no listing: directory-listing = false answers a folder with a 404.
    check(f"/{SHARED}/", status=404, content_type="text/html")
    failures.extend(method_problems(base))

    if local or edge:
        for host, origin in REDIRECTS:
            failures.extend(redirect_problems(base, host, origin, found[0] if found else None, local))
    if edge:
        failures.extend(cert_problems([host for host, _ in REDIRECTS]))

    hidden_sources = source_paths()
    for path in hidden_sources:
        check(path, status=404, content_type="text/html")

    # pages/404.html, not the server's built-in page: its title, stylesheet and noindex, and
    # none of the inline <style> only the built-in page has.
    _, body = check("/this-page-does-not-exist/", status=404, content_type="text/html")
    text = body.decode("utf-8", "replace")
    if ("<title>Not found</title>" not in text or 'href="/index.css"' not in text
            or '<meta name="robots" content="noindex">' not in text or re.search(r"<style", text, re.I)):
        failures.append("404 response is not pages/404.html (no title, stylesheet or noindex, or an inline <style>)")

    squeezed = compressed_paths()
    for path in squeezed:
        encoding = content_encoding(base + path)
        if encoding not in ("br", "gzip", "zstd", "deflate"):
            failures.append(f"{path}: not compressed (Content-Encoding {encoding!r}) though br and gzip were offered")

    if failures:
        print(f"Smoke test FAILED against {base} ({len(failures)} problem(s)):")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"Smoke test passed against {base}: landing page, stylesheet, robots.txt, sitemap.xml")
    print(f"and its {len(paths)} URL(s), {len(found)} explainable(s) linked from the landing page, README paths, {len(hidden_sources)} source")
    print(f"path(s) not served, the 404 page and compression of {len(squeezed)} html, css, js and svg")
    print("file(s), all with every header from server/sws.toml and no X-Robots-Tag; the refused methods, OPTIONS,")
    print(f"the folder with no index page, and {len(REDIRECTS) if local or edge else 0} redirect(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
