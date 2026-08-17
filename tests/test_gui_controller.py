"""Unit tests: GUI controller, snapshot contract, credential isolation.

Security contract under test:
1. Snapshot records may only carry the whitelisted field set — never
   credentials (no api_key / token / cookie / authorization fields).
2. A live provider's credential value never appears in a snapshot, even
   though the provider uses it to authenticate.
3. The Tk view (app.py) never imports providers / HTTP / credentials /
   monitor directly — the controller is the only bridge.
"""

from __future__ import annotations

import ast
import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from usage_monitor.base import Provider, ProviderError
from usage_monitor.cache import RateLimiter, TTLCache
from usage_monitor.gui.controller import (
    ALLOWED_RECORD_KEYS,
    UsageController,
    make_snapshot,
    provider_meta_from_config,
)
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.monitor import Monitor
from usage_monitor.providers import build_providers
from usage_monitor.providers.opencode_go import OpenCodeGoProvider
from usage_monitor.settings import AppSettings

GO_SAMPLE = {
    "usage": {
        "rolling": {"status": "ok", "percent": 2,
                    "resetsAt": "2026-08-15T14:34:51.096Z"},
        "weekly": {"status": "ok", "percent": 0,
                   "resetsAt": "2026-08-17T00:00:00.096Z"},
        "monthly": {"status": "ok", "percent": 0,
                    "resetsAt": "2026-09-15T09:23:28.096Z"},
    }
}


def _meta(*ids):
    return [{"id": pid, "account": pid, "enabled": True} for pid in ids]


def _fresh(provider: Provider) -> Provider:
    provider._cache = TTLCache(None)  # noqa: SLF001
    provider._limiter = RateLimiter()  # noqa: SLF001
    return provider


class _OkGo(Provider):
    name = "opencode-go"
    display_name = "OK Go"

    def fetch(self):
        return [UsageRecord(provider=self.name, account=self.display_name,
                            resource="5h", used=2.0, limit=100.0,
                            remaining=98.0, percentage=2.0)]


class _BadGo(Provider):
    name = "opencode-go"
    display_name = "Bad Go"

    def fetch(self):
        raise ProviderError("authentication failed")


class _SlowGo(Provider):
    name = "opencode-go"
    display_name = "Slow Go"

    def fetch(self):
        time.sleep(0.4)
        return [UsageRecord(provider=self.name, account=self.display_name,
                            resource="5h", percentage=10.0)]


class MakeSnapshotTest(unittest.TestCase):
    def test_provider_status_ok(self):
        rec = UsageRecord(provider="opencode-go", account="OpenCode Go",
                          resource="5h", percentage=2.0)
        snap = make_snapshot([rec], [], _meta("opencode-go", "opencode-zen"))
        self.assertEqual(snap["providers"][0]["status"], "ok")
        self.assertEqual(snap["providers"][0]["error"], None)
        self.assertEqual(snap["providers"][1]["status"], "unavailable")

    def test_provider_status_error_on_failure(self):
        fail = ProviderFailure(provider="opencode-go", account="OpenCode Go",
                               error="authentication failed")
        snap = make_snapshot([], [fail], _meta("opencode-go"))
        self.assertEqual(snap["providers"][0]["status"], "error")
        self.assertEqual(snap["providers"][0]["error"], "authentication failed")
        self.assertEqual(snap["failures"][0]["error"], "authentication failed")

    def test_provider_status_warning_and_unavailable_records(self):
        recs = [
            UsageRecord(provider="p", account="P", resource="a", percentage=1.0),
            UsageRecord(provider="p", account="P", resource="b", status="warning",
                        error="official status: degraded"),
        ]
        snap = make_snapshot(recs, [], _meta("p"))
        self.assertEqual(snap["providers"][0]["status"], "warning")
        self.assertEqual(snap["providers"][0]["error"], "official status: degraded")

    def test_disabled_provider(self):
        meta = [{"id": "opencode-zen", "account": "OpenCode Zen", "enabled": False}]
        snap = make_snapshot([], [], meta)
        self.assertEqual(snap["providers"][0]["status"], "disabled")

    def test_updated_at_from_records(self):
        rec = UsageRecord(provider="p", account="P", resource="a",
                          updated_at=datetime(2026, 8, 15, 12, 0, 0,
                                              tzinfo=timezone.utc))
        snap = make_snapshot([rec], [], _meta("p"))
        self.assertEqual(snap["updated_at"], "2026-08-15T12:00:00+00:00")

    def test_refresh_error_carried(self):
        snap = make_snapshot([], [], [], refresh_error="RuntimeError: boom")
        self.assertEqual(snap["refresh"]["error"], "RuntimeError: boom")

    def test_refresh_elapsed_ms(self):
        t0 = datetime(2026, 8, 15, 12, 0, 0, tzinfo=timezone.utc)
        t1 = datetime(2026, 8, 15, 12, 0, 2, tzinfo=timezone.utc)
        snap = make_snapshot([], [], [], t0, t1)
        self.assertEqual(snap["refresh"]["elapsed_ms"], 2000)

    def test_record_schema_has_no_credential_fields(self):
        rec = UsageRecord(provider="opencode-go", account="OpenCode Go",
                          resource="5h", used=2.0, limit=100.0, remaining=98.0,
                          percentage=2.0,
                          reset_at=datetime(2026, 8, 15, 14, 34, 51,
                                            tzinfo=timezone.utc),
                          meta={"description": "5h window",
                                "source": "https://opencode.ai/zen/go/v1/usage"})
        d = rec.to_dict()
        self.assertTrue(set(d) <= ALLOWED_RECORD_KEYS, set(d) - ALLOWED_RECORD_KEYS)
        fail = ProviderFailure(provider="opencode-zen", account="OpenCode Zen",
                               error="authentication failed").to_dict()
        self.assertTrue(set(fail) <= ALLOWED_RECORD_KEYS,
                        set(fail) - ALLOWED_RECORD_KEYS)

    def test_credential_value_never_reaches_snapshot(self):
        """End-to-end: a provider authenticates with a secret; the snapshot
        built from its results must not contain that secret anywhere."""
        secret = "sk-TEST-SECRET-9f8e7d6c5b4a"
        provider = _fresh(OpenCodeGoProvider())
        with patch.object(provider, "get_credential", return_value=secret), \
                patch("usage_monitor.providers.opencode_go.http_get_json",
                      return_value=GO_SAMPLE):
            records, failures = Monitor([provider]).run()
        snap = make_snapshot(records, failures,
                             _meta("opencode-go", "opencode-zen"))
        blob = json.dumps(snap, ensure_ascii=False)
        self.assertNotIn(secret, blob)
        self.assertNotIn("sk-LIVE", blob)
        self.assertEqual(failures, [])


