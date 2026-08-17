"""Tests for the restored account / credential API endpoints.

Security contract: credential VALUES never appear in any API response; the
store only reports a boolean "has_credential" per account.  Writes go
straight into the local credential store (redirected to a temp file here).
"""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from api.app import create_app
from usage_monitor.credentials import credentials_path, lookup_credential_store

_CRED_ENV_KEYS = (
    "AUM_OPENCODE_GO_MAIN_KEY", "AUM_OPENCODE_ZEN_MAIN_KEY",
    "AUM_DEEPSEEK_MAIN_KEY", "AUM_OPENROUTER_MAIN_KEY",
    "AUM_MOONSHOT_MAIN_KEY", "AUM_CODEX_MAIN_KEY",
    "OPENCODE_GO_API_KEY", "OPENCODE_API_KEY", "OPENCODE_ZEN_API_KEY",
    "DEEPSEEK_API_KEY", "DEEPSEEK_KEY", "OPENROUTER_API_KEY",
    "MOONSHOT_API_KEY", "KIMI_API_KEY", "CODEX_ACCESS_TOKEN",
    "CODEX_SESSION_TOKEN", "CHATGPT_SESSION_TOKEN", "OPENAI_API_KEY",
)


class AccountsApiTest(unittest.TestCase):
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
        from usage_monitor.cache import clear_rate_limiters

        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{}")
        os.environ["AUM_SETTINGS_FILE"] = path
        self.settings_file = path
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        # A fresh credential store per test.
        if os.path.exists(credentials_path()):
            os.remove(credentials_path())
        clear_rate_limiters()
        self.app = create_app(settings_file=path, auto_refresh=False)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self._close_client)

    def _close_client(self):
        self.client.__exit__(None, None, None)

    def get(self, path, **kw):
        return self.client.get(path, **kw)

    def put(self, path, body, **kw):
        return self.client.put(path, json=body, **kw)

    def post(self, path, body=None, **kw):
        return self.client.post(path, json=body if body is not None else {}, **kw)

    def delete(self, path, **kw):
        return self.client.delete(path, **kw)

    def assert_ok(self, resp, expected_status=200):
        self.assertEqual(resp.status_code, expected_status)
        payload = resp.json()
        self.assertTrue(payload["ok"])
        return payload["data"]

    def assert_error(self, resp, expected_status, code):
        self.assertEqual(resp.status_code, expected_status)
        payload = resp.json()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], code)

    # -- tests -----------------------------------------------------------

    def test_add_account_with_credential(self):
        data = self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek",
            "id": "work",
            "name": "Work account",
            "credential": "sk-secret-abc123",
        }))
        self.assertTrue(data["has_credential"])
        # stored in the credential store, never in settings.json
        self.assertEqual(
            lookup_credential_store("AUM_DEEPSEEK_WORK_KEY"),
            "sk-secret-abc123")
        settings = self.assert_ok(self.get("/api/settings"))
        stored = [a for a in settings["accounts"]
                  if a["provider"] == "deepseek" and a["id"] == "work"]
        self.assertEqual(len(stored), 1)
        self.assertNotIn("sk-secret-abc123", json_dumps(settings))

    def test_credential_value_never_in_any_response(self):
        self.post("/api/accounts", {
            "provider": "deepseek", "id": "main",
            "credential": "sk-T0P-SECRET-VALUE",
        })
        for path in ("/api/accounts/credentials", "/api/settings",
                     "/api/services", "/api/providers", "/api/alerts"):
            resp = self.get(path)
            self.assertNotIn("T0P-SECRET-VALUE", resp.text, path)

    def test_credential_status_lists_booleans_only(self):
        self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek", "id": "a1",
        }))
        self.assert_ok(self.put(
            "/api/accounts/deepseek/a1/credential", {"value": "v1"}))
        data = self.assert_ok(self.get("/api/accounts/credentials"))
        by_key = {(c["provider"], c["account_id"]): c["has_credential"]
                  for c in data["accounts"]}
        self.assertTrue(by_key[("deepseek", "a1")])
        self.assertNotIn("v1", self.get("/api/accounts/credentials").text)

    def test_clear_credential(self):
        self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek", "id": "a2", "credential": "x",
        }))
        self.assert_ok(self.delete("/api/accounts/deepseek/a2/credential"))
        self.assertIsNone(lookup_credential_store("AUM_DEEPSEEK_A2_KEY"))

    def test_credential_on_missing_account_404(self):
        self.assert_error(
            self.put("/api/accounts/deepseek/nope/credential", {"value": "x"}),
            404, "NOT_FOUND")
        self.assert_error(
            self.delete("/api/accounts/deepseek/nope/credential"),
            404, "NOT_FOUND")

    def test_duplicate_account_400(self):
        self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek", "id": "dup",
        }))
        self.assert_error(self.post("/api/accounts", {
            "provider": "deepseek", "id": "dup",
        }), 400, "VALIDATION_ERROR")

    def test_set_active_account(self):
        self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek", "id": "one",
        }))
        self.assert_ok(self.post("/api/accounts", {
            "provider": "deepseek", "id": "two",
        }))
        self.assert_ok(self.put("/api/accounts/deepseek/two/active", {}))
        settings = self.assert_ok(self.get("/api/settings"))
        self.assertEqual(settings["active_accounts"].get("deepseek"), "two")
        self.assert_error(
            self.put("/api/accounts/deepseek/ghost/active", {}),
            404, "NOT_FOUND")

    def test_add_rolls_back_on_store_write_failure(self):
        from unittest.mock import patch

        with patch("api.routers.accounts.set_credential", return_value=False):
            self.assert_error(self.post("/api/accounts", {
                "provider": "deepseek", "id": "boom",
                "credential": "never-stored",
            }), 500, "CREDENTIAL_STORE_ERROR")
        settings = self.assert_ok(self.get("/api/settings"))
        self.assertFalse(any(a["id"] == "boom"
                            for a in settings["accounts"]))


def json_dumps(obj) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()