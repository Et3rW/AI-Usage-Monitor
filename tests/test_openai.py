"""Unit tests: OpenAI platform balance provider (session-key dashboard API)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.cache import TTLCache
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.providers.openai import OpenAIProvider

BALANCE_SAMPLE = {
    "object": "credit_summary",
    "total_granted": 18.0,
    "total_used": 0.6284545,
    "total_available": 17.3715455,
    "grants": {"object": "list", "data": []},
}


def _fresh(provider: OpenAIProvider) -> OpenAIProvider:
    provider._cache = TTLCache(None)  # noqa: SLF001
    provider._limiter = type(provider._limiter)()  # noqa: SLF001
    return provider


class OpenAIProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = _fresh(OpenAIProvider())
        self._cred = patch.object(self.provider, "get_credential",
                                  return_value="sess-test-token")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    def test_parse_balance(self):
        with patch("usage_monitor.providers.openai.http_get_json",
                   return_value=BALANCE_SAMPLE):
            records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual(r.provider, "openai")
        self.assertEqual(r.resource, "balance")
        self.assertEqual(r.remaining, 17.3715455)
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.meta["currency"], "USD")
        self.assertEqual(r.meta["total_granted"], 18.0)
        self.assertEqual(r.meta["total_used"], 0.6284545)
        self.assertIsNone(r.percentage, "a balance has no percentage")

    def test_missing_available_is_unavailable(self):
        with patch("usage_monitor.providers.openai.http_get_json",
                   return_value={"object": "credit_summary"}):
            records = self.provider.fetch()
        self.assertEqual(records[0].status, "unavailable")
        self.assertIn("total_available", records[0].error or "")

    def test_missing_credential_is_failure(self):
        self._cred.stop()
        with patch.object(self.provider, "get_credential", return_value=None):
            with self.assertRaises(Exception) as ctx:
                self.provider.fetch()
        self.assertIn("missing credential", str(ctx.exception))

    def test_401_describes_session_expiry(self):
        from usage_monitor.http import HttpError
        from usage_monitor.providers.openai import _describe_http_error
        msg = _describe_http_error(HttpError(401, "unauthorized", "url"))
        self.assertIn("session key", msg)

    def test_403_describes_secret_key_rejection(self):
        from usage_monitor.http import HttpError
        from usage_monitor.providers.openai import _describe_http_error
        msg = _describe_http_error(HttpError(403, "forbidden", "url"))
        self.assertIn("session key", msg)

    def test_registered_and_meta(self):
        from usage_monitor.providers import provider_info
        info = provider_info()
        self.assertIn("openai", info)
        self.assertEqual(info["openai"]["name"], "OpenAI")
        self.assertEqual(info["openai"]["resources"],
                         [("balance", "money")])
        self.assertFalse(info["openai"]["default_enabled"])
if __name__ == "__main__":
    unittest.main()
