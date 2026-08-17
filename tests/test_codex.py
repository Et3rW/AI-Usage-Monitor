"""Unit tests: ChatGPT Codex usage provider.

Covers the verified /backend-api/codex/usage parsing (rate-limit windows +
credits), all three credential forms (access token / session cookie / Codex
CLI auth.json — nested and flat), the automatic token refresh flow
(client id derived from the id_token aud), and registry wiring.
"""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from usage_monitor.http import HttpError
from usage_monitor.models import ProviderFailure
from usage_monitor.providers import provider_info
from usage_monitor.providers.codex import (
    CHATGPT_APP_CLIENT_ID,
    SESSION_URL,
    USAGE_URL,
    CodexProvider,
    _normalize_session_token,
    derive_client_id,
    update_codex_auth,
)

# Live response shape (2026-08-15, recon/codex_usage_sample.json).
SAMPLE = {
    "user_id": "user-abc",
    "account_id": "",
    "email": "someone@example.com",
    "plan_type": "go",
    "rate_limit": {
        "allowed": True,
        "limit_reached": False,
        "primary_window": {
            "used_percent": 12.5,
            "limit_window_seconds": 2592000,
            "reset_after_seconds": 2591999,
            "reset_at": 1789139776,
        },
        "secondary_window": None,
    },
    "code_review_rate_limit": None,
    "additional_rate_limits": None,
    "credits": {
        "has_credits": False,
        "unlimited": False,
        "overage_limit_reached": False,
        "balance": None,
        "approx_local_messages": None,
        "approx_cloud_messages": None,
    },
    "spend_control": {"reached": False, "individual_limit": None},
    "rate_limit_reached_type": {"type": "rate_limit_reached",
                                "details": "default"},
    "rate_limit_upsell": {"title": "You're out of Codex messages",
                          "reset_at": 1789139776},
    "promo": None,
    "rate_limit_reset_credits": {"available_count": 0,
                                 "applicable_available_count": 0},
}

SAMPLE_EXHAUSTED = {
    "user_id": "user-abc",
    "plan_type": "go",
    "rate_limit": {
        "allowed": False,
        "limit_reached": True,
        "primary_window": {
            "used_percent": 100,
            "limit_window_seconds": 2592000,
            "reset_after_seconds": 2316428,
            "reset_at": 1789139776,
        },
        "secondary_window": None,
    },
    "credits": {"has_credits": False, "unlimited": False,
                "overage_limit_reached": False, "balance": None},
}

ID_TOKEN = ("eyJhbGciOiJSUzI1NiJ9."
            "eyJhdWQiOiJhcHBfRU1vYW1FRVo3M2YwQ2tYYVhwN2hyYW5uIn0."
            "signature")


def _fresh(provider: CodexProvider) -> CodexProvider:
    provider._cache = type(provider._cache)(None)  # noqa: SLF001
    return provider


