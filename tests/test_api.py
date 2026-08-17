"""Self-test suite for the REST API backend (fastapi TestClient).

Hermetic: settings and credential store are redirected to temporary files,
provider credential env vars are cleared, and auto-refresh is disabled — no
network calls ever happen (providers fail fast with "missing credential").

Run:  python -m unittest tests.test_api -v
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from api.app import create_app
from usage_monitor.models import UsageRecord

# Credential env vars (canonical + legacy) that must be cleared so tests
# never hit a real provider API.
_CRED_ENV_KEYS = (
    "AUM_OPENCODE_GO_MAIN_KEY", "AUM_OPENCODE_ZEN_MAIN_KEY",
    "AUM_DEEPSEEK_MAIN_KEY", "AUM_OPENROUTER_MAIN_KEY",
    "AUM_MOONSHOT_MAIN_KEY", "AUM_CODEX_MAIN_KEY",
    "OPENCODE_GO_API_KEY", "OPENCODE_API_KEY", "OPENCODE_ZEN_API_KEY",
    "DEEPSEEK_API_KEY", "DEEPSEEK_KEY", "OPENROUTER_API_KEY",
    "MOONSHOT_API_KEY", "KIMI_API_KEY", "CODEX_ACCESS_TOKEN",
    "CODEX_SESSION_TOKEN", "CHATGPT_SESSION_TOKEN", "OPENAI_API_KEY",
)


class ApiTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_env = dict(os.environ)
        for key in _CRED_ENV_KEYS + ("AUM_CONFIG", "AUM_ENV_FILE",
                                     "AUM_CREDENTIALS_FILE",
                                     "AUM_SETTINGS_FILE"):
            os.environ.pop(key, None)

        def tmpfile(suffix: str) -> str:
            fd, path = tempfile.mkstemp(suffix=suffix)
            os.close(fd)
            return path

        os.environ["AUM_CREDENTIALS_FILE"] = tmpfile(".env")
        os.environ["AUM_ENV_FILE"] = tmpfile(".env")

    @classmethod
    def tearDownClass(cls):
        os.environ.clear()
        os.environ.update(cls._saved_env)

    def setUp(self):
        # Fresh settings file per test: PUTs in one test must never leak
        # into another (the GUI's settings persistence is exactly what the
        # API exposes, so tests need isolation).
        from usage_monitor.cache import clear_rate_limiters

        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{}")
        os.environ["AUM_SETTINGS_FILE"] = path
        self.settings_file = path
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        # A fresh Monitor would otherwise wait out the process-global
        # per-provider min interval recorded by an earlier test's refresh.
        clear_rate_limiters()
        self.app = create_app(settings_file=path, auto_refresh=False)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self._close_client)

    def _close_client(self):
        self.client.__exit__(None, None, None)

    # -- helpers -------------------------------------------------------
    def get(self, path, **kw):
        return self.client.get(path, **kw)

    def put(self, path, body, **kw):
        return self.client.put(path, json=body, **kw)

    def post(self, path, **kw):
        return self.client.post(path, **kw)

    def assert_envelope_ok(self, resp, expected_status=200):
        self.assertEqual(resp.status_code, expected_status)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        self.assertIsNone(payload["error"])
        self.assertIn("data", payload)
        return payload["data"]

    def assert_envelope_error(self, resp, expected_status, code):
        self.assertEqual(resp.status_code, expected_status)
        payload = resp.json()
        self.assertFalse(payload["ok"])
        self.assertIsNone(payload["data"])
        self.assertEqual(payload["error"]["code"], code)
        self.assertIsInstance(payload["error"]["message"], str)
        return payload["error"]


class HealthAndSystemTest(ApiTestBase):
    def test_health(self):
        data = self.assert_envelope_ok(self.get("/health"))
        self.assertEqual(data["status"], "ok")
        self.assertIn("version", data)
        self.assertIn("refresh", data)

    def test_root_info(self):
        data = self.assert_envelope_ok(self.get("/api/info"))
        self.assertIn("endpoints", data)
        self.assertIn("docs", data)

    def test_providers_registry_has_all_six(self):
        data = self.assert_envelope_ok(self.get("/api/providers"))
        providers = data["providers"]
        for pid in ("opencode-go", "opencode-zen", "codex", "deepseek",
                    "openrouter", "moonshot"):
            self.assertIn(pid, providers)
            self.assertIn("name", providers[pid])
            self.assertIn("resources", providers[pid])
            # env_keys must expose NAMES only, never values.
            self.assertTrue(all(isinstance(k, str) and "=" not in k
                                for k in providers[pid]["env_keys"]))

    def test_unknown_route_unified_404(self):
        error = self.assert_envelope_error(self.get("/api/nope"), 404,
                                           "NOT_FOUND")
        self.assertIsInstance(error["message"], str)

    def test_method_not_allowed_unified_405(self):
        self.assert_envelope_error(self.client.delete("/api/settings"),
                                   405, "METHOD_NOT_ALLOWED")


class StaticFrontendTest(ApiTestBase):
    """The desktop build serves the bundled frontend at GET / and every
    non-API path (SPA fallback); API routes keep the JSON envelope."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from api.static import web_dir
        cls._web_ok = web_dir().is_dir()

    def test_root_serves_frontend_page(self):
        if not self._web_ok:
            self.skipTest("web/ frontend build not present")
        resp = self.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers["content-type"])
        self.assertIn('<div id="root">', resp.text)

    def test_spa_fallback_serves_index(self):
        if not self._web_ok:
            self.skipTest("web/ frontend build not present")
        for path in ("/services", "/statistics", "/settings"):
            resp = self.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertIn('<div id="root">', resp.text)

    def test_assets_served(self):
        if not self._web_ok:
            self.skipTest("web/ frontend build not present")
        from pathlib import Path

        from api.static import web_dir
        css = next(Path(web_dir(), "assets").glob("*.css"), None)
        if css is None:
            self.skipTest("no css asset in web/assets")
        resp = self.get(f"/assets/{css.name}")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/css", resp.headers["content-type"])

    def test_unknown_api_path_keeps_json_404(self):
        # Even with the SPA catch-all mounted, unknown /api/* paths must
        # keep the unified JSON error envelope.
        self.assert_envelope_error(self.get("/api/nope"), 404, "NOT_FOUND")


