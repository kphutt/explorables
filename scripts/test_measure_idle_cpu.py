"""Tests for scripts/measure_idle_cpu.py: finding Chrome, the WebSocket client, and the measurement.

No browser is started: the WebSocket tests talk to a small server on the loopback interface, and
the measurement test replaces the browser, its debugging port and the clock.
"""

from __future__ import annotations

import contextlib
import io
import json
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure_idle_cpu as m  # noqa: E402


def frame(payload: bytes) -> bytes:
    """A final server-to-client text frame: unmasked, with the length encoded the way the protocol says."""
    n = len(payload)
    head = bytes([0x81])
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


class Server:
    """Accepts one connection, answers the upgrade request, then runs `script(conn, request)`."""

    def __init__(self, script, extra: bytes = b""):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.script, self.extra = script, extra
        self.request = b""
        self.result = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        conn, _ = self.listener.accept()
        with conn:
            buf = b""
            while b"\r\n\r\n" not in buf:
                buf += conn.recv(4096)
            self.request = buf
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n" + self.extra)
            self.result = self.script(conn)
        self.listener.close()

    def url(self):
        return f"ws://127.0.0.1:{self.port}/devtools/page/1"

    def read_frame(conn):
        """Read one client frame; return (first header byte, second header byte, decoded JSON)."""
        def take(n):
            data = b""
            while len(data) < n:
                chunk = conn.recv(n - len(data))
                if not chunk:
                    raise EOFError
                data += chunk
            return data
        b1, b2 = take(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", take(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", take(8))[0]
        mask = take(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(take(n)))
        return b1, b2, json.loads(body)


OPEN: list = []


def connect(script, extra=b""):
    server = Server(script, extra)
    ws = m.WebSocket(server.url())
    OPEN.append(ws.sock)
    return server, ws


