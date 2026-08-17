"""Configuration loading.

Sources (later overrides earlier):
1. built-in defaults
2. optional config file (JSON) — path via ``--config`` or ``AUM_CONFIG``
3. environment variables ``AUM_*`` (per-provider knobs)

Credentials are NEVER read from the config file: they come from env vars
or the local env file (see usage_monitor.credentials).
"""

from __future__ import annotations

import json
import os
from typing import Any

DEFAULTS: dict[str, Any] = {
    "providers": {
        "opencode-go": {
            "enabled": True,
            "cache_ttl": 300,
            "min_interval": 60,
            "timeout": 15,
            "max_retries": 3,
        },
        "opencode-zen": {
            "enabled": True,
            "cache_ttl": 300,
            "min_interval": 60,
            "timeout": 15,
            "max_retries": 3,
            # The Zen balance probe is a minimal chat request (max_tokens=1,
            # cheapest model).  Official API does not expose the balance
            # amount, so we probe at most once per this interval.
            "balance_probe_interval": 21600,  # 6h
        },
    },
    "cli": {
        "show_errors": True,
    },
    "gui": {
        "refresh_interval": 300,
        "auto_refresh": True,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _env_overrides(config: dict) -> dict:
    """Map AUM_<PROVIDER>_<KEY> env vars onto provider config."""
    for env_name, value in os.environ.items():
        if not env_name.startswith("AUM_PROVIDER_"):
            continue
        rest = env_name[len("AUM_PROVIDER_"):]
        provider, _, key = rest.partition("_")
        if not provider or not key:
            continue
        provider = provider.replace("__", "-").lower()
        config = _deep_merge(config, {"providers": {provider: {key.lower(): value}}})
    return config


def load_config(path: str | None = None) -> dict:
    config = json.loads(json.dumps(DEFAULTS))  # deep copy
    if path is None:
        path = os.environ.get("AUM_CONFIG")
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            config = _deep_merge(config, json.load(fh))
    return _env_overrides(config)
