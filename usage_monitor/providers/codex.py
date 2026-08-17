"""ChatGPT Codex usage provider (ChatGPT Codex / Go plan quota).

Data source — verified live 2026-08-15 (see recon/EVIDENCE.md): the same
endpoint the official Codex CLI's ``account/usage/read`` uses:

    GET https://chatgpt.com/backend-api/codex/usage
    Authorization: Bearer <chatgpt access token>
    oai-language: en-US
    -> 200 application/json
    {
      "plan_type": "go",
      "rate_limit": {
        "allowed": false,
        "limit_reached": true,
        "primary_window": {
          "used_percent": 100,          // percent consumed
          "limit_window_seconds": 2592000,  // window length (30 days on Go)
          "reset_after_seconds": 2316428,   // seconds until reset
          "reset_at": 1789139776            // epoch seconds, window reset
        },
        "secondary_window": null        // optional second window
      },
      "credits": {
        "has_credits": false, "unlimited": false,
        "overage_limit_reached": false, "balance": null, ...
      },
      "spend_control": {...}, "rate_limit_upsell": {...}, ...
    }

Records:
- ``primary``   — the plan's main usage window (percent consumed + reset).
- ``secondary`` — optional second window, when the API exposes one.
- ``credits``   — paid-credit balance (money, USD), only when the API
  exposes a numeric balance (the Go plan has none).

The API reports the consumed percent per window; used/limit/remaining are
derived in percent-units (like OpenCode Go) — no invented figures.

Authentication — three supported forms, first found wins:

1. an explicit credential (Settings → Accounts, ``AUM_CODEX_<ACCOUNT>_KEY``,
   or the legacy env vars ``CODEX_ACCESS_TOKEN`` / ``CODEX_SESSION_TOKEN`` /
   ``CHATGPT_SESSION_TOKEN`` / ``OPENAI_API_KEY``):
   - a ChatGPT *access token* (JWT, starts with ``eyJ``) or a ChatGPT-bound
     API key (``sk-...``) is used directly as the Bearer token;
   - anything else is treated as the ``__Secure-next-auth.session-token``
     browser cookie and exchanged for an access token via
     GET https://chatgpt.com/api/auth/session;
2. the official Codex CLI login (``~/.codex/auth.json``, ``auth_mode:
   "chatgpt"``).  Both file shapes are accepted:
   - nested: ``tokens.access_token`` / ``tokens.refresh_token`` (codex CLI)
   - flat:   ``CHATGPT_ACCESS_TOKEN`` / ``CHATGPT_OAUTH_REFRESH_TOKEN``
   ``tokens.refresh_token`` is used to transparently refresh the access
   token when it expires; refreshed tokens are written back to auth.json
   (atomically) so the Codex CLI stays in sync.

The refresh flow POSTs to the same OAuth token endpoint the official Codex
CLI uses (https://auth.openai.com/oauth/token).  The client id is derived
from the ``aud`` claim of the stored id_token (verified: refresh with it
succeeds and the new token is accepted by the usage endpoint); fallback
constants and a per-config override (``providers.codex.refresh_client_id``)
cover other login methods / future changes.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from ..base import Provider, ProviderError
from ..http import HttpError, http_get_json, http_post_json
from ..models import UsageRecord

log = logging.getLogger(__name__)

BASE_URL = "https://chatgpt.com"
SESSION_URL = f"{BASE_URL}/api/auth/session"
USAGE_URL = f"{BASE_URL}/backend-api/codex/usage"
OAUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"

# OAuth client ids for the ChatGPT login.  The runtime default is derived
# from the id_token ``aud`` claim; these are stable fallbacks for the token
# refresh flow.  Overridable via config.
CHATGPT_APP_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
CODEX_CLIENT_ID = "pdlvIX0XRLA9nR6sLvm6b3BBrU5J3ZSI"     # codex-rs (docs)

# Legacy credential env vars (default account only), tried in order.
ENV_KEYS = (
    "CODEX_ACCESS_TOKEN",
    "CODEX_SESSION_TOKEN",
    "CHATGPT_SESSION_TOKEN",
    "OPENAI_API_KEY",
)

_DEVICE_ID = uuid.uuid4().hex  # oai-device-id, one per process


class _AuthFailure(ProviderError):
    """Authentication failed (token rejected/expired) — retryable after a
    token refresh."""


# --------------------------------------------------------------------------
# credential sources
# --------------------------------------------------------------------------


def _codex_auth_path() -> str:
    """~/.codex/auth.json (overridable with AUM_CODEX_AUTH_FILE for tests)."""
    override = os.environ.get("AUM_CODEX_AUTH_FILE")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".codex", "auth.json")


def load_codex_auth() -> dict | None:
    """Read the official Codex CLI login file.  Never raises; returns a dict
    (possibly with an empty ``tokens`` entry) or None."""
    try:
        with open(_codex_auth_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    tokens = data.get("tokens")
    out = dict(data)
    out["tokens"] = tokens if isinstance(tokens, dict) else {}
    return out


def _auth_file_access_token(auth: dict) -> str | None:
    """Access token from either auth.json shape (nested ``tokens`` or flat
    ``CHATGPT_ACCESS_TOKEN``), or the API key fallback."""
    tokens = auth.get("tokens") or {}
    return (tokens.get("access_token")
            or auth.get("CHATGPT_ACCESS_TOKEN")
            or auth.get("OPENAI_API_KEY"))


def _auth_file_refresh_token(auth: dict) -> str | None:
    tokens = auth.get("tokens") or {}
    return tokens.get("refresh_token") or auth.get(
        "CHATGPT_OAUTH_REFRESH_TOKEN")


def update_codex_auth(updated: dict) -> bool:
    """Write back refreshed tokens to ~/.codex/auth.json (atomic replace,
    preserves every other key, keeps the shape the file already had).
    Best-effort — failures are logged, never raised."""
    path = _codex_auth_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return False
        tokens = data.get("tokens")
        if isinstance(tokens, dict):
            for key in ("access_token", "refresh_token", "id_token"):
                if updated.get(key):
                    tokens[key] = str(updated[key])
        else:
            for flat_key, src in (("CHATGPT_ACCESS_TOKEN", "access_token"),
                                  ("CHATGPT_OAUTH_REFRESH_TOKEN",
                                   "refresh_token")):
                if updated.get(src):
                    data[flat_key] = str(updated[src])
        data["last_refresh"] = datetime.now(timezone.utc).isoformat() \
            .replace("+00:00", "Z")
        tmp = path + ".aum-tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except (OSError, ValueError, TypeError) as e:  # best effort
        log.warning("could not write back refreshed Codex tokens: %s", e)
        return False


def derive_client_id(auth: dict | None) -> str | None:
    """The OAuth client id the stored tokens were issued to: the ``aud``
    claim of the id_token.  Verified: refreshing with it succeeds."""
    if not auth:
        return None
    tokens = auth.get("tokens") or {}
    id_token = tokens.get("id_token") or auth.get("CHATGPT_ID_TOKEN")
    if not id_token:
        return None
    try:
        payload = str(id_token).split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError, TypeError, json.JSONDecodeError):
        return None
    aud = claims.get("aud")
    if isinstance(aud, list):
        aud = aud[0] if aud else None
    return aud if isinstance(aud, str) and aud else None


def _normalize_session_token(value: str) -> str:
    """Accept either the raw cookie value or a full
    ``__Secure-next-auth.session-token=...`` (or cookie header) fragment."""
    v = str(value).strip().strip('"').strip("'")
    if "session-token=" not in v:
        return v
    for part in v.split(";"):
        part = part.strip()
        if part.startswith("__Secure-next-auth.session-token="):
            return part.split("=", 1)[1].strip()
    return v.split("=", 1)[1].strip()


def _looks_like_bearer(value: str) -> bool:
    v = str(value).strip()
    return v.startswith("eyJ") or v.startswith("sk-")


def exchange_session_token(cookie: str, *, timeout: float, max_retries: int,
                           backoff_base: float, backoff_jitter: float,
                           max_backoff: float) -> str:
    """Exchange a ChatGPT session cookie for an access token via the
    official /api/auth/session endpoint."""
    cookie = _normalize_session_token(cookie)
    if not cookie:
        raise ProviderError("session token is empty")
    try:
        data = http_get_json(
            SESSION_URL,
            headers={
                "Cookie": f"__Secure-next-auth.session-token={cookie}",
                "oai-language": "en-US",
            },
            timeout=timeout,
            max_retries=max_retries,
            backoff_base=backoff_base,
            backoff_jitter=backoff_jitter,
            max_backoff=max_backoff,
        )
    except HttpError as e:
        raise ProviderError(
            f"session exchange failed (HTTP {e.status}): {e.body[:160]}"
        ) from e
    if not isinstance(data, dict) or not data.get("accessToken"):
        raise ProviderError(
            "session exchange failed: the ChatGPT session token is invalid "
            "or expired — re-login to chatgpt.com and copy the fresh "
            "__Secure-next-auth.session-token cookie"
        )
    return str(data["accessToken"])


def refresh_tokens(refresh_token: str, client_id: str, *,
                   timeout: float, max_retries: int, backoff_base: float,
                   backoff_jitter: float, max_backoff: float) -> dict | None:
    """Refresh the ChatGPT access token via the official OAuth token
    endpoint (same flow the Codex CLI uses).  Returns {access_token,
    refresh_token?, id_token?} or None on any failure."""
    try:
        status, body = http_post_json(
            OAUTH_TOKEN_URL,
            {"client_id": client_id, "grant_type": "refresh_token",
             "refresh_token": refresh_token},
            headers={"Content-Type": "application/json",
                     "oai-language": "en-US"},
            timeout=timeout,
            max_retries=max_retries,
            backoff_base=backoff_base,
            backoff_jitter=backoff_jitter,
            max_backoff=max_backoff,
        )
    except Exception as e:  # noqa: BLE001 - refresh is best-effort
        log.debug("token refresh request failed: %s", e)
        return None
    if not (200 <= status < 300) or not isinstance(body, dict):
        log.debug("token refresh rejected (HTTP %s)", status)
        return None
    access = body.get("access_token")
    if not access:
        return None
    out: dict[str, str] = {"access_token": str(access)}
    for key in ("refresh_token", "id_token"):
        if body.get(key):
            out[key] = str(body[key])
    return out


# --------------------------------------------------------------------------
# response parsing
# --------------------------------------------------------------------------


def _to_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _epoch_to_dt(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _window_record(provider: Provider, resource: str, desc: str,
                   win: dict | None, *, limit_reached: bool,
                   plan_type: str) -> UsageRecord:
    """One rate-limit window record (primary/secondary)."""
    if not isinstance(win, dict):
        return UsageRecord(
            provider=provider.name,
            account=provider.account_name,
            account_id=provider.account_id,
            resource=resource,
            status="unavailable",
            error=f"window '{resource}' missing from response",
            meta={"description": desc, "plan_type": plan_type,
                  "source": USAGE_URL},
        )
    percent = _to_float(win.get("used_percent"))
    window_seconds = _to_float(win.get("limit_window_seconds"))
    reset_at = _epoch_to_dt(win.get("reset_at"))

    status = "ok"
    error = None
    if percent is None:
        status = "warning"
        error = "used_percent missing from response"
    elif percent >= 100 or limit_reached:
        status = "warning"
        error = ("rate limit reached (usage window exhausted; requests are "
                 "blocked until the window resets)"
                 if limit_reached else "usage window exhausted")

    # The API reports only the consumed percent; derive the standard shape
    # in percent-units without inventing figures.
    used = percent
    limit = 100.0 if percent is not None else None
    remaining = (100.0 - percent) if percent is not None else None

    meta = {
        "description": desc,
        "plan_type": plan_type,
        "limit_reached": bool(limit_reached),
        "source": USAGE_URL,
    }
    if window_seconds is not None:
        meta["limit_window_seconds"] = window_seconds
    return UsageRecord(
        provider=provider.name,
        account=provider.account_name,
        account_id=provider.account_id,
        resource=resource,
        used=used,
        limit=limit,
        remaining=remaining,
        percentage=percent,
        reset_at=reset_at,
        status=status,
        error=error,
        meta=meta,
    )


def _credits_record(provider: Provider, credits: dict) -> UsageRecord | None:
    """Paid-credit balance record (money, USD); None when the API exposes
    no numeric balance (e.g. the Go plan)."""
    balance = _to_float(credits.get("balance"))
    if balance is None:
        return None
    return UsageRecord(
        provider=provider.name,
        account=provider.account_name,
        account_id=provider.account_id,
        resource="credits",
        remaining=balance,
        status="ok",
        error=None,
        meta={
            "currency": "USD",
            "has_credits": bool(credits.get("has_credits")),
            "unlimited": bool(credits.get("unlimited")),
            "overage_limit_reached": bool(credits.get("overage_limit_reached")),
            "approx_local_messages": credits.get("approx_local_messages"),
            "approx_cloud_messages": credits.get("approx_cloud_messages"),
            "source": USAGE_URL,
        },
    )


def _describe_http_error(e: HttpError) -> str:
    if e.status in (401, 403):
        return (
            f"authentication failed (HTTP {e.status}): access token rejected "
            "or expired — re-run `codex login` or refresh the ChatGPT "
            "session token"
        )
    if 400 <= e.status < 500:
        return f"request rejected (HTTP {e.status}): {e.body[:160]}"
    return f"upstream error (HTTP {e.status})"


class CodexProvider(Provider):
    name = "codex"
    display_name = "ChatGPT Codex"
    env_keys = ENV_KEYS
    default_enabled = False            # opt-in: user adds the account
    default_accounts: tuple[dict, ...] = ()
    resources = (
        ("primary", "percent"),
        ("secondary", "percent"),
        ("credits", "money"),
    )
    # Alert when the remaining quota of a window drops below these percents
    # (credits: when the remaining USD balance drops below the amount).
    threshold_defaults = {"primary": 20.0, "secondary": 20.0,
                          "credits": 10.0}
    credential_hint = (
        "Uses your ChatGPT Codex/Go plan usage (chatgpt.com/backend-api/"
        "codex/usage — the same data the official Codex CLI shows).  If you "
        "already use the official Codex CLI (codex login), nothing to fill "
        "in: ~/.codex/auth.json is read and auto-refreshed automatically.  "
        "Otherwise paste the __Secure-next-auth.session-token cookie from "
        "your chatgpt.com login, or set CODEX_ACCESS_TOKEN / "
        "CODEX_SESSION_TOKEN in your environment."
    )

    def _resolve_credentials(self) -> tuple[str, str | None, str, dict | None]:
        """Return (access_token, refresh_token|None, source, auth_dict).

        source: "credential" | "session" | "codex-auth".
        """
        cred = self.get_credential()
        if cred:
            if _looks_like_bearer(cred):
                return str(cred).strip(), None, "credential", None
            token = exchange_session_token(
                cred, timeout=self.timeout, max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                backoff_jitter=self.backoff_jitter,
                max_backoff=self.max_backoff,
            )
            return token, None, "session", None
        auth = load_codex_auth()
        if auth:
            access = _auth_file_access_token(auth)
            if access:
                return str(access).strip(), _auth_file_refresh_token(auth), \
                    "codex-auth", auth
        raise ProviderError(
            "missing credential: set CODEX_ACCESS_TOKEN or "
            "CODEX_SESSION_TOKEN (or add the account in Settings → "
            "Accounts); if you use the official Codex CLI, its "
            "~/.codex/auth.json login is picked up automatically"
        )

    def _get_usage(self, token: str) -> Any:
        try:
            return http_get_json(
                USAGE_URL,
                headers={
                    "Authorization": f"Bearer {token}",
                    "oai-language": "en-US",
                    "oai-device-id": _DEVICE_ID,
                },
                timeout=self.timeout,
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                backoff_jitter=self.backoff_jitter,
                max_backoff=self.max_backoff,
            )
        except HttpError as e:
            if e.status in (401, 403):
                raise _AuthFailure(
                    f"authentication failed (HTTP {e.status}): access token "
                    "rejected or expired"
                ) from e
            raise ProviderError(_describe_http_error(e)) from e

    def _fetch_with_refresh(self, access: str, refresh: str | None,
                            source: str, auth: dict | None) -> Any:
        """GET the usage endpoint; on auth failure, try one token refresh
        (only when a refresh token is available) and retry once."""
        try:
            return self._get_usage(access)
        except _AuthFailure as e:
            if not refresh:
                raise
            client_id = (str(self._cfg.get("refresh_client_id")
                             or derive_client_id(auth)
                             or CHATGPT_APP_CLIENT_ID))
            new = refresh_tokens(
                refresh, client_id, timeout=self.timeout,
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                backoff_jitter=self.backoff_jitter,
                max_backoff=self.max_backoff,
            )
            if not new or not new.get("access_token"):
                raise ProviderError(
                    f"{e}; token refresh failed — re-run `codex login` or "
                    "refresh the ChatGPT session token"
                ) from e
            if source == "codex-auth":
                update_codex_auth(new)
            try:
                return self._get_usage(new["access_token"])
            except _AuthFailure as e2:
                raise ProviderError(
                    f"authentication failed after token refresh (HTTP "
                    f"{e2}) — re-run `codex login` or refresh the ChatGPT "
                    "session token"
                ) from e2

    def fetch(self) -> list[UsageRecord]:
        access, refresh, source, auth = self._resolve_credentials()
        data = self._fetch_with_refresh(access, refresh, source, auth)
        if not isinstance(data, dict):
            raise ProviderError(
                f"unexpected response shape from {USAGE_URL}: "
                f"{str(data)[:200]}"
            )
        plan_type = str(data.get("plan_type") or "unknown")
        rate_limit = data.get("rate_limit")
        if not isinstance(rate_limit, dict):
            raise ProviderError(
                "no rate-limit data in response from "
                f"{USAGE_URL}: {str(data)[:200]}"
            )

        limit_reached = bool(rate_limit.get("limit_reached"))
        records = [
            _window_record(
                self, "primary",
                "primary usage window (30-day rolling window on the Go plan)",
                rate_limit.get("primary_window"),
                limit_reached=limit_reached, plan_type=plan_type),
            _window_record(
                self, "secondary",
                "secondary usage window (when the plan exposes one)",
                rate_limit.get("secondary_window"),
                limit_reached=limit_reached, plan_type=plan_type),
        ]
        credits = data.get("credits")
        if isinstance(credits, dict):
            credit_record = _credits_record(self, credits)
            if credit_record is not None:
                records.append(credit_record)
        return records
