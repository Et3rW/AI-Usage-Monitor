"""Unit tests: monitor isolation + CLI rendering."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.base import Provider, ProviderError
from usage_monitor.cache import RateLimiter
from usage_monitor.cli import render
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.monitor import Monitor


def _fresh(provider: Provider) -> Provider:
    """Give each test provider its own rate limiter (the default limiter is
    a per-name process-wide singleton, which would throttle across tests)."""
    provider._limiter = RateLimiter()  # noqa: SLF001
    return provider


class _OkProvider(Provider):
    name = "ok-provider"
    display_name = "OK Provider"

    def fetch(self):
        return [UsageRecord(provider=self.name, account=self.display_name,
                            resource="r1", percentage=50.0)]


class _BadProvider(Provider):
    name = "bad-provider"
    display_name = "Bad Provider"

    def fetch(self):
        raise ProviderError("authentication failed")


class _CrashProvider(Provider):
    name = "crash-provider"
    display_name = "Crash Provider"

    def fetch(self):
        raise RuntimeError("unexpected boom")


class MonitorTest(unittest.TestCase):
    def test_failing_provider_does_not_affect_others(self):
        monitor = Monitor([_fresh(_OkProvider()), _fresh(_BadProvider()),
                           _fresh(_CrashProvider())])
        records, failures = monitor.run()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].provider, "ok-provider")
        self.assertEqual(len(failures), 2)
        by_name = {f.provider: f for f in failures}
        self.assertIn("authentication failed", by_name["bad-provider"].error)
        self.assertIn("boom", by_name["crash-provider"].error)

    def test_all_failures(self):
        monitor = Monitor([_fresh(_BadProvider())])
        records, failures = monitor.run()
        self.assertEqual(records, [])
        self.assertEqual(len(failures), 1)

    def test_as_dict_shape(self):
        monitor = Monitor([_fresh(_OkProvider()), _fresh(_BadProvider())])
        payload = monitor.as_dict()
        self.assertIn("records", payload)
        self.assertIn("failures", payload)
        self.assertEqual(len(payload["records"]), 1)
        self.assertEqual(payload["records"][0]["provider"], "ok-provider")


def _go_record(resource: str, pct: float, reset_at) -> UsageRecord:
    return UsageRecord(
        provider="opencode-go", account="OpenCode Go", resource=resource,
        used=pct, limit=100.0, remaining=100.0 - pct, percentage=pct,
        reset_at=reset_at,
    )


class CliRenderTest(unittest.TestCase):
    def test_render_taskbook_layout(self):
        from datetime import datetime, timezone

        reset = datetime(2026, 8, 15, 14, 34, 51, tzinfo=timezone.utc)
        records = [
            _go_record("5h", 2.0, reset),
            _go_record("weekly", 0.0, reset),
            _go_record("monthly", 0.0, reset),
            UsageRecord(provider="opencode-zen", account="OpenCode Zen",
                        resource="balance", used=0.0, status="warning",
                        error="balance insufficient",
                        meta={"balance_state": "insufficient",
                              "billing_url": "https://opencode.ai/workspace/x/billing"}),
        ]
        out = render(records, [])
        self.assertIn("OpenCode Usage Monitor", out)
        self.assertIn("OpenCode Go", out)
        self.assertIn("OpenCode Zen", out)
        self.assertIn("5h", out)
        self.assertIn("Weekly", out)
        self.assertIn("Monthly", out)
        self.assertIn("2.0% used", out)
        self.assertIn("Balance", out)
        self.assertIn("insufficient", out)
        self.assertIn("billing:", out)
        self.assertRegex(out, r"Updated: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")

    def test_render_failures(self):
        out = render([], [ProviderFailure(provider="deepseek", account="DeepSeek",
                                          error="authentication failed")])
        self.assertIn("DeepSeek", out)
        self.assertIn("authentication failed", out)
        self.assertNotIn("Updated:", out)

    def test_render_positive_balance(self):
        r = UsageRecord(provider="opencode-zen", account="OpenCode Zen",
                        resource="balance", status="ok",
                        meta={"balance_state": "positive"})
        out = render([r], [])
        self.assertIn("positive", out)

    def test_render_generic_percent_and_money_providers(self):
        """New providers (OpenRouter / Moonshot) render kind-aware rows."""
        records = [
            UsageRecord(provider="openrouter", account="OpenRouter",
                        resource="credits", used=12.0, limit=100.0,
                        remaining=88.0, percentage=12.0),
            UsageRecord(provider="moonshot", account="Moonshot (Kimi)",
                        resource="balance", remaining=42.5,
                        meta={"currency": "CNY"}),
        ]
        out = render(records, [])
        self.assertIn("OpenRouter", out)
        self.assertIn("12.0% used", out)
        self.assertIn("88% left", out)
        self.assertIn("Moonshot (Kimi)", out)
        self.assertIn("¥42.50 remaining", out)


if __name__ == "__main__":
    unittest.main()
