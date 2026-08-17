"""Unit tests: GUI pure formatting helpers (no display needed)."""

from __future__ import annotations

import unittest

from usage_monitor.gui import format as fmt


def _go_record(**over):
    record = {
        "provider": "opencode-go", "account": "OpenCode Go",
        "resource": "5h", "used": 2.0, "limit": 100.0, "remaining": 98.0,
        "percentage": 2.0, "reset_at": "2026-08-15T14:34:51.096000+00:00",
        "updated_at": "2026-08-15T12:00:00+00:00",
        "status": "ok", "error": None, "meta": {},
    }
    record.update(over)
    return record


class FormatTest(unittest.TestCase):
    def test_go_fields_populated(self):
        fields = fmt.go_fields(_go_record())
        self.assertEqual(fields["used"], "2.0")
        self.assertEqual(fields["total"], "100.0")
        self.assertEqual(fields["remaining"], "98.0")
        self.assertEqual(fields["percentage"], "2.0%")
        self.assertEqual(fields["status"], "ok")
        self.assertEqual(fields["error"], "")
        self.assertRegex(fields["reset"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_go_fields_missing_values(self):
        fields = fmt.go_fields(_go_record(used=None, limit=None,
                                          remaining=None, percentage=None,
                                          reset_at=None))
        self.assertEqual(fields["used"], "-")
        self.assertEqual(fields["total"], "-")
        self.assertEqual(fields["remaining"], "-")
        self.assertEqual(fields["percentage"], "-")
        self.assertEqual(fields["reset"], "-")

    def test_go_fields_error(self):
        fields = fmt.go_fields(_go_record(status="warning",
                                          error="official status: degraded"))
        self.assertEqual(fields["status"], "warning")
        self.assertEqual(fields["error"], "official status: degraded")

    def test_empty_window_fields(self):
        fields = fmt.empty_window_fields("5h")
        self.assertEqual(fields["status"], "unavailable")
        self.assertEqual(fields["used"], "-")

    def test_zen_fields_insufficient(self):
        fields = fmt.zen_fields({
            "provider": "opencode-zen", "account": "OpenCode Zen",
            "resource": "balance", "status": "warning",
            "error": "balance insufficient",
            "meta": {"balance_state": "insufficient",
                     "billing_url": "https://opencode.ai/workspace/x/billing"},
        })
        self.assertEqual(fields["value"], "$0.00")
        self.assertEqual(fields["state"], "insufficient")
        self.assertIn("不足", fields["text"])
        self.assertEqual(fields["billing_url"], "https://opencode.ai/workspace/x/billing")

    def test_zen_fields_positive(self):
        fields = fmt.zen_fields({
            "provider": "opencode-zen", "account": "OpenCode Zen",
            "resource": "balance", "status": "ok",
            "meta": {"balance_state": "positive"},
        })
        self.assertEqual(fields["value"], "> $0.00")
        self.assertIn("为正", fields["text"])

    def test_zen_fields_unknown(self):
        fields = fmt.zen_fields({
            "provider": "opencode-zen", "account": "OpenCode Zen",
            "resource": "balance", "status": "unavailable", "meta": {},
        })
        self.assertEqual(fields["value"], "-")
        self.assertEqual(fields["state"], "unknown")

    def test_fmt_dt_iso(self):
        self.assertEqual(fmt.fmt_dt_iso(None), "-")
        self.assertEqual(fmt.fmt_dt_iso(""), "-")
        self.assertRegex(fmt.fmt_dt_iso("2026-08-15T14:34:51+00:00"),
                         r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_fmt_reset_short(self):
        self.assertEqual(fmt.fmt_reset_short(None), "-")
        self.assertEqual(fmt.fmt_reset_short(""), "-")
        # UTC noon -> local time; shape is MM-DD HH:MM regardless of tz
        out = fmt.fmt_reset_short("2026-08-15T12:00:00+00:00")
        self.assertRegex(out, r"^\d{2}-\d{2} \d{2}:\d{2}$")

    def test_openrouter_primary_metric(self):
        rec = _go_record(provider="openrouter", resource="credits",
                         percentage=12.0, remaining=88.0)
        self.assertEqual(fmt.primary_metric(rec), "Credits: 88% left")

    def test_resource_labels(self):
        self.assertEqual(fmt.resource_label("5h"), "5h")
        self.assertEqual(fmt.resource_label("daily"), "Daily")
        self.assertEqual(fmt.resource_label("weekly"), "Weekly")
        self.assertEqual(fmt.resource_label("monthly"), "Monthly")
        self.assertEqual(fmt.resource_label("primary"), "Primary")
        self.assertEqual(fmt.resource_label("secondary"), "Secondary")
        self.assertEqual(fmt.resource_label("future-window"), "future-window")

    def test_status_labels_complete(self):
        for status in ("ok", "warning", "error", "unavailable", "disabled"):
            self.assertIn(status, fmt.STATUS_LABELS)
            self.assertIn(status, fmt.status_colors())


if __name__ == "__main__":
    unittest.main()