class FindChrome(unittest.TestCase):
    def test_the_given_path_wins(self):
        with tempfile.NamedTemporaryFile() as f:
            self.assertEqual(m.find_chrome(f.name), f.name)

    def test_the_environment_is_used_when_nothing_is_given(self):
        with tempfile.NamedTemporaryFile() as f, mock.patch.dict("os.environ", {"CHROME": f.name}):
            self.assertEqual(m.find_chrome(None), f.name)

    def test_the_given_path_beats_the_environment(self):
        with tempfile.NamedTemporaryFile() as given, tempfile.NamedTemporaryFile() as env, \
                mock.patch.dict("os.environ", {"CHROME": env.name}):
            self.assertEqual(m.find_chrome(given.name), given.name)

    def test_a_name_on_the_path_is_found(self):
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(m.shutil, "which", side_effect=lambda c: "/x" if c == "chromium" else None):
            self.assertEqual(m.find_chrome(None), "chromium")

    def test_a_missing_browser_stops_with_a_message(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(m.shutil, "which", return_value=None), \
                mock.patch.object(Path, "is_file", return_value=False):
            with self.assertRaises(SystemExit) as caught:
                m.find_chrome("/no/such/chrome")
        self.assertIn("no Chrome or Chromium found", str(caught.exception))


class WebSocketClient(unittest.TestCase):
    def tearDown(self):
        while OPEN:
            OPEN.pop().close()

    def test_the_upgrade_request_names_the_path_and_version(self):
        server, ws = connect(lambda conn: None)
        server.thread.join(5)
        self.assertIn(b"GET /devtools/page/1 HTTP/1.1", server.request)
        self.assertIn(b"Upgrade: websocket", server.request)
        self.assertIn(b"Sec-WebSocket-Version: 13", server.request)

    def test_bytes_that_arrive_with_the_upgrade_reply_are_kept(self):
        server, ws = connect(lambda conn: None, extra=frame(b'{"a": 1}'))
        self.assertEqual(ws.recv(), {"a": 1})

    def test_each_length_encoding_is_sent_and_masked(self):
        # the lengths on either side of each boundary: 125/126 and 65535/65536 bytes of JSON
        for length, marker in ((10, 10), (125, 125), (126, 126), (65535, 126), (65536, 127)):
            with self.subTest(length=length):
                obj = {"k": "x" * (length - len(json.dumps({"k": ""})))}
                self.assertEqual(len(json.dumps(obj)), length)
                server, ws = connect(lambda conn: Server.read_frame(conn))
                ws._send(obj)
                server.thread.join(5)
                b1, b2, got = server.result
                self.assertEqual((b1, got), (0x81, obj))
                self.assertTrue(b2 & 0x80, "client frames must be masked")
                self.assertEqual(b2 & 0x7F, marker)

    def test_each_length_encoding_is_received(self):
        for length in (10, 125, 126, 65535, 65536):
            with self.subTest(length=length):
                obj = {"k": "y" * (length - len(json.dumps({"k": ""})))}
                server, ws = connect(lambda conn: conn.sendall(frame(json.dumps(obj).encode())))
                self.assertEqual(ws.recv(), obj)

    def test_a_message_split_across_frames_is_joined(self):
        whole = json.dumps({"k": "abcdef"}).encode()
        part1 = bytes([0x01, 5]) + whole[:5]  # text frame, not final
        part2 = bytes([0x80, len(whole) - 5]) + whole[5:]  # continuation, final
        server, ws = connect(lambda conn: conn.sendall(part1 + part2))
        self.assertEqual(ws.recv(), {"k": "abcdef"})

    def test_a_closed_connection_raises_eof(self):
        server, ws = connect(lambda conn: None)
        with self.assertRaises(EOFError):
            ws.recv()

    def test_call_returns_the_result_and_keeps_events_that_come_first(self):
        def script(conn):
            _, _, req = Server.read_frame(conn)
            conn.sendall(frame(b'{"method": "Page.loadEventFired"}'))
            conn.sendall(frame(json.dumps({"id": req["id"], "result": {"ok": True}}).encode()))
            return req
        server, ws = connect(script)
        self.assertEqual(ws.call("Page.enable", x=1), {"ok": True})
        server.thread.join(5)
        self.assertEqual(server.result, {"id": 1, "method": "Page.enable", "params": {"x": 1}})
        self.assertEqual(ws.events, [{"method": "Page.loadEventFired"}])

    def test_call_raises_on_a_protocol_error(self):
        def script(conn):
            _, _, req = Server.read_frame(conn)
            conn.sendall(frame(json.dumps({"id": req["id"], "error": {"message": "nope"}}).encode()))
        server, ws = connect(script)
        with self.assertRaises(RuntimeError) as caught:
            ws.call("Bad.method")
        self.assertIn("nope", str(caught.exception))

    def test_a_result_with_no_body_is_an_empty_dict(self):
        def script(conn):
            _, _, req = Server.read_frame(conn)
            conn.sendall(frame(json.dumps({"id": req["id"]}).encode()))
        server, ws = connect(script)
        self.assertEqual(ws.call("Tracing.end"), {})

    def test_wait_for_sees_an_event_that_arrived_during_a_call(self):
        server, ws = connect(lambda conn: None)
        ws.events.append({"method": "Page.loadEventFired"})
        self.assertTrue(ws.wait_for("Page.loadEventFired", 0))

    def test_wait_for_reads_the_wire_until_the_event_comes(self):
        # the server keeps the connection open, as a live browser does, so a client that
        # stopped reading the bytes it already holds would wait out the whole timeout
        release = threading.Event()

        def script(conn):
            conn.sendall(frame(b'{"method": "Other"}') + frame(b'{"method": "Wanted"}'))
            release.wait(10)
        server, ws = connect(script)
        try:
            self.assertTrue(ws.wait_for("Wanted", 1))
        finally:
            release.set()
        self.assertEqual([e["method"] for e in ws.events], ["Other", "Wanted"])

    def test_wait_for_gives_up_after_the_timeout(self):
        release = threading.Event()
        server, ws = connect(lambda conn: release.wait(5))
        self.assertFalse(ws.wait_for("Never", 0.2))
        release.set()


class Measure(unittest.TestCase):
    def fake_ws(self, tracing):
        """A WebSocket stand-in: Performance.getMetrics returns rising task time, then `tracing` events."""
        times = iter([1.0, 1.25])
        ws = mock.Mock()
        ws.events = []

        def call(method, **params):
            if method == "Performance.getMetrics":
                return {"metrics": [{"name": "TaskDuration", "value": next(times)}, {"name": "Other", "value": 9}]}
            if method == "Runtime.evaluate":
                return {"result": {"value": "visible 0"}}
            return {}
        ws.call.side_effect = call
        ws.recv.side_effect = tracing
        return ws

    def run_measure(self, ws, urlopen):
        proc = mock.Mock()
        with mock.patch.object(m.subprocess, "Popen", return_value=proc) as popen, \
                mock.patch.object(m.urllib.request, "urlopen", side_effect=urlopen) as opened, \
                mock.patch.object(m, "WebSocket", return_value=ws) as socket_class, \
                mock.patch.object(m.time, "sleep"):
            try:
                result = m.measure("http://x/", "chrome", 30, 3)
            finally:
                self.popen, self.socket_class, self.proc, self.urlopen_calls = popen, socket_class, proc, opened.call_count
        return result

    def test_it_reports_task_time_and_counts_the_trace_events(self):
        events = [
            {"method": "Tracing.dataCollected", "params": {"value": [{"name": "Paint"}, {"name": "Paint"}, {"name": "DrawFrame"}]}},
            {"method": "Tracing.dataCollected", "params": {"value": [{"name": "CompositeLayers"}, {"name": "Commit"}, {"name": "Commit"}, {"name": "Commit"}]}},
            {"method": "Tracing.tracingComplete", "params": {}},
        ]
        ws = self.fake_ws(events)
        tabs = [{"type": "background_page"}, {"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9333/devtools/page/1"}]
        result = self.run_measure(ws, lambda url: io.BytesIO(json.dumps(tabs).encode()))
        self.assertEqual(result, {"TaskDuration": 250.0, "Paint": 2, "DrawFrame": 1, "Composite": 4, "vis": "visible 0"})
        self.socket_class.assert_called_once_with("ws://127.0.0.1:9333/devtools/page/1")
        self.assertTrue(self.proc.kill.called, "the browser must always be stopped")
        command = self.popen.call_args[0][0]
        self.assertEqual(command[0], "chrome")
        self.assertIn(f"--remote-debugging-port={m.PORT}", command)
        ws.call.assert_any_call("Page.navigate", url="http://x/")

    def test_events_that_arrived_during_calls_are_used_first(self):
        ws = self.fake_ws([])
        ws.events = [{"method": "Tracing.dataCollected", "params": {"value": [{"name": "Paint"}]}},
                     {"method": "Tracing.tracingComplete"}]
        tabs = [{"type": "page", "webSocketDebuggerUrl": "ws://h:1/p"}]
        result = self.run_measure(ws, lambda url: io.BytesIO(json.dumps(tabs).encode()))
        self.assertEqual(result["Paint"], 1)
        ws.recv.assert_not_called()

    def test_a_browser_that_never_starts_stops_the_run_and_is_killed(self):
        ws = self.fake_ws([])
        def refuse(url):
            raise OSError("connection refused")
        with self.assertRaises(SystemExit) as caught:
            self.run_measure(ws, refuse)
        self.assertIn("did not start", str(caught.exception))
        self.assertEqual(self.urlopen_calls, 100)
        self.assertTrue(self.proc.kill.called)


class Main(unittest.TestCase):
    def run_main(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["measure_idle_cpu.py", *args]), \
                mock.patch.object(m, "find_chrome", return_value="chrome") as find, \
                mock.patch.object(m, "measure", return_value={"Paint": 1}) as measure, \
                contextlib.redirect_stdout(out):
            code = m.main()
        return code, out.getvalue(), find, measure

    def test_defaults_and_output(self):
        code, out, find, measure = self.run_main("http://x/")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"url": "http://x/", "Paint": 1})
        find.assert_called_once_with(None)
        measure.assert_called_once_with("http://x/", "chrome", 30, 3)

    def test_options_are_passed_through(self):
        _, _, find, measure = self.run_main("http://x/", "--seconds", "5", "--settle", "1", "--chrome", "/c")
        find.assert_called_once_with("/c")
        measure.assert_called_once_with("http://x/", "chrome", 5.0, 1.0)


if __name__ == "__main__":
    unittest.main()
