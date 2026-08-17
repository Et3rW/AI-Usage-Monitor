"""Unit tests: OpenCode Go provider parsing and error handling."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from usage_monitor.http import HttpError
from usage_monitor.models import ProviderFailure
from usage_monitor.providers.opencode_go import (
    OpenCodeGoProvider,
    _parse_resets_at,
)

SAMPLE = {
    "usage": {
        "rolling": {"status": "ok", "percent": 2,
                    "resetsAt": "2026-08-15T14:34:51.096Z"},
        "weekly": {"status": "ok", "percent": 0,
                   "resetsAt": "2026-08-17T00:00:00.096Z"},
        "monthly": {"status": "ok", "percent": 0,
                    "resetsAt": "2026-09-15T09:23:28.096Z"},
    }
}


class GoProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = OpenCodeGoProvider()
        self.provider._cache = type(self.provider._cache)(None)  # noqa: SLF001
        self._cred = patch.object(self.provider, "get_credential", return_value="sk-test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    @patch("usage_monitor.providers.opencode_go.http_get_json")
    def test_parse_sample(self, http_get_json):
        http_get_json.return_value = SAMPLE
        records = self.provider.fetch()
        self.assertEqual([r.resource for r in records], ["5h", "weekly", "monthly"])
        r5h = records[0]
        self.assertEqual(r5h.provider, "opencode-go")
        self.assertEqual(r5h.used, 2.0)
        self.assertEqual(r5h.limit, 100.0)
        self.assertEqual(r5h.remaining, 98.0)
        self.assertEqual(r5h.percentage, 2.0)
        self.assertEqual(r5h.status, "ok")
        self.assertEqual(
            r5h.reset_at, datetime(2026, 8, 15, 14, 34, 51, 96000, tzinfo=timezone.utc)
        )
        self.assertEqual(r5h.meta["official_status"], "ok")
        url = http_get_json.call_args[0][0]
        self.assertEqual(url, "https://opencode.ai/zen/go/v1/usage")
        auth = http_get_json.call_args.kwargs["headers"]["Authorization"]
        self.assertEqual(auth, "Bearer sk-test")

    @patch("usage_monitor.providers.opencode_go.http_get_json")
    def test_missing_window_becomes_unavailable(self, http_get_json):
        http_get_json.return_value = {"usage": {"rolling": {"status": "ok", "percent": 1}}}
        records = self.provider.fetch()
        self.assertEqual(records[0].status, "ok")
        self.assertEqual(records[1].status, "unavailable")
        self.assertIn("weekly", records[1].error)

    @patch("usage_monitor.providers.opencode_go.http_get_json")
    def test_401_becomes_provider_error(self, http_get_json):
        http_get_json.side_effect = HttpError(401, '{"error":"bad key"}', "u")
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("authentication failed", str(cm.exception))

    @patch("usage_monitor.providers.opencode_go.http_get_json")
    def test_non_json_response(self, http_get_json):
        http_get_json.return_value = "<html>404</html>"
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("unexpected response", str(cm.exception))

    def test_missing_credential(self):
        with patch.object(self.provider, "get_credential", return_value=None):
            with self.assertRaises(Exception) as cm:
                self.provider.fetch()
        self.assertIn("missing credential", str(cm.exception))

    def test_run_wraps_failure(self):
        with patch.object(self.provider, "fetch", side_effect=RuntimeError("boom")):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("boom", result.error)

    def test_parse_resets_at(self):
        self.assertEqual(
            _parse_resets_at("2026-08-15T14:34:51.096Z"),
            datetime(2026, 8, 15, 14, 34, 51, 96000, tzinfo=timezone.utc),
        )
        self.assertIsNone(_parse_resets_at("garbage"))
        self.assertIsNone(_parse_resets_at(""))


if __name__ == "__main__":
    unittest.main()
