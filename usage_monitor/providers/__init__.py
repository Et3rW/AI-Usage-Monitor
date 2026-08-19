"""Provider registry.

Adding a new provider = adding one module under providers/ and one line
here.  Core monitoring logic is untouched.

``build_providers`` creates one Provider instance per (provider, account):
accounts come from the caller (GUI settings) or from each provider's
built-in default accounts (CLI / legacy mode).  Every instance is isolated —
one account failing never affects another.
"""

from __future__ import annotations

from ..base import Provider
from .codex import CodexProvider
from .deepseek import DeepSeekProvider
from .moonshot import MoonshotProvider
from .opencode_go import OpenCodeGoProvider
from .opencode_zen import OpenCodeZenProvider
from .openai import OpenAIProvider
from .openrouter import OpenRouterProvider

PROVIDER_CLASSES: tuple[type[Provider], ...] = (
    OpenCodeGoProvider,
    OpenCodeZenProvider,
    DeepSeekProvider,
    OpenRouterProvider,
    MoonshotProvider,
    CodexProvider,
    OpenAIProvider,
)


def provider_info() -> dict[str, dict]:
    """Registry metadata used by the settings / GUI layers."""
    out: dict[str, dict] = {}
    for cls in PROVIDER_CLASSES:
        out[cls.name] = {
            "name": cls.display_name,
            "default_enabled": bool(cls.default_enabled),
            "default_accounts": list(cls.default_accounts),
            "resources": list(cls.resources),
            "threshold_defaults": dict(cls.threshold_defaults),
            "credential_hint": cls.credential_hint,
            "env_keys": list(cls.env_keys),
        }
    return out


def _config_enabled(config: dict, cls: type[Provider],
                    accounts: list[dict] | None = None) -> bool:
    """Provider-level enabled flag.

    Precedence:
    1. an explicit ``enabled`` value in the config file (admin override wins);
    2. accounts present in the GUI settings (the user explicitly added an
       account → opt-in, even for providers that default to disabled);
    3. the provider's ``default_enabled``.
    """
    cfg = (config.get("providers") or {}).get(cls.name, {})
    if not isinstance(cfg, dict):
        cfg = {}
    if "enabled" in cfg:
        value = cfg["enabled"]
    elif accounts is not None and any(
            a.get("provider") == cls.name for a in accounts):
        value = True
    else:
        value = cls.default_enabled
    if isinstance(value, str):
        value = value.lower() not in ("false", "0", "no")
    return bool(value)


def build_providers(config: dict, accounts: list[dict] | None = None) -> list[Provider]:
    """Build provider instances.

    ``accounts``: list of {provider, id, name, enabled} — typically from
    AppSettings.accounts().  When None (CLI / legacy), each provider uses
    its built-in default accounts.
    """
    providers: list[Provider] = []
    for cls in PROVIDER_CLASSES:
        if not _config_enabled(config, cls, accounts):
            continue
        if accounts is None:
            acc_list = list(cls.default_accounts)
            if not acc_list:
                # provider opted in via config but ships no default account
                acc_list = [{"id": "main", "name": cls.display_name,
                             "enabled": True}]
        else:
            acc_list = [a for a in accounts if a.get("provider") == cls.name]
        for acc in acc_list:
            enabled = acc.get("enabled", True)
            if isinstance(enabled, str):
                enabled = enabled.lower() not in ("false", "0", "no")
            if not enabled:
                continue
            account_id = str(acc.get("id") or "main")
            account_name = str(acc.get("name") or cls.display_name)
            providers.append(cls(config, account_id=account_id,
                                 account_name=account_name))
    return providers
