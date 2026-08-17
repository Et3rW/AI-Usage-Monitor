"""Unit tests: Moonshot (Kimi) balance provider."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.cache import TTLCache
from usage_monitor.models import ProviderFailure
from usage_monitor.providers import provider_info
from usage_monitor.providers.moonshot import MoonshotProvider

BALANCE_SAMPLE = {
    "data": {
        "available_balance": 42.50,
        "voucher_balance": 2.50,
        "cash_balance": 40.00,
    }
}


def _fresh(provider: MoonshotProvider) -> MoonshotProvider:
    provider._cache = TTLCache(None)  # noqa: SLF001
    provider._limiter = type(provider._limiter)()  # noqa: SLF001
    return provider


class MoonshotProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = _fresh(MoonshotProvider())
        self._cred = patch.object(self.provider, "get_credential",
                                  return_value="sk-ms-test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    def test_parse_balance(self):
        with patch("usage_monitor.providers.moonshot.http_get_json",
                   return_value=BALANCE_SAMPLE):
            records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual(r.provider, "moonshot")
        self.assertEqual(r.resource, "balance")
        self.assertEqual(r.remaining, 42.50)
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.meta["currency"], "CNY")
        self.assertEqual(r.meta["voucher_balance"], 2.50)
        self.assertEqual(r.meta["cash_balance"], 40.0)
        self.assertIsNone(r.percentage, "a balance has no percentage")

    def test_missing_available_balance_is_unavailable(self):
        with patch("usage_monitor.providers.moonshot.http_get_json",
                   return_value={"data": {"cash_balance": 1.0}}):
            records = self.provider.fetch()
        self.assertEqual(records[0].status, "unavailable")
        self.assertIn("available_balance", records[0].error)

    def test_missing_credential(self):
        with patch.object(self.provider, "get_credential", return_value=None):
            with self.assertRaises(Exception):
                self.provider.fetch()

    @patch("usage_monitor.providers.moonshot.http_get_json",
           side_effect=Exception("boom"))
    def test_network_error_becomes_failure(self, _get):
        result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("boom", result.error)

    def test_auth_error_message(self):
        from usage_monitor.http import HttpError

        with patch("usage_monitor.providers.moonshot.http_get_json",
                   side_effect=HttpError(
                       401, '{"error":"invalid api key"}',
                       "https://api.moonshot.cn/v1/users/me/balance")):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("authentication failed", result.error)

    def test_malformed_response(self):
        with patch("usage_monitor.providers.moonshot.http_get_json",
                   return_value={"unexpected": True}):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)

    def test_record_carries_account(self):
        p = _fresh(MoonshotProvider(account_id="work", account_name="Work"))
        with patch.object(p, "get_credential", return_value="sk-x"), \
                patch("usage_monitor.providers.moonshot.http_get_json",
                      return_value=BALANCE_SAMPLE):
            records = p.fetch()
        self.assertEqual(records[0].account_id, "work")
        self.assertEqual(records[0].account, "Work")


class MoonshotRegistryTest(unittest.TestCase):
    def test_registered_with_opt_in_defaults(self):
        info = provider_info()
        self.assertIn("moonshot", info)
        self.assertFalse(info["moonshot"]["default_enabled"])
        self.assertEqual(dict(info["moonshot"]["resources"]),
                         {"balance": "money"})
        self.assertIn("balance", info["moonshot"]["threshold_defaults"])


if __name__ == "__main__":
    unittest.main()