class ServicesTest(ApiTestBase):
    def test_services_shape_and_defaults(self):
        self.post("/api/refresh")
        data = self.assert_envelope_ok(self.get("/api/services"))
        services = data["services"]
        # 6 registered providers; opencode-go + opencode-zen enabled by
        # default, the rest opt-in.
        self.assertEqual(len(services), 6)
        by_id = {s["provider"]: s for s in services}
        self.assertEqual(by_id["opencode-go"]["enabled"], True)
        self.assertEqual(by_id["deepseek"]["enabled"], False)
        self.assertEqual(by_id["deepseek"]["status"], "disabled")
        for s in services:
            for key in ("provider", "account_id", "account", "enabled",
                        "status", "records"):
                self.assertIn(key, s)
            self.assertIsInstance(s["records"], list)
        # Without credentials the enabled providers must fail gracefully.
        self.assertEqual(by_id["opencode-go"]["status"], "error")
        self.assertIn("credential", by_id["opencode-go"]["error"].lower())

    def test_services_provider_filter(self):
        self.post("/api/refresh")
        data = self.assert_envelope_ok(
            self.get("/api/services?provider=deepseek"))
        self.assertEqual(len(data["services"]), 1)
        self.assertEqual(data["services"][0]["provider"], "deepseek")

    def test_services_unknown_provider_404(self):
        self.assert_envelope_error(
            self.get("/api/services?provider=nope"), 404, "NOT_FOUND")

    def test_services_never_leak_credentials(self):
        data = self.assert_envelope_ok(self.get("/api/services"))
        text = json.dumps(data)
        for key in _CRED_ENV_KEYS:
            self.assertNotIn(key.lower(), text)
        self.assertNotIn("sk-", text)
        self.assertNotIn("eyJ", text)