class ProviderMetaTest(unittest.TestCase):
    def test_default_enabled(self):
        meta = provider_meta_from_config({})
        by_id = {m["id"]: m for m in meta}
        self.assertTrue(by_id["opencode-go"]["enabled"])
        self.assertTrue(by_id["opencode-zen"]["enabled"])

    def test_disabled_flag_and_string_forms(self):
        config = {"providers": {
            "opencode-go": {"enabled": False},
            "opencode-zen": {"enabled": "no"},
        }}
        meta = provider_meta_from_config(config)
        by_id = {m["id"]: m for m in meta}
        self.assertFalse(by_id["opencode-go"]["enabled"])
        self.assertFalse(by_id["opencode-zen"]["enabled"])

    def test_added_account_opts_in_disabled_by_default_provider(self):
        """Bugfix: an account added in the GUI settings must connect even for
        providers that default to disabled (e.g. DeepSeek) — otherwise it
        shows "未连接" forever."""
        accounts = [{"provider": "deepseek", "id": "main",
                     "name": "DeepSeek", "enabled": True}]
        meta = provider_meta_from_config({}, accounts)
        ds = [m for m in meta if m["id"] == "deepseek"]
        self.assertTrue(ds, "deepseek missing from meta")
        self.assertTrue(ds[0]["enabled"])
        providers = build_providers({}, accounts)
        self.assertTrue(any(p.name == "deepseek" for p in providers))

    def test_removed_provider_is_omitted_from_meta(self):
        """Bugfix: after the last account of a provider is deleted, its
        built-in default account must not reappear in the provider meta
        (the Zen account could never be deleted before)."""
        meta = provider_meta_from_config(
            {}, [], removed_providers=["opencode-zen"])
        by_id = {m["id"]: m for m in meta}
        self.assertNotIn("opencode-zen", by_id)
        self.assertIn("opencode-go", by_id)

    def test_explicit_config_disable_wins_over_added_account(self):
        accounts = [{"provider": "deepseek", "id": "main",
                     "name": "DeepSeek", "enabled": True}]
        meta = provider_meta_from_config(
            {"providers": {"deepseek": {"enabled": False}}}, accounts)
        ds = [m for m in meta if m["id"] == "deepseek"]
        self.assertTrue(ds and not ds[0]["enabled"])
        self.assertFalse(any(p.name == "deepseek"
                             for p in build_providers(
                                 {"providers": {"deepseek": {"enabled": False}}},
                                 accounts)))


