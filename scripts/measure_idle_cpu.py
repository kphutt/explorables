#!/usr/bin/env python3
"""Measure what an idle page costs a browser: renderer main-thread time and frames drawn.

Optional, and not part of the gate. It is how the landing-card animations were judged cheap
to leave open (see pages/assets/README.md). It needs a Chrome or Chromium on the machine and
nothing else: it drives the browser over the DevTools protocol with the standard library
alone (no Playwright, no pip packages).

    python scripts/measure_idle_cpu.py URL [--seconds 30] [--settle 3] [--chrome PATH]

It opens URL in a headless browser, waits for the page to settle, then reports over the idle
window, as JSON: TaskDuration (main-thread milliseconds), Paint, DrawFrame and Composite
(event counts) and vis (page visibility and scroll position). Compare runs on the same
machine only; absolute numbers vary with the hardware.

The browser is found from --chrome, the CHROME environment variable, or a standard install
location.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import struct
import select
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORT = 9333  # the debugging port of the throwaway browser
CANDIDATES = [
    "chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def find_chrome(given: str | None) -> str:
    for c in [given, os.environ.get("CHROME"), *CANDIDATES]:
        if c and (Path(c).is_file() or shutil.which(c)):
            return c
    raise SystemExit("no Chrome or Chromium found: pass --chrome PATH or set CHROME")


class WebSocket:
    """Just enough of a WebSocket client to talk to the DevTools protocol."""

    def __init__(self, url: str):
        hostport, path = url.removeprefix("ws://").split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
             f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode()
        )
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.buf = buf.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0
        self.events: list[dict] = []

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise EOFError
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def _send(self, obj: dict) -> None:
        data = json.dumps(obj).encode()
        n = len(data)
        head = bytes([0x81])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self) -> dict:
        msg = b""
        while True:
            b1, b2 = self._take(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._take(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._take(8))[0]
            msg += self._take(n)
            if b1 & 0x80:
                return json.loads(msg)

    def wait_for(self, method: str, timeout: float) -> bool:
        """Wait up to `timeout` seconds for an event, including one that arrived during a call."""
        end = time.time() + timeout
        while True:
            if any(e.get("method") == method for e in self.events):
                return True
            left = end - time.time()
            if left <= 0:
                return False
            if not self.buf and not select.select([self.sock], [], [], min(left, 0.5))[0]:
                continue
            self.events.append(self.recv())

    def call(self, method: str, **params):
        self.next_id += 1
        self._send({"id": self.next_id, "method": method, "params": params})
        while True:
            m = self.recv()
            if m.get("id") == self.next_id:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})
            self.events.append(m)


def metrics(ws: WebSocket) -> dict:
    return {m["name"]: m["value"] for m in ws.call("Performance.getMetrics")["metrics"]}


def measure(url: str, chrome: str, seconds: float, settle: float) -> dict:
    profile = tempfile.mkdtemp(prefix="idle-cpu-")
    proc = subprocess.Popen(
        [chrome, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
         "--no-first-run", "--no-default-browser-check", "--window-size=1280,900", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise SystemExit("the browser did not start")
        ws = WebSocket(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"])
        ws.call("Page.enable")
        ws.call("Performance.enable", timeDomain="threadTicks")
        ws.call("Page.navigate", url=url)
        ws.wait_for("Page.loadEventFired", 15)  # measure anyway if a page never finishes loading
        time.sleep(settle)
        vis = ws.call("Runtime.evaluate", expression="document.visibilityState+' '+scrollY")["result"]["value"]
        ws.call("Tracing.start", categories="devtools.timeline,disabled-by-default-devtools.timeline.frame",
                transferMode="ReportEvents")
        before = metrics(ws)
        time.sleep(seconds)
        after = metrics(ws)
        ws.call("Tracing.end")
        events = []
        while True:
            m = ws.recv() if not ws.events else ws.events.pop(0)
            if m.get("method") == "Tracing.dataCollected":
                events += m["params"]["value"]
            if m.get("method") == "Tracing.tracingComplete":
                break
        counts: dict[str, int] = {}
        for e in events:
            counts[e.get("name")] = counts.get(e.get("name"), 0) + 1
        return {
            "TaskDuration": round((after["TaskDuration"] - before["TaskDuration"]) * 1000, 1),
            "Paint": counts.get("Paint", 0),
            "DrawFrame": counts.get("DrawFrame", 0),
            "Composite": counts.get("CompositeLayers", 0) + counts.get("Commit", 0),
            "vis": vis,
        }
    finally:
        proc.kill()
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--seconds", type=float, default=30, help="length of the idle window")
    ap.add_argument("--settle", type=float, default=3, help="seconds to wait after load")
    ap.add_argument("--chrome", help="path to Chrome or Chromium")
    a = ap.parse_args()
    print(json.dumps({"url": a.url, **measure(a.url, find_chrome(a.chrome), a.seconds, a.settle)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
