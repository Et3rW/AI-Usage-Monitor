"""Unit tests: OpenCode Zen balance provider."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.cache import TTLCache
from usage_monitor.providers.opencode_zen import OpenCodeZenProvider

CREDITS_ERROR_BODY = (
    '{"type":"error","error":{"type":"CreditsError","message":'
    '"Insufficient balance. Manage your billing here: '
    'https://opencode.ai/workspace/wrk_01KZZTQMC6HHBK9XNV5T70J1SM/billing"}}'
)
AUTH_ERROR_BODY = (
    '{"type":"error","error":{"type":"AuthError","message":"Invalid API key."}}'
)


class ZenProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = OpenCodeZenProvider()
        self.provider._cache = TTLCache(None)  # noqa: SLF001
        self.provider._probe_cache = TTLCache(3600.0)  # noqa: SLF001
        self._cred = patch.object(self.provider, "get_credential", return_value="sk-test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    @patch("usage_monitor.providers.opencode_zen.OpenCodeZenProvider._cheapest_model",
           return_value="gemini-3.6-flash")
    @patch("usage_monitor.providers.opencode_zen.http_post_json")
    def test_credits_error_means_insufficient(self, post, models):
        post.return_value = (401, CREDITS_ERROR_BODY)
        records = self.provider.fetch()
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual(r.provider, "opencode-zen")
        self.assertEqual(r.resource, "balance")
        self.assertEqual(r.status, "warning")
        self.assertEqual(r.meta["balance_state"], "insufficient")
        self.assertEqual(r.used, 0.0)
        self.assertIn("Insufficient balance", r.error)
        self.assertEqual(
            r.meta["billing_url"],
            "https://opencode.ai/workspace/wrk_01KZZTQMC6HHBK9XNV5T70J1SM/billing",
        )

    @patch("usage_monitor.providers.opencode_zen.OpenCodeZenProvider._cheapest_model",
           return_value="gemini-3.6-flash")
    @patch("usage_monitor.providers.opencode_zen.http_post_json")
    def test_auth_error(self, post, models):
        post.return_value = (401, AUTH_ERROR_BODY)
        records = self.provider.fetch()
        r = records[0]
        self.assertEqual(r.status, "error")
        self.assertIn("authentication failed", r.error)
        self.assertEqual(r.meta["balance_state"], "unknown")

    @patch("usage_monitor.providers.opencode_zen.OpenCodeZenProvider._cheapest_model",
           return_value="gemini-3.6-flash")
    @patch("usage_monitor.providers.opencode_zen.http_post_json")
    def test_success_means_positive(self, post, models):
        post.return_value = (200, {"choices": [{"message": {"content": "p"}}]})
        records = self.provider.fetch()
        r = records[0]
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.meta["balance_state"], "positive")
        self.assertIsNone(r.error)

    @patch("usage_monitor.providers.opencode_zen.OpenCodeZenProvider._cheapest_model",
           return_value="gemini-3.6-flash")
    @patch("usage_monitor.providers.opencode_zen.http_post_json")
    def test_probe_cached(self, post, models):
        post.return_value = (401, CREDITS_ERROR_BODY)
        self.provider.fetch()
        self.assertEqual(post.call_count, 1)
        self.provider.fetch()
        self.assertEqual(post.call_count, 1, "second fetch must hit the probe cache")

    def test_probe_disabled(self):
        self.provider._cfg = {"balance_probe": False}
        records = self.provider.fetch()
        self.assertEqual(records[0].status, "unavailable")
        self.assertIn("disabled", records[0].error)

    @patch("usage_monitor.providers.opencode_zen.http_get_json")
    def test_cheapest_model_pick(self, get_json):
        get_json.return_value = {
            "data": [
                {"id": "claude-opus-5"},
                {"id": "gemini-3.6-flash"},
                {"id": "gpt-5.6-mini"},
            ]
        }
        self.assertEqual(self.provider._cheapest_model("k"), "gpt-5.6-mini")

    def test_billing_url_extraction(self):
        self.assertEqual(
            OpenCodeZenProvider._extract_billing_url(
                "Insufficient balance. Manage your billing here: https://opencode.ai/workspace/x/billing"
            ),
            "https://opencode.ai/workspace/x/billing",
        )
        self.assertIsNone(OpenCodeZenProvider._extract_billing_url("no url here"))


if __name__ == "__main__":
    unittest.main()