class CodexProviderTest(unittest.TestCase):
    def setUp(self):
        self.provider = _fresh(CodexProvider())
        self._cred = patch.object(self.provider, "get_credential",
                                  return_value="eyJhbGciOiJIUzI1NiJ9.test")
        self._cred.start()
        self.addCleanup(self._cred.stop)

    # -- parsing ----------------------------------------------------------
    @patch("usage_monitor.providers.codex.http_get_json")
    def test_parse_sample(self, http_get_json):
        http_get_json.return_value = SAMPLE
        records = self.provider.fetch()
        self.assertEqual([r.resource for r in records],
                         ["primary", "secondary"])
        primary, secondary = records
        self.assertEqual(primary.provider, "codex")
        self.assertEqual(primary.used, 12.5)
        self.assertEqual(primary.limit, 100.0)
        self.assertEqual(primary.remaining, 87.5)
        self.assertEqual(primary.percentage, 12.5)
        self.assertEqual(primary.status, "ok")
        self.assertEqual(
            primary.reset_at,
            datetime(2026, 9, 11, 15, 16, 16, tzinfo=timezone.utc))
        self.assertEqual(primary.meta["plan_type"], "go")
        self.assertEqual(primary.meta["limit_window_seconds"], 2592000.0)
        self.assertFalse(primary.meta["limit_reached"])
        # secondary window is null -> unavailable, not fabricated
        self.assertEqual(secondary.status, "unavailable")
        self.assertIn("secondary", secondary.error)
        # no credits record when the API exposes no numeric balance
        self.assertEqual(len(records), 2)
        url = http_get_json.call_args[0][0]
        self.assertEqual(url, USAGE_URL)
        headers = http_get_json.call_args.kwargs["headers"]
        self.assertEqual(headers["Authorization"],
                         "Bearer eyJhbGciOiJIUzI1NiJ9.test")
        self.assertEqual(headers["oai-language"], "en-US")
        self.assertTrue(headers["oai-device-id"])

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_limit_reached_is_warning(self, http_get_json):
        http_get_json.return_value = SAMPLE_EXHAUSTED
        records = self.provider.fetch()
        primary = records[0]
        self.assertEqual(primary.percentage, 100.0)
        self.assertEqual(primary.remaining, 0.0)
        self.assertEqual(primary.status, "warning")
        self.assertIn("rate limit reached", primary.error)

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_secondary_window_when_present(self, http_get_json):
        sample = json.loads(json.dumps(SAMPLE))
        sample["rate_limit"]["secondary_window"] = {
            "used_percent": 40.0,
            "limit_window_seconds": 604800,
            "reset_after_seconds": 86400,
            "reset_at": 1787328000,
        }
        http_get_json.return_value = sample
        records = self.provider.fetch()
        secondary = records[1]
        self.assertEqual(secondary.status, "ok")
        self.assertEqual(secondary.percentage, 40.0)
        self.assertEqual(secondary.remaining, 60.0)
        self.assertEqual(secondary.meta["limit_window_seconds"], 604800.0)

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_credits_record_when_balance_present(self, http_get_json):
        sample = json.loads(json.dumps(SAMPLE))
        sample["credits"] = {"has_credits": True, "unlimited": False,
                             "overage_limit_reached": False,
                             "balance": 42.5,
                             "approx_local_messages": 1,
                             "approx_cloud_messages": 2}
        http_get_json.return_value = sample
        records = self.provider.fetch()
        self.assertEqual([r.resource for r in records],
                         ["primary", "secondary", "credits"])
        credits = records[2]
        self.assertEqual(credits.remaining, 42.5)
        self.assertEqual(credits.meta["currency"], "USD")
        self.assertTrue(credits.meta["has_credits"])

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_missing_rate_limit_is_provider_error(self, http_get_json):
        http_get_json.return_value = {"plan_type": "go"}
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("no rate-limit data", str(cm.exception))

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_non_json_shape(self, http_get_json):
        http_get_json.return_value = "<html>error</html>"
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("unexpected response", str(cm.exception))

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_missing_window_becomes_unavailable(self, http_get_json):
        http_get_json.return_value = {"plan_type": "go",
                                      "rate_limit": {"limit_reached": False}}
        records = self.provider.fetch()
        self.assertEqual(records[0].status, "unavailable")
        self.assertIn("primary", records[0].error)

    # -- credentials ------------------------------------------------------
    @patch("usage_monitor.providers.codex.http_get_json")
    def test_session_token_exchange(self, http_get_json):
        http_get_json.side_effect = [
            {"accessToken": "eyJexchanged", "user": {"name": "x"}},
            SAMPLE,
        ]
        with patch.object(self.provider, "get_credential",
                          return_value="cookie-value-123"):
            records = self.provider.fetch()
        self.assertEqual(records[0].percentage, 12.5)
        self.assertEqual(http_get_json.call_count, 2)
        session_call, usage_call = http_get_json.call_args_list
        self.assertEqual(session_call[0][0], SESSION_URL)
        self.assertEqual(
            session_call.kwargs["headers"]["Cookie"],
            "__Secure-next-auth.session-token=cookie-value-123")
        self.assertEqual(
            usage_call.kwargs["headers"]["Authorization"],
            "Bearer eyJexchanged")

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_session_token_full_cookie_string(self, http_get_json):
        http_get_json.side_effect = [{"accessToken": "eyJex"}, SAMPLE]
        with patch.object(self.provider, "get_credential",
                          return_value="__Secure-next-auth.session-token="
                                       "abc123; Path=/; HttpOnly"):
            self.provider.fetch()
        self.assertEqual(
            http_get_json.call_args_list[0].kwargs["headers"]["Cookie"],
            "__Secure-next-auth.session-token=abc123")

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_session_exchange_invalid(self, http_get_json):
        http_get_json.return_value = {}
        with patch.object(self.provider, "get_credential",
                          return_value="stale-cookie"):
            with self.assertRaises(Exception) as cm:
                self.provider.fetch()
        self.assertIn("session token is invalid", str(cm.exception))

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_auth_file_fallback(self, http_get_json):
        """No explicit credential: ~/.codex/auth.json is used directly."""
        http_get_json.return_value = SAMPLE
        with patch.object(self.provider, "get_credential", return_value=None), \
                patch("usage_monitor.providers.codex.load_codex_auth",
                      return_value={"auth_mode": "chatgpt",
                                    "tokens": {
                                        "access_token": "eyJfrom-file",
                                        "refresh_token": "rt-file",
                                        "id_token": ID_TOKEN,
                                    }}):
            records = self.provider.fetch()
        self.assertEqual(records[0].percentage, 12.5)
        self.assertEqual(
            http_get_json.call_args.kwargs["headers"]["Authorization"],
            "Bearer eyJfrom-file")

    def test_missing_credential(self):
        with patch.object(self.provider, "get_credential",
                          return_value=None), \
                patch("usage_monitor.providers.codex.load_codex_auth",
                      return_value=None):
            with self.assertRaises(Exception) as cm:
                self.provider.fetch()
        self.assertIn("missing credential", str(cm.exception))

    # -- token refresh ----------------------------------------------------
    @patch("usage_monitor.providers.codex.http_get_json")
    @patch("usage_monitor.providers.codex.http_post_json")
    @patch("usage_monitor.providers.codex.update_codex_auth")
    def test_401_triggers_refresh_and_retry(self, update, http_post,
                                            http_get):
        http_get.side_effect = [
            HttpError(401, '{"detail":"Unauthorized"}', USAGE_URL),
            SAMPLE,
        ]
        http_post.return_value = (200, {"access_token": "eyJnew",
                                        "refresh_token": "rt-new",
                                        "id_token": "id-new"})
        with patch.object(self.provider, "get_credential", return_value=None), \
                patch("usage_monitor.providers.codex.load_codex_auth",
                      return_value={"tokens": {
                          "access_token": "eyJold",
                          "refresh_token": "rt-old",
                          "id_token": ID_TOKEN,
                      }}):
            records = self.provider.fetch()
        self.assertEqual(records[0].percentage, 12.5)
        self.assertEqual(http_get.call_count, 2)
        self.assertEqual(
            http_get.call_args_list[1].kwargs["headers"]["Authorization"],
            "Bearer eyJnew")
        # refresh used the client id derived from the id_token aud
        url, payload = http_post.call_args[0]
        self.assertEqual(url, "https://auth.openai.com/oauth/token")
        self.assertEqual(payload, {"client_id": CHATGPT_APP_CLIENT_ID,
                                   "grant_type": "refresh_token",
                                   "refresh_token": "rt-old"})
        # refreshed tokens are written back to auth.json
        update.assert_called_once_with({"access_token": "eyJnew",
                                        "refresh_token": "rt-new",
                                        "id_token": "id-new"})

    @patch("usage_monitor.providers.codex.http_get_json")
    @patch("usage_monitor.providers.codex.http_post_json")
    def test_refresh_rejected_surfaces_auth_error(self, http_post,
                                                  http_get):
        http_get.side_effect = [
            HttpError(401, '{"detail":"Unauthorized"}', USAGE_URL)]
        http_post.return_value = (400, {"error": "invalid_grant"})
        with patch.object(self.provider, "get_credential", return_value=None), \
                patch("usage_monitor.providers.codex.load_codex_auth",
                      return_value={"tokens": {
                          "access_token": "eyJold",
                          "refresh_token": "rt-old"}}):
            with self.assertRaises(Exception) as cm:
                self.provider.fetch()
        self.assertIn("token refresh failed", str(cm.exception))
        self.assertIn("codex login", str(cm.exception))

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_401_without_refresh_token(self, http_get_json):
        http_get_json.side_effect = HttpError(401, "nope", USAGE_URL)
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("authentication failed", str(cm.exception))

    @patch("usage_monitor.providers.codex.http_get_json")
    def test_other_http_errors(self, http_get_json):
        http_get_json.side_effect = HttpError(502, "bad gateway", USAGE_URL)
        with self.assertRaises(Exception) as cm:
            self.provider.fetch()
        self.assertIn("upstream error", str(cm.exception))

    # -- security / plumbing ----------------------------------------------
    @patch("usage_monitor.providers.codex.http_get_json")
    def test_records_never_contain_credential(self, http_get_json):
        http_get_json.return_value = SAMPLE
        records = self.provider.fetch()
        blob = json.dumps([r.to_dict() for r in records], ensure_ascii=False)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9.test", blob)

    def test_run_wraps_failure(self):
        with patch.object(self.provider, "fetch",
                          side_effect=RuntimeError("boom")):
            result = self.provider.run()
        self.assertIsInstance(result, ProviderFailure)
        self.assertIn("boom", result.error)

    def test_normalize_session_token(self):
        self.assertEqual(_normalize_session_token("abc"), "abc")
        self.assertEqual(
            _normalize_session_token("__Secure-next-auth.session-token=xyz"),
            "xyz")
        self.assertEqual(
            _normalize_session_token(
                "__Secure-next-auth.session-token=xyz; Path=/; Secure"),
            "xyz")
        self.assertEqual(_normalize_session_token(""), "")

    def test_derive_client_id(self):
        auth = {"tokens": {"id_token": ID_TOKEN}}
        self.assertEqual(derive_client_id(auth), CHATGPT_APP_CLIENT_ID)
        auth_list = {"tokens": {"id_token":
                                "eyJhbGciOiJSUzI1NiJ9."
                                "eyJhdWQiOlsiaWQxIiwiaWQyIl19."
                                "sig"}}
        self.assertEqual(derive_client_id(auth_list), "id1")
        self.assertIsNone(derive_client_id(None))
        self.assertIsNone(derive_client_id({"tokens": {}}))
        self.assertIsNone(derive_client_id(
            {"tokens": {"id_token": "not-a-jwt"}}))