class UsageControllerTest(unittest.TestCase):
    def _make(self, providers, config=None):
        cfg = config or {"providers": {}, "gui": {"refresh_interval": 300}}
        patcher = patch("usage_monitor.gui.controller.build_providers",
                        return_value=providers)
        patcher.start()
        self.addCleanup(patcher.stop)
        settings = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
        with patch("usage_monitor.gui.controller.load_config",
                   return_value=cfg):
            return UsageController(settings=settings)

    def _wait_snapshot(self, ctrl, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snaps = ctrl.poll()
            if snaps:
                return snaps[-1]
            time.sleep(0.02)
        self.fail("no snapshot within timeout")

    def test_delete_all_accounts_removes_provider_from_meta(self):
        """End-to-end: deleting every Zen account in the settings removes
        the provider from the controller's provider meta (no zombie card)."""
        settings = AppSettings(
            path=tempfile.mktemp(suffix=".json")).load()
        settings.add_account("opencode-zen", "myzen", "My Zen", True)
        with patch("usage_monitor.gui.controller.build_providers",
                   return_value=[]), \
                patch("usage_monitor.gui.controller.load_config",
                      return_value={"providers": {}}):
            ctrl = UsageController(settings=settings)
            ids = {m["id"] for m in ctrl.provider_meta}
            self.assertIn("opencode-zen", ids)
            for acc in list(settings.accounts()):
                if acc["provider"] == "opencode-zen":
                    settings.remove_account("opencode-zen", acc["id"])
            ctrl.rebuild()
            ids = {m["id"] for m in ctrl.provider_meta}
            self.assertNotIn("opencode-zen", ids)

    def test_refresh_delivers_snapshot(self):
        ctrl = self._make([_fresh(_OkGo())])
        self.assertTrue(ctrl.start_refresh())
        snap = self._wait_snapshot(ctrl)
        self.assertEqual(snap["refresh"]["error"], None)
        self.assertEqual(len(snap["records"]), 1)
        self.assertEqual(snap["providers"][0]["status"], "ok")

    def test_busy_flag_blocks_overlap(self):
        ctrl = self._make([_fresh(_SlowGo())])
        self.assertTrue(ctrl.start_refresh())
        self.assertTrue(ctrl.is_busy())
        # a second start while busy must be refused
        self.assertFalse(ctrl.start_refresh())
        snap = self._wait_snapshot(ctrl, timeout=10.0)
        self.assertEqual(snap["records"][0]["percentage"], 10.0)
        self.assertFalse(ctrl.is_busy())

    def test_provider_failure_shows_error(self):
        ctrl = self._make([_fresh(_BadGo())])
        ctrl.start_refresh()
        snap = self._wait_snapshot(ctrl)
        self.assertEqual(snap["records"], [])
        self.assertEqual(len(snap["failures"]), 1)
        self.assertEqual(snap["providers"][0]["status"], "error")
        self.assertIn("authentication failed", snap["failures"][0]["error"])

    def test_config_error_surfaces_as_refresh_error(self):
        patcher = patch("usage_monitor.gui.controller.load_config",
                        side_effect=FileNotFoundError("nope"))
        patcher.start()
        self.addCleanup(patcher.stop)
        settings = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
        ctrl = UsageController(config_path="C:/missing/config.json",
                               settings=settings)
        ctrl.start_refresh()
        snap = self._wait_snapshot(ctrl)
        self.assertIn("config file not found", snap["refresh"]["error"])

    def test_last_snapshot_cached(self):
        ctrl = self._make([_fresh(_OkGo())])
        ctrl.start_refresh()
        self._wait_snapshot(ctrl)
        snap = ctrl.last_snapshot()
        self.assertEqual(len(snap["records"]), 1)

    def test_refresh_interval_from_config(self):
        ctrl = self._make([_fresh(_OkGo())],
                          config={"gui": {"refresh_interval": 120}})
        self.assertEqual(ctrl.refresh_interval, 120.0)

    def test_refresh_interval_minimum(self):
        ctrl = self._make([_fresh(_OkGo())],
                          config={"gui": {"refresh_interval": 5}})
        self.assertEqual(ctrl.refresh_interval, 15.0)


class GuiDecouplingTest(unittest.TestCase):
    """The view must not import backend / network / credential modules."""

    FORBIDDEN = {
        "usage_monitor.providers", "usage_monitor.http",
        "usage_monitor.credentials", "usage_monitor.monitor",
        "usage_monitor.base", "usage_monitor.cli",
        "urllib.request", "urllib.error", "http.client", "requests",
        "socket",
    }

    def test_app_py_direct_imports_are_clean(self):
        root = Path(__file__).resolve().parents[1]
        src = root / "usage_monitor" / "gui" / "app.py"
        tree = ast.parse(src.read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        self.assertEqual(names & self.FORBIDDEN, set(),
                         f"view imports forbidden modules: {names & self.FORBIDDEN}")


if __name__ == "__main__":
    unittest.main()
