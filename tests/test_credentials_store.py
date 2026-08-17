"""Unit tests: local credential store + account-aware credential lookup.

Security contract:
- values written to the store never appear in logs or stdout;
- lookup precedence: env var > app store > legacy env vars (default account
  only) > legacy env files (default account only);
- non-default accounts cannot silently pick up the legacy default key.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from usage_monitor.base import Provider
from usage_monitor.credentials import (
    clear_cache,
    credentials_path,
    delete_credential,
    has_credential,
    lookup_credential_store,
    set_credential,
)


class _KeyProvider(Provider):
    name = "opencode-go"
    display_name = "OpenCode Go"
    env_keys = ("OPENCODE_GO_API_KEY",)

    def fetch(self):  # pragma: no cover - never called in these tests
        raise NotImplementedError


class CredentialStoreTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".env")
        os.close(fd)
        os.remove(self.path)
        self.patcher = patch("usage_monitor.credentials.credentials_path",
                             return_value=self.path)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(lambda: os.path.exists(self.path)
                        and os.remove(self.path))

    def test_set_get_delete(self):
        self.assertIsNone(lookup_credential_store("AUM_X_Y_KEY"))
        self.assertTrue(set_credential("AUM_X_Y_KEY", "sk-secret-1"))
        self.assertEqual(lookup_credential_store("AUM_X_Y_KEY"),
                         "sk-secret-1")
        self.assertTrue(has_credential("AUM_X_Y_KEY"))
        self.assertTrue(delete_credential("AUM_X_Y_KEY"))
        self.assertIsNone(lookup_credential_store("AUM_X_Y_KEY"))
        self.assertFalse(has_credential("AUM_X_Y_KEY"))

    def test_store_file_never_contains_other_keys(self):
        set_credential("AUM_A_B_KEY", "v1")
        with open(self.path, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("AUM_A_B_KEY=v1", content)
        self.assertNotIn("OPENCODE", content)


class AccountCredentialLookupTest(unittest.TestCase):
    def setUp(self):
        self.env_patcher = patch.dict(os.environ, {}, clear=False)
        self.env_patcher.start()
        self.addCleanup(self.env_patcher.stop)
        self.addCleanup(clear_cache)

    def _fresh(self, provider: Provider) -> Provider:
        from usage_monitor.cache import RateLimiter, TTLCache

        provider._cache = TTLCache(None)  # noqa: SLF001
        provider._limiter = RateLimiter()  # noqa: SLF001
        return provider

    def test_precedence_env_var_over_store(self):
        p = self._fresh(_KeyProvider())
        with patch("usage_monitor.base.os.environ",
                   {"AUM_OPENCODE_GO_MAIN_KEY": "from-env"}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value="from-store"):
            self.assertEqual(p.get_credential(), "from-env")

    def test_store_fallback(self):
        p = self._fresh(_KeyProvider())
        with patch("usage_monitor.base.os.environ", {}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value="from-store"):
            self.assertEqual(p.get_credential(), "from-store")

    def test_legacy_env_for_default_account(self):
        p = self._fresh(_KeyProvider())
        with patch("usage_monitor.base.os.environ",
                   {"OPENCODE_GO_API_KEY": "legacy-env"}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value=None), \
                patch("usage_monitor.credentials.lookup_env_file",
                      return_value=None):
            self.assertEqual(p.get_credential(), "legacy-env")

    def test_legacy_env_file_for_default_account(self):
        p = self._fresh(_KeyProvider())
        with patch("usage_monitor.base.os.environ", {}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value=None), \
                patch("usage_monitor.credentials.lookup_env_file",
                      return_value="legacy-file"):
            self.assertEqual(p.get_credential(), "legacy-file")

    def test_legacy_env_ignored_for_non_default_account(self):
        p = self._fresh(_KeyProvider(account_id="work",
                                     account_name="Work"))
        with patch("usage_monitor.base.os.environ",
                   {"OPENCODE_GO_API_KEY": "legacy-env"}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value=None), \
                patch("usage_monitor.credentials.lookup_env_file",
                      return_value="legacy-file"):
            self.assertIsNone(p.get_credential())

    def test_account_key_name(self):
        p = self._fresh(_KeyProvider(account_id="work-2"))
        self.assertEqual(p.credential_key(), "AUM_OPENCODE_GO_WORK_2_KEY")

    def test_missing_credential_is_none(self):
        p = self._fresh(_KeyProvider())
        with patch("usage_monitor.base.os.environ", {}), \
                patch("usage_monitor.credentials.lookup_credential_store",
                      return_value=None), \
                patch("usage_monitor.credentials.lookup_env_file",
                      return_value=None):
            self.assertIsNone(p.get_credential())

    def test_credentials_path_env_override(self):
        with patch.dict(os.environ, {"AUM_CREDENTIALS_FILE": "C:/x/y.env"}):
            self.assertEqual(credentials_path(), "C:/x/y.env")


if __name__ == "__main__":
    unittest.main()