class CodexAuthFileTest(unittest.TestCase):
    def _tmp_path(self) -> str:
        return os.path.join(os.path.dirname(__file__),
                            "_aum_codex_auth_test.json")

    def tearDown(self):
        try:
            os.remove(self._tmp_path())
        except OSError:
            pass

    def test_update_codex_auth_preserves_other_keys(self):
        path = self._tmp_path()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"auth_mode": "chatgpt", "OPENAI_API_KEY": None,
                       "tokens": {"access_token": "old"},
                       "extra": {"keep": True}}, fh)
        with patch("usage_monitor.providers.codex._codex_auth_path",
                   return_value=path):
            self.assertTrue(update_codex_auth(
                {"access_token": "new", "refresh_token": "rt2"}))
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["tokens"]["access_token"], "new")
        self.assertEqual(data["tokens"]["refresh_token"], "rt2")
        self.assertEqual(data["extra"], {"keep": True})
        self.assertEqual(data["auth_mode"], "chatgpt")
        self.assertIn("last_refresh", data)

    def test_update_codex_auth_flat_shape(self):
        path = self._tmp_path()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"auth_mode": "chatgpt",
                       "CHATGPT_ACCESS_TOKEN": "old"}, fh)
        with patch("usage_monitor.providers.codex._codex_auth_path",
                   return_value=path):
            self.assertTrue(update_codex_auth(
                {"access_token": "new", "refresh_token": "rt2"}))
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["CHATGPT_ACCESS_TOKEN"], "new")
        self.assertEqual(data["CHATGPT_OAUTH_REFRESH_TOKEN"], "rt2")

    def test_update_codex_auth_missing_file(self):
        path = os.path.join(os.path.dirname(__file__),
                            "_aum_codex_auth_missing.json")
        try:
            with patch("usage_monitor.providers.codex._codex_auth_path",
                       return_value=path):
                self.assertFalse(update_codex_auth({"access_token": "new"}))
        finally:
            try:
                os.remove(path)
            except OSError:
                pass


class CodexRegistryTest(unittest.TestCase):
    def test_registered_with_opt_in_defaults(self):
        info = provider_info()
        self.assertIn("codex", info)
        self.assertEqual(info["codex"]["name"], "ChatGPT Codex")
        self.assertFalse(info["codex"]["default_enabled"])
        self.assertEqual(dict(info["codex"]["resources"]),
                         {"primary": "percent", "secondary": "percent",
                          "credits": "money"})
        for window in ("primary", "secondary"):
            self.assertIn(window, info["codex"]["threshold_defaults"])
        self.assertIn("credits", info["codex"]["threshold_defaults"])
        self.assertIn("CODEX_ACCESS_TOKEN", info["codex"]["env_keys"])


if __name__ == "__main__":
    unittest.main()
