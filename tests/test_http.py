"""Unit tests: HTTP client (retry / backoff / timeout / error handling)."""

from __future__ import annotations

import http.server
import threading
import unittest
import urllib.error

from usage_monitor.http import HttpError, http_get_json, http_post_json


class _Handler(http.server.BaseHTTPRequestHandler):
    """Scripted handler: (status, body) per request index; counts requests."""

    plan: list[tuple[int, str]] = []
    seen: list[str] = []
    retry_after: str | None = None

    def log_message(self, *args):  # silence
        pass

    def _respond(self):
        _Handler.seen.append(self.path)
        idx = len(_Handler.seen) - 1
        status, body = _Handler.plan[min(idx, len(_Handler.plan) - 1)]
        if _Handler.retry_after and status in (429, 503):
            self.send_response(status)
            self.send_header("Retry-After", _Handler.retry_after)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(body.encode())
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        self._respond()

    def do_POST(self):
        # Read the request body before responding, otherwise the unread
        # payload can trip a TCP RST and make the test flaky.
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length:
            self.rfile.read(length)
        _Handler.seen.append(f"POST {self.path}")
        idx = len(_Handler.seen) - 1
        status, body = _Handler.plan[min(idx, len(_Handler.plan) - 1)]
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body.encode())


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _Handler.plan = []
        _Handler.seen = []
        _Handler.retry_after = None
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _url(self, path="/x"):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_get_json_ok(self):
        _Handler.plan = [(200, '{"ok": 1}')]
        _Handler.seen = []
        self.assertEqual(http_get_json(self._url(), max_retries=0), {"ok": 1})

    def test_retries_on_500_then_succeeds(self):
        _Handler.plan = [(500, "boom"), (200, '{"ok": 1}')]
        _Handler.seen = []
        self.assertEqual(
            http_get_json(self._url(), max_retries=3, backoff_base=0.01,
                          backoff_jitter=0),
            {"ok": 1},
        )
        self.assertEqual(len(_Handler.seen), 2)

    def test_429_retry_after(self):
        _Handler.plan = [(429, "slow down"), (200, '{"ok": 1}')]
        _Handler.retry_after = "0"
        _Handler.seen = []
        self.assertEqual(
            http_get_json(self._url(), max_retries=3, backoff_base=1,
                          backoff_jitter=0),
            {"ok": 1},
        )
        self.assertEqual(len(_Handler.seen), 2)

    def test_final_500_raises_http_error(self):
        _Handler.plan = [(500, "boom"), (500, "boom")]
        _Handler.seen = []
        with self.assertRaises(HttpError) as cm:
            http_get_json(self._url(), max_retries=1, backoff_base=0.01,
                          backoff_jitter=0)
        self.assertEqual(cm.exception.status, 500)

    def test_post_json_returns_401_body_for_caller(self):
        _Handler.plan = [(401, '{"type":"error","error":{"type":"AuthError","message":"Invalid API key."}}')]
        _Handler.seen = []
        status, body = http_post_json(
            self._url(), {"a": 1}, max_retries=0
        )
        self.assertEqual(status, 401)
        self.assertIsInstance(body, str)
        self.assertIn("AuthError", body)

    def test_post_json_ok(self):
        _Handler.plan = [(200, '{"choices": []}')]
        _Handler.seen = []
        status, body = http_post_json(self._url(), {"a": 1}, max_retries=0)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"choices": []})

    def test_invalid_json_raises_value_error(self):
        _Handler.plan = [(200, "<html>not json</html>")]
        _Handler.seen = []
        with self.assertRaises(ValueError):
            http_get_json(self._url(), max_retries=0)


if __name__ == "__main__":
    unittest.main()