class StatisticsTest(ApiTestBase):
    def test_statistics_shape(self):
        self.post("/api/refresh")
        data = self.assert_envelope_ok(self.get("/api/statistics"))
        summary = data["summary"]
        self.assertEqual(summary["services_registered"], 6)
        self.assertEqual(summary["services_enabled"], 2)
        self.assertEqual(summary["provider_failures"], 2)
        self.assertEqual(summary["records_total"], 0)
        self.assertEqual(summary["service_status"]["error"], 2)
        self.assertEqual(summary["service_status"]["disabled"], 4)
        self.assertIn("worst_remaining_percent", data["usage"])
        self.assertIn("lowest_balance", data["usage"])
        self.assertEqual(len(data["by_provider"]), 6)

    def test_statistics_with_records(self):
        service = self.app.state.service
        records = [
            UsageRecord(provider="opencode-go", account="OpenCode Go",
                        resource="5h", percentage=80.0,
                        remaining=20.0),
            UsageRecord(provider="deepseek", account="DeepSeek",
                        resource="balance", remaining=5.0,
                        meta={"currency": "CNY"}),
        ]
        service._monitor = _FakeMonitor(records)  # noqa: SLF001 - test hook
        self.post("/api/refresh")
        data = self.assert_envelope_ok(self.get("/api/statistics"))
        self.assertEqual(data["summary"]["records_total"], 2)
        self.assertEqual(data["usage"]["worst_remaining_percent"]
                         ["remaining_percent"], 20.0)
        self.assertEqual(data["usage"]["lowest_balance"]["remaining"], 5.0)


class SettingsTest(ApiTestBase):
    def test_settings_get_defaults(self):
        data = self.assert_envelope_ok(self.get("/api/settings"))
        self.assertEqual(data["language"], "zh")
        self.assertEqual(data["display_mode"], "bar")
        self.assertIn("opencode-go.5h", data["thresholds"])
        self.assertIn("accounts", data)

    def test_settings_put_partial_update(self):
        data = self.assert_envelope_ok(self.put("/api/settings", {
            "display_mode": "percent",
            "thresholds": {"opencode-go.5h": 15.0},
            "alert_cooldown_minutes": 10,
        }))
        self.assertEqual(data["display_mode"], "percent")
        self.assertEqual(data["thresholds"]["opencode-go.5h"], 15.0)
        self.assertEqual(data["alert_cooldown_minutes"], 10)
        # Unrelated fields untouched.
        self.assertEqual(data["language"], "zh")
        # Persisted: a fresh read returns the same values.
        again = self.assert_envelope_ok(self.get("/api/settings"))
        self.assertEqual(again["display_mode"], "percent")

    def test_settings_put_unknown_field_rejected(self):
        error = self.assert_envelope_error(
            self.put("/api/settings", {"api_key": "SECRET-123"}), 422,
            "VALIDATION_ERROR")
        self.assertIsNotNone(error.get("details"))

    def test_settings_put_invalid_refresh_interval(self):
        self.assert_envelope_error(
            self.put("/api/settings", {"refresh_interval": 1.0}), 422,
            "VALIDATION_ERROR")

    def test_settings_put_invalid_theme(self):
        self.assert_envelope_error(
            self.put("/api/settings", {"theme": "neon"}), 422,
            "VALIDATION_ERROR")

    def test_settings_put_credentials_never_accepted(self):
        # Even a body full of credential-looking keys must be rejected and
        # the settings file must stay clean.
        self.assert_envelope_error(self.put("/api/settings", {
            "language": "en",
            "OPENCODE_GO_API_KEY": "sk-secret",
            "api_key": "sk-other",
        }), 422, "VALIDATION_ERROR")
        try:
            with open(self.settings_file, "r", encoding="utf-8") as fh:
                content = fh.read()
        except FileNotFoundError:
            content = ""
        self.assertNotIn("sk-secret", content)
        self.assertNotIn("sk-other", content)

    def test_settings_put_accounts_reconcile(self):
        data = self.assert_envelope_ok(self.put("/api/settings", {
            "accounts": [
                {"provider": "opencode-go", "id": "work",
                 "name": "Work Go", "enabled": True},
                {"provider": "opencode-go", "id": "main",
                 "name": "Main Go", "enabled": False},
            ],
        }))
        accounts = {(a["provider"], a["id"]): a for a in data["accounts"]}
        self.assertIn(("opencode-go", "work"), accounts)
        self.assertEqual(accounts[("opencode-go", "work")]["name"], "Work Go")
        self.assertEqual(accounts[("opencode-go", "main")]["enabled"], False)
        # Rename via PUT is reflected.
        data = self.assert_envelope_ok(self.put("/api/settings", {
            "accounts": [{"provider": "opencode-go", "id": "work",
                          "name": "Renamed"}],
        }))
        accounts = {(a["provider"], a["id"]): a for a in data["accounts"]}
        self.assertEqual(accounts[("opencode-go", "work")]["name"], "Renamed")
        self.assertEqual(len(accounts), 1, "main was removed by reconcile")

    def test_settings_put_duplicate_account_rejected(self):
        self.assert_envelope_error(self.put("/api/settings", {
            "accounts": [
                {"provider": "opencode-go", "id": "a"},
                {"provider": "opencode-go", "id": "a"},
            ],
        }), 400, "VALIDATION_ERROR")


