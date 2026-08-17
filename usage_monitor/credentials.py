"""Local credential store + account-aware credential lookup.

Security contract (enforced by tests):
- API keys live ONLY here or in environment variables; they never enter
  settings.json, snapshots, logs or any API response.
- The store file is ``%LOCALAPPDATA%\\AIUsageMonitor\\credentials.env``
  (overridable with ``AUM_CREDENTIALS_FILE``) and its ACL is restricted to
  the current user (icacls) when possible.
- Lookup precedence (see ``Provider.get_credential``):
    1. env var ``AUM_<PROVIDER>_<ACCOUNT>_KEY``
    2. this store (same key)
    3. legacy env vars / legacy local env file — default account only.
- Values are never logged or printed.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: dict[str, str] | None = None  # name -> value memo (cleared on writes)

_LEGACY_ENV_FILES = (".env",)  # relative to the store dir / cwd, default account


def credentials_path() -> str:
    """Path of the credential store file (usually
    ``%LOCALAPPDATA%\\AIUsageMonitor\\credentials.env``)."""
    override = os.environ.get("AUM_CREDENTIALS_FILE")
    if override:
        return override
    base = (os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP")
            or str(Path.home()))
    return os.path.join(base, "AIUsageMonitor", "credentials.env")


def _read() -> dict[str, str]:
    global _cache
    if _cache is not None:
        return _cache
    path = credentials_path()
    out: dict[str, str] = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key:
                    out[key] = value
    except FileNotFoundError:
        pass
    _cache = out
    return out


def _restrict_acls(path: str) -> None:
    """Best-effort: restrict the store file to the current user (icacls)."""
    try:
        user = os.environ.get("USERNAME") or os.environ.get("USER")
        if not user:
            return
        subprocess.run(
            ["icacls", path, "/inheritance:r", f"/grant:r", f"{user}:(R,W)"],
            check=False, capture_output=True,
        )
    except Exception as exc:  # noqa: BLE001 - ACL hardening is best-effort
        log.debug("credential store ACL hardening skipped: %s", exc)


def _write_all(entries: dict[str, str]) -> bool:
    """Persist the whole store; returns False when the write fails."""
    global _cache
    path = credentials_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            for key in sorted(entries):
                fh.write(f"{key}={entries[key]}\n")
        os.replace(tmp, path)
        _restrict_acls(path)
        _cache = {k: v for k, v in entries.items() if v != ""}
        return True
    except OSError as exc:
        log.warning("credential store write failed: %s", exc)
        return False


def clear_cache() -> None:
    """Drop the in-memory memo (used by tests and after manual edits)."""
    global _cache
    with _lock:
        _cache = None


# -- public API ------------------------------------------------------------

def lookup_credential_store(name: str) -> str | None:
    """Value of ``name`` in the local store, or None when absent."""
    with _lock:
        return _read().get(name)


def has_credential(name: str) -> bool:
    """True when the store holds a non-empty value for ``name``."""
    with _lock:
        value = _read().get(name)
        return bool(value and value.strip())


def set_credential(name: str, value: str) -> bool:
    """Store ``name`` -> ``value``.  Never logs the value.  Returns False on
    write failure (the caller may surface a user-visible error)."""
    stripped = value.strip()
    if not stripped:
        return delete_credential(name)
    with _lock:
        entries = dict(_read())
        entries[name] = stripped
        return _write_all(entries)


def delete_credential(name: str) -> bool:
    """Remove ``name`` from the store.  Returns False on write failure."""
    with _lock:
        entries = dict(_read())
        if name not in entries:
            return True
        del entries[name]
        return _write_all(entries)


def lookup_env_file(name: str) -> str | None:
    """Legacy lookup: read ``name`` from a plain local ``.env`` file (default
    account only).  Candidate files: ``<store dir>/.env``, then cwd/.env."""
    candidates = [
        os.path.join(os.path.dirname(credentials_path()), ".env"),
        os.path.join(os.getcwd(), ".env"),
    ]
    for candidate in candidates:
        try:
            with open(candidate, "r", encoding="utf-8") as fh:
                for raw in fh:
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    if key.strip() == name:
                        return value.strip().strip('"').strip("'")
        except OSError:
            continue
    return None