"""Unit tests: OpenRouter credits provider."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.cache import TTLCache
from usage_monitor.models import ProviderFailure
from usage_monitor.providers import provider_info
from usage_monitor.providers.openrouter import OpenRouterProvider

KEY_SAMPLE = {
    "data": {
        "label": "my key",
        "usage": 123.45,
        "limit": 1000.0,
        "is_free_tier": False,
        "rate_limit": {"requests": 1000, "interval": "10s"},
    }
}

FREE_TIER_SAMPLE = {
    "data": {
        "label": "free key",
        "usage": 1.23,
        "limit": None,
        "is_free_tier": True,
        "rate_limit": None,
    }
}


def _fresh(provider: OpenRouterProvider) -> OpenRouterProvider:
    provider._cache = TTLCache(None)  # noqa: SLF001
    provider._limiter = type(provider._limiter)()  # noqa: SLF001
    return provider


class OpenRouterProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = _fresh(OpenRouterProvider())
        self._cred = patch.object(self.provider, "get_credential",
                                  return_value="sk-or-test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    def test_parse_credits_window(self):
        with patch("usage_monitor.providers.openrouter.http_get_json",
                   return_value=KEY_SAMPLE):
            records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual(r.provider, "openrouter")
        self.assertEqual(r.resource, "credits")
        self.assertEqual(r.used, 123.45)
        self.assertEqual(r.limit, 1000.0)
        self.assertAlmostEqual(r.remaining, 876.55, places=2)
        self.assertAlmostEqual(r.percentage, 12.345, places=3)
        self.assertEqual(r.status, "ok")
        self.assertIsNone(r.error)

    def test_free_tier_no_limit_is_unavailable(self):
        with patch("usage_monitor.providers.openrouter.http_get_json",
                   return_value=FREE_TIER_SAMPLE):
            records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertIsNone(r.percentage)
        self.assertIsNone(r.limit)
        self.assertEqual(r.status, "unavailable")
        self.assertIn("free tier", r.error)
        self.assertTrue(r.meta["is_free_tier"])

    def test_missing_credential(self):
        with patch.object(self.provider, "get_credential", return_value=None):
            with self.assertRaises(Exception):
                self.provider.fetch()

    @patch("usage_monitor.providers.openrouter.http_get_json",
           side_effect=Exception("boom"))
    def test_network_error_becomes_failure(self, _get):
        result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("boom", result.error)

    def test_auth_error_message(self):
        from usage_monitor.http import HttpError

        with patch("usage_monitor.providers.openrouter.http_get_json",
                   side_effect=HttpError(
                       401, '{"error":{"message":"Invalid API key"}}',
                       "https://openrouter.ai/api/v1/auth/key")):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("authentication failed", result.error)

    def test_malformed_response(self):
        with patch("usage_monitor.providers.openrouter.http_get_json",
                   return_value={"unexpected": True}):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)

    def test_record_carries_account(self):
        p = _fresh(OpenRouterProvider(account_id="work", account_name="Work"))
        with patch.object(p, "get_credential", return_value="sk-x"), \
                patch("usage_monitor.providers.openrouter.http_get_json",
                      return_value=KEY_SAMPLE):
            records = p.fetch()
        self.assertEqual(records[0].account_id, "work")
        self.assertEqual(records[0].account, "Work")


class OpenRouterRegistryTest(unittest.TestCase):
    def test_registered_with_opt_in_defaults(self):
        info = provider_info()
        self.assertIn("openrouter", info)
        self.assertFalse(info["openrouter"]["default_enabled"])
        self.assertEqual(dict(info["openrouter"]["resources"]),
                         {"credits": "percent"})
        self.assertIn("credits", info["openrouter"]["threshold_defaults"])


if __name__ == "__main__":
    unittest.main()
