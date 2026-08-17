"""Unit tests: DeepSeek balance provider + account-aware provider building."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.cache import TTLCache
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.monitor import Monitor
from usage_monitor.providers import build_providers, provider_info
from usage_monitor.providers.deepseek import DeepSeekProvider

BALANCE_SAMPLE = {
    "is_available": True,
    "balance_infos": [
        {"currency": "CNY", "total_balance": "110.00",
         "granted_balance": "10.00", "topped_up_balance": "100.00"},
    ],
}


def _fresh(provider: DeepSeekProvider) -> DeepSeekProvider:
    provider._cache = TTLCache(None)  # noqa: SLF001
    provider._limiter = type(provider._limiter)()  # noqa: SLF001
    return provider


class DeepSeekProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = _fresh(DeepSeekProvider())
        self._cred = patch.object(self.provider, "get_credential",
                                  return_value="sk-ds-test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    def test_parse_balance(self):
        with patch("usage_monitor.providers.deepseek.http_get_json",
                   return_value=BALANCE_SAMPLE):
            records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual(r.provider, "deepseek")
        self.assertEqual(r.resource, "balance")
        self.assertEqual(r.remaining, 110.0)
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.meta["currency"], "CNY")
        self.assertEqual(r.meta["granted_balance"], 10.0)
        self.assertEqual(r.meta["topped_up_balance"], 100.0)
        self.assertIsNone(r.percentage, "a balance has no percentage")

    def test_missing_credential(self):
        with patch.object(self.provider, "get_credential", return_value=None):
            with self.assertRaises(Exception):
                self.provider.fetch()

    @patch("usage_monitor.providers.deepseek.http_get_json",
           side_effect=Exception("boom"))
    def test_network_error_becomes_failure(self, _get):
        result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("boom", result.error)

    def test_auth_error_message(self):
        from usage_monitor.http import HttpError

        with patch("usage_monitor.providers.deepseek.http_get_json",
                   side_effect=HttpError(401, '{"error":"bad key"}',
                                         "https://api.deepseek.com/user/balance")):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("authentication failed", result.error)

    def test_malformed_response(self):
        with patch("usage_monitor.providers.deepseek.http_get_json",
                   return_value={"unexpected": True}):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)

    def test_record_carries_account(self):
        p = _fresh(DeepSeekProvider(account_id="work", account_name="Work"))
        with patch.object(p, "get_credential", return_value="sk-x"), \
                patch("usage_monitor.providers.deepseek.http_get_json",
                      return_value=BALANCE_SAMPLE):
            records = p.fetch()
        self.assertEqual(records[0].account_id, "work")
        self.assertEqual(records[0].account, "Work")


class BuildProvidersTest(unittest.TestCase):
    def test_default_accounts_legacy(self):
        providers = build_providers({})
        names = {p.name for p in providers}
        self.assertIn("opencode-go", names)
        self.assertIn("opencode-zen", names)
        self.assertNotIn("deepseek", names)  # opt-in provider

    def test_deepseek_opt_in_via_config(self):
        providers = build_providers({"providers": {
            "deepseek": {"enabled": True}}})
        names = [p.name for p in providers]
        self.assertIn("deepseek", names)

    def test_config_disables_provider(self):
        providers = build_providers({"providers": {
            "opencode-go": {"enabled": False}}})
        self.assertNotIn("opencode-go", [p.name for p in providers])

    def test_multiple_accounts_built_independently(self):
        accounts = [
            {"provider": "opencode-go", "id": "main", "name": "Main",
             "enabled": True},
            {"provider": "opencode-go", "id": "work", "name": "Work",
             "enabled": True},
            {"provider": "opencode-go", "id": "off", "name": "Off",
             "enabled": False},
        ]
        providers = build_providers({}, accounts)
        go = [p for p in providers if p.name == "opencode-go"]
        self.assertEqual([p.account_id for p in go], ["main", "work"])
        self.assertEqual(go[0].account_name, "Main")
        self.assertEqual(go[1].account_name, "Work")

    def test_account_failure_isolated(self):
        from usage_monitor.base import ProviderError

        accounts = [
            {"provider": "opencode-go", "id": "good", "name": "Good",
             "enabled": True},
            {"provider": "opencode-go", "id": "bad", "name": "Bad",
             "enabled": True},
        ]
        providers = build_providers({}, accounts)
        for p in providers:
            p._cache = TTLCache(None)  # noqa: SLF001
            p._limiter = type(p._limiter)()  # noqa: SLF001
        bad = providers[1]
        bad.fetch = lambda: (_ for _ in ()).throw(  # noqa: E731
            ProviderError("auth failed"))
        good = providers[0]
        good.fetch = lambda: [UsageRecord(  # noqa: E731
            provider="opencode-go", account="Good", account_id="good",
            resource="5h", percentage=1.0)]
        records, failures = Monitor(providers).run()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].account_id, "good")
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].account_id, "bad")

    def test_provider_info_registry(self):
        info = provider_info()
        self.assertIn("opencode-go", info)
        self.assertIn("deepseek", info)
        self.assertIn("balance", dict(info["deepseek"]["resources"]))
        self.assertFalse(info["deepseek"]["default_enabled"])
        self.assertIn("5h", dict(info["opencode-go"]["threshold_defaults"]))


if __name__ == "__main__":
    unittest.main()