class AlertsTest(ApiTestBase):
    def test_alerts_empty_shape(self):
        data = self.assert_envelope_ok(self.get("/api/alerts"))
        self.assertEqual(data["enabled"], True)
        self.assertEqual(data["active"], [])
        self.assertEqual(data["history"], [])

    def test_alerts_after_below_threshold_refresh(self):
        service = self.app.state.service
        service._monitor = _FakeMonitor([  # noqa: SLF001 - test hook
            UsageRecord(provider="opencode-go", account="OpenCode Go",
                        resource="5h", percentage=90.0, remaining=10.0),
        ])
        self.post("/api/refresh")
        data = self.assert_envelope_ok(self.get("/api/alerts"))
        self.assertEqual(len(data["active"]), 1)
        alert = data["active"][0]
        self.assertEqual(alert["provider"], "opencode-go")
        self.assertEqual(alert["resource"], "5h")
        self.assertEqual(alert["kind"], "numeric")
        self.assertEqual(alert["value"], 10.0)
        self.assertEqual(len(data["history"]), 1)

    def test_alerts_disabled_master_switch(self):
        self.assert_envelope_ok(self.put("/api/settings",
                                         {"alerts_enabled": False}))
        data = self.assert_envelope_ok(self.get("/api/alerts"))
        self.assertEqual(data["enabled"], False)


class RefreshTest(ApiTestBase):
    def test_refresh_returns_summary(self):
        data = self.assert_envelope_ok(self.post("/api/refresh"))
        self.assertIn("records", data)
        self.assertIn("failures", data)
        self.assertEqual(data["failures"], 2)  # no creds -> 2 failures
        info = self.app.state.service.refresh_info()
        self.assertEqual(info["refresh_count"], 1)

    def test_refresh_busy_conflict(self):
        service = self.app.state.service
        service._busy = True  # noqa: SLF001 - simulate in-flight refresh
        try:
            self.assert_envelope_error(self.post("/api/refresh"), 409,
                                       "CONFLICT")
        finally:
            service._busy = False


class _FakeMonitor:
    """Stands in for usage_monitor.Monitor to feed deterministic records."""

    def __init__(self, records, failures=()):
        self.records = list(records)
        self.failures = list(failures)

    def run(self):
        return list(self.records), list(self.failures)


if __name__ == "__main__":
    unittest.main()
