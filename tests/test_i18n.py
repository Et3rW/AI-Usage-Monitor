"""Unit tests: i18n completeness and formatting helpers for cards/tray."""

from __future__ import annotations

import unittest

from usage_monitor.gui import format as fmt
from usage_monitor.gui.i18n import STRINGS, Translator


class I18nTest(unittest.TestCase):
    def test_both_languages_have_same_keys(self):
        self.assertEqual(set(STRINGS["zh"]), set(STRINGS["en"]))

    def test_all_keys_nonempty(self):
        for lang, table in STRINGS.items():
            for key, value in table.items():
                self.assertTrue(value.strip(), f"{lang}.{key} is empty")

    def test_missing_key_falls_back(self):
        t = Translator("zh")
        self.assertEqual(t.t("no.such.key"), "no.such.key")

    def test_formatting(self):
        t = Translator("en")
        out = t.t("main.auto_refresh_on", interval=300, countdown=42)
        self.assertIn("300", out)
        self.assertIn("42", out)

    def test_language_switch(self):
        self.assertEqual(Translator("zh").t("main.refresh"), "立即刷新")
        self.assertEqual(Translator("en").t("main.refresh"), "Refresh")

    def test_status_labels_translated(self):
        for lang, label in (("zh", "正常"), ("en", "OK")):
            self.assertEqual(Translator(lang).t("status.ok"), label)


class AccountSummaryTest(unittest.TestCase):
    def _rec(self, provider, resource, **over):
        rec = {
            "provider": provider, "account": "A", "account_id": "main",
            "resource": resource, "used": None, "limit": None,
            "remaining": None, "percentage": None, "reset_at": None,
            "updated_at": "2026-08-15T12:00:00+00:00", "status": "ok",
            "error": None, "meta": {},
        }
        rec.update(over)
        return rec

    def test_go_primary_metric(self):
        rec = self._rec("opencode-go", "5h", percentage=2.0)
        self.assertEqual(fmt.primary_metric(rec), "5h: 98% left")

    def test_money_primary_metric(self):
        rec = self._rec("deepseek", "balance", remaining=110.0,
                        meta={"currency": "CNY"})
        self.assertEqual(fmt.primary_metric(rec), "¥110.00")

    def test_zen_state_metrics(self):
        rec = self._rec("opencode-zen", "balance",
                        meta={"balance_state": "positive"})
        self.assertEqual(fmt.primary_metric(rec), "Balance: > $0.00")
        rec2 = self._rec("opencode-zen", "balance",
                         meta={"balance_state": "insufficient"})
        self.assertEqual(fmt.primary_metric(rec2), "Balance: $0.00")

    def test_account_summary_worst_status(self):
        recs = [
            self._rec("opencode-go", "5h", percentage=1.0, status="ok"),
            self._rec("opencode-go", "weekly", percentage=99.0,
                      status="warning", error="official status: degraded"),
        ]
        summary = fmt.account_summary(recs)
        self.assertEqual(summary["status"], "warning")
        self.assertIn("99% left", summary["primary"])
        self.assertIn("degraded", summary["detail"])

    def test_account_summary_empty(self):
        summary = fmt.account_summary([])
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["primary"], "-")

    def test_fmt_money_symbols(self):
        self.assertEqual(fmt.fmt_money(110.5, "CNY"), "¥110.50")
        self.assertEqual(fmt.fmt_money(12.0, "USD"), "$12.00")
        self.assertEqual(fmt.fmt_money(None, "CNY"), "-")


if __name__ == "__main__":
    unittest.main()
