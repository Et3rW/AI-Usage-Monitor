"""Unit tests: quota alert engine (thresholds, dedup, cooldown, recovery)."""

from __future__ import annotations

import tempfile
import unittest

from usage_monitor.alerts import AlertEngine
from usage_monitor.gui.controller import make_snapshot
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.settings import AppSettings


def _settings(**over) -> AppSettings:
    s = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
    if "thresholds" in over:
        # replace the default thresholds wholesale
        for key in list(s.thresholds()):
            provider, _, resource = key.partition(".")
            s.set_threshold(provider, resource, None)
    s.set_many(over)
    return s


def _go(percentage: float, account_id="main", status="ok",
        error=None) -> UsageRecord:
    return UsageRecord(
        provider="opencode-go", account="OpenCode Go", account_id=account_id,
        resource="5h", used=percentage, limit=100.0,
        remaining=100.0 - percentage, percentage=percentage, status=status,
        error=error,
    )


def _zen(state: str, status="warning") -> UsageRecord:
    return UsageRecord(
        provider="opencode-zen", account="OpenCode Zen", resource="balance",
        status=status, meta={"balance_state": state},
    )


def _deepseek(remaining: float) -> UsageRecord:
    return UsageRecord(
        provider="deepseek", account="DeepSeek", resource="balance",
        remaining=remaining, meta={"currency": "CNY"},
    )


def _snapshot(*records):
    return make_snapshot(list(records), [], [])


class _Sink:
    def __init__(self):
        self.alerts: list[tuple[str, str]] = []

    def __call__(self, title, message):
        self.alerts.append((title, message))


class AlertEngineTest(unittest.TestCase):
    def test_percent_threshold_triggers(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(85.0)), settings)
        self.assertEqual(len(sink.alerts), 1)
        self.assertIn("remaining 15%", sink.alerts[0][1])
        self.assertIn("20%", sink.alerts[0][1])

    def test_percent_above_threshold_no_alert(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(10.0)), settings)
        self.assertEqual(sink.alerts, [])

    def test_money_threshold_triggers(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"deepseek.balance": 10})
        engine.check(_snapshot(_deepseek(8.5)), settings)
        self.assertEqual(len(sink.alerts), 1)
        self.assertIn("CNY 8.50", sink.alerts[0][1])

    def test_zen_insufficient_triggers(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-zen.balance": 0})
        engine.check(_snapshot(_zen("insufficient")), settings)
        self.assertEqual(len(sink.alerts), 1)
        self.assertIn("insufficient", sink.alerts[0][1])

    def test_zen_positive_no_alert(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-zen.balance": 0})
        engine.check(_snapshot(_zen("positive", status="ok")), settings)
        self.assertEqual(sink.alerts, [])

    def test_no_threshold_no_alert(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={})
        engine.check(_snapshot(_go(99.0)), settings)
        self.assertEqual(sink.alerts, [])

    def test_alerts_disabled_master_switch(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(alerts_enabled=False,
                             thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(85.0)), settings)
        self.assertEqual(sink.alerts, [])

    def test_per_item_switch_disables_only_that_item(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(
            thresholds={"opencode-go.5h": 20, "deepseek.balance": 10})
        settings.set_alert_item_enabled("opencode-go", "5h", False)
        engine.check(_snapshot(_go(85.0), _deepseek(8.5)), settings)
        self.assertEqual(len(sink.alerts), 1)
        self.assertIn("CNY 8.50", sink.alerts[0][1],
                      "only the disabled item is silenced")

    def test_per_item_switch_disables_state_item(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-zen.balance": 0})
        settings.set_alert_item_enabled("opencode-zen", "balance", False)
        engine.check(_snapshot(_zen("insufficient")), settings)
        self.assertEqual(sink.alerts, [])

    def test_error_status_never_alerts(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(95.0, status="error",
                                   error="network down")), settings)
        self.assertEqual(sink.alerts, [])

    def test_unavailable_never_alerts(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(95.0, status="unavailable")), settings)
        self.assertEqual(sink.alerts, [])

    def test_no_repeat_without_change(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(85.0)), settings)
        engine.check(_snapshot(_go(85.0)), settings)
        engine.check(_snapshot(_go(86.0)), settings)
        self.assertEqual(len(sink.alerts), 1, "same level must not re-alert")

    def test_repeat_after_worsening_and_cooldown(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20},
                             alert_cooldown_minutes=0)
        engine.check(_snapshot(_go(85.0)), settings)
        engine.check(_snapshot(_go(95.0)), settings)
        self.assertEqual(len(sink.alerts), 2, "worse value re-alerts")

    def test_cooldown_blocks_rapid_repeat(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20},
                             alert_cooldown_minutes=30)
        engine.check(_snapshot(_go(85.0)), settings)
        engine.check(_snapshot(_go(95.0)), settings)
        self.assertEqual(len(sink.alerts), 1, "cooldown blocks re-alert")

    def test_recovery_resets_state(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20},
                             alert_cooldown_minutes=0)
        engine.check(_snapshot(_go(85.0)), settings)
        engine.check(_snapshot(_go(10.0)), settings)   # recovered
        engine.check(_snapshot(_go(85.0)), settings)   # crossed again
        self.assertEqual(len(sink.alerts), 2)

    def test_accounts_alert_independently(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"opencode-go.5h": 20})
        engine.check(_snapshot(_go(85.0, account_id="main"),
                               _go(90.0, account_id="work")), settings)
        self.assertEqual(len(sink.alerts), 2)
        messages = " | ".join(m for _, m in sink.alerts)
        self.assertIn("work", messages)

    def test_unknown_provider_money_inference(self):
        sink = _Sink()
        engine = AlertEngine(notify=sink)
        settings = _settings(thresholds={"future.balance": 5})
        r = UsageRecord(provider="future", account="Future",
                        resource="balance", remaining=3.0)
        engine.check(_snapshot(r), settings)
        self.assertEqual(len(sink.alerts), 1)


if __name__ == "__main__":
    unittest.main()
