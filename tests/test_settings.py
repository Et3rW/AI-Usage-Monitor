"""Unit tests: application settings (AppSettings)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from usage_monitor.settings import AppSettings, default_settings


class _TmpSettings(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self.addCleanup(lambda: os.path.exists(self.path) and os.remove(self.path))
        self.settings = AppSettings(path=self.path).load()

    def _reload(self) -> AppSettings:
        return AppSettings(path=self.path).load()


class AppSettingsTest(_TmpSettings):
    def test_defaults(self):
        d = default_settings()
        self.assertEqual(d["language"], "zh")
        self.assertEqual(d["display_mode"], "bar")
        self.assertEqual(d["theme"], "dark")
        self.assertFalse(d["start_on_boot"])
        self.assertTrue(d["minimize_to_tray"])
        self.assertEqual(d["refresh_interval"], 300.0)
        self.assertTrue(d["alerts_enabled"])
        self.assertIn("opencode-go.5h", d["thresholds"])
        self.assertIn("deepseek.balance", d["thresholds"])
        self.assertEqual(d["active_accounts"]["opencode-go"], "main")

    def test_save_load_roundtrip(self):
        self.settings.language = "en"
        self.settings.display_mode = "percent"
        self.settings.start_on_boot = True
        self.settings.refresh_interval = 120
        self.settings.set_threshold("opencode-go", "5h", 35)
        again = self._reload()
        self.assertEqual(again.language, "en")
        self.assertEqual(again.display_mode, "percent")
        self.assertTrue(again.start_on_boot)
        self.assertEqual(again.refresh_interval, 120.0)
        self.assertEqual(again.threshold("opencode-go", "5h"), 35.0)
        self.assertTrue(again.is_configured)

    def test_refresh_interval_clamped(self):
        self.settings.refresh_interval = 5
        self.assertEqual(self.settings.refresh_interval, 15.0)

    def test_invalid_language_falls_back(self):
        self.settings.language = "fr"
        self.assertEqual(self.settings.language, "zh")

    def test_theme_roundtrip(self):
        self.assertEqual(self.settings.theme, "dark")
        for mode in ("light", "system", "dark"):
            self.settings.theme = mode
            self.assertEqual(self._reload().theme, mode)

    def test_invalid_theme_falls_back(self):
        self.settings.theme = "sepia"
        self.assertEqual(self.settings.theme, "dark")

    def test_theme_via_set_many(self):
        self.settings.set_many({"theme": "light"})
        again = self._reload()
        self.assertEqual(again.theme, "light")
        self.settings.set_many({"theme": "banana"})
        self.assertEqual(self._reload().theme, "dark")

    def test_threshold_removal(self):
        self.settings.set_threshold("deepseek", "balance", None)
        self.assertIsNone(self.settings.threshold("deepseek", "balance"))

    def test_alert_item_switches_default_to_enabled(self):
        self.assertTrue(self.settings.alert_item_enabled("opencode-go", "5h"))
        self.assertTrue(self.settings.alert_item_enabled("opencode-go",
                                                         "monthly"))
        self.assertEqual(default_settings()["alert_items_enabled"], {})

    def test_alert_item_switch_roundtrip(self):
        self.settings.set_alert_item_enabled("opencode-go", "monthly", False)
        again = self._reload()
        self.assertFalse(again.alert_item_enabled("opencode-go", "monthly"))
        self.assertTrue(again.alert_item_enabled("opencode-go", "5h"),
                        "unlisted items stay enabled")
        # re-enable persists too
        self.settings.set_alert_item_enabled("opencode-go", "monthly", True)
        self.assertTrue(self._reload().alert_item_enabled(
            "opencode-go", "monthly"))

    def test_alert_item_switch_via_set_many(self):
        self.settings.set_many({
            "alert_items_enabled": {"opencode-go.monthly": False}})
        again = self._reload()
        self.assertFalse(again.alert_item_enabled("opencode-go", "monthly"))

    def test_negative_thresholds_stored(self):
        self.settings.set_threshold("deepseek", "balance", -5.0)
        again = self._reload()
        self.assertEqual(again.threshold("deepseek", "balance"), -5.0)

    def test_default_accounts_include_provider(self):
        accounts = self.settings.accounts()
        go = [a for a in accounts if a["provider"] == "opencode-go"]
        self.assertEqual(len(go), 1)
        self.assertEqual(go[0]["id"], "main")
        self.assertTrue(go[0]["enabled"])
        # DeepSeek is opt-in: no default account
        ds = [a for a in accounts if a["provider"] == "deepseek"]
        self.assertEqual(ds, [])

    def test_add_remove_account(self):
        self.assertTrue(self.settings.add_account("deepseek", "main",
                                                 "DeepSeek", True))
        self.assertFalse(self.settings.add_account("deepseek", "main",
                                                   "dup", True))
        accounts = [a for a in self.settings.accounts()
                    if a["provider"] == "deepseek"]
        self.assertEqual(len(accounts), 1)
        self.assertEqual(self.settings.active_account("deepseek"), "main")
        self.assertTrue(self.settings.remove_account("deepseek", "main"))
        self.assertIsNone(self.settings.active_account("deepseek"))

    def test_disable_account_switches_active(self):
        self.settings.add_account("opencode-go", "work", "Work", True)
        self.assertEqual(self.settings.active_account("opencode-go"), "work")
        self.settings.set_account_enabled("opencode-go", "work", False)
        self.assertEqual(self.settings.active_account("opencode-go"), "main")

    def test_remove_last_account_of_default_provider_stays_removed(self):
        """Bugfix: deleting every account of a provider that ships built-in
        defaults (e.g. OpenCode Zen "main") must not resurrect the default —
        the Zen account could never be deleted before."""
        self.settings.add_account("opencode-zen", "myzen", "My Zen", True)
        accounts = [a for a in self.settings.accounts()
                    if a["provider"] == "opencode-zen"]
        self.assertEqual(len(accounts), 2)  # materialized "main" + "myzen"
        for acc in list(accounts):
            self.assertTrue(
                self.settings.remove_account("opencode-zen", acc["id"]))
        again = self._reload()
        self.assertEqual([a for a in again.accounts()
                          if a["provider"] == "opencode-zen"], [])
        self.assertIn("opencode-zen", again.removed_providers())
        # re-adding an account opts the provider back in
        self.assertTrue(again.add_account("opencode-zen", "newzen",
                                          "New Zen", True))
        ids = [a["id"] for a in again.accounts()
               if a["provider"] == "opencode-zen"]
        self.assertIn("newzen", ids)

    def test_account_id_normalization(self):
        self.assertTrue(self.settings.add_account("deepseek", "My Work!!",
                                                  "My Work", True))
        names = self.settings.account_names("deepseek")
        self.assertEqual(names[0]["id"], "my-work")

    def test_corrupt_file_falls_back_to_defaults(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        s = AppSettings(path=self.path).load()
        self.assertEqual(s.language, "zh")
        self.assertFalse(s.is_configured)

    def test_hidden_cards_default_visible(self):
        """Cards show on the main panel unless the user hides them."""
        self.assertEqual(self.settings.hidden_cards(), set())
        self.assertTrue(self.settings.is_card_visible("opencode-go", "main"))
        self.assertTrue(self.settings.is_card_visible("opencode-zen", "main"))

    def test_hidden_cards_roundtrip(self):
        self.settings.set_card_visible("opencode-go", "main", False)
        self.assertFalse(self.settings.is_card_visible("opencode-go", "main"))
        self.assertTrue(self.settings.is_card_visible("opencode-zen", "main"))
        again = self._reload()
        self.assertEqual(again.hidden_cards(), {"opencode-go|main"})
        # hiding the same card twice is a no-op
        again.set_card_visible("opencode-go", "main", False)
        self.assertEqual(again.hidden_cards(), {"opencode-go|main"})
        # un-hide persists too
        again.set_card_visible("opencode-go", "main", True)
        self.assertEqual(self._reload().hidden_cards(), set())

    def test_hidden_cards_via_set_many(self):
        self.settings.set_many({"hidden_cards": ["opencode-go|main",
                                                 "deepseek|work"]})
        again = self._reload()
        self.assertEqual(again.hidden_cards(),
                         {"opencode-go|main", "deepseek|work"})
        self.assertFalse(again.is_card_visible("opencode-go", "main"))

    def test_set_many(self):
        self.settings.set_many({
            "language": "en",
            "display_mode": "percent",
            "refresh_interval": 90,
            "start_on_boot": True,
            "alerts_enabled": False,
            "thresholds": {"deepseek.balance": 25},
        })
        again = self._reload()
        self.assertEqual(again.language, "en")
        self.assertEqual(again.display_mode, "percent")
        self.assertEqual(again.refresh_interval, 90.0)
        self.assertTrue(again.start_on_boot)
        self.assertFalse(again.alerts_enabled)
        self.assertEqual(again.threshold("deepseek", "balance"), 25.0)


if __name__ == "__main__":
    unittest.main()
