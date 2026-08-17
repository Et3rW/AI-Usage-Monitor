"""Pure formatting helpers for the GUI (no tkinter / no backend imports).

The Tk view only ever displays strings produced here.  All functions are
side-effect free and operate on the JSON-safe snapshot contract (dicts with
ISO-8601 timestamps), so they can be unit-tested without a display.

Snapshot record shape (see usage_monitor.gui.controller.make_snapshot):

    {provider, account, resource, used, limit, remaining, percentage,
     reset_at, updated_at, status, error, meta}
"""

from __future__ import annotations

from datetime import datetime

RESOURCE_LABELS = {
    "5h": "5h",
    "daily": "Daily",
    "weekly": "Weekly",
    "monthly": "Monthly",
    "primary": "Primary",
    "secondary": "Secondary",
    "credits": "Credits",
    "balance": "Balance",
}

STATUS_LABELS = {
    "ok": "正常",
    "warning": "警告",
    "error": "错误",
    "unavailable": "不可用",
    "disabled": "已禁用",
}


def status_colors() -> dict[str, str]:
    """Status -> color map for the *current* theme (dark or light).

    Reads the palette live (theme.STATUS_COLORS is rebound on theme
    switches), so cards / hero / quick panel always use colors tuned for
    the active surface.  Never cache the result across a theme change."""
    from . import theme as th

    return dict(th.STATUS_COLORS)


def resource_label(resource: str) -> str:
    return RESOURCE_LABELS.get(resource, resource)


def _local_str(dt: datetime | None) -> str:
    if dt is None:
        return "-"
    try:
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):  # pragma: no cover - defensive
        return dt.strftime("%Y-%m-%d %H:%M:%S")


def fmt_dt_iso(iso: str | None) -> str:
    """Format an ISO-8601 timestamp (from a snapshot) as local time."""
    if not iso:
        return "-"
    try:
        return _local_str(datetime.fromisoformat(iso))
    except (ValueError, TypeError):  # pragma: no cover - defensive
        return str(iso)


def _num(value) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return "-"


def num(value) -> str:
    """Public alias of _num (used by the detail dialog)."""
    return _num(value)


def fmt_pct(value) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return "-"


def fmt_reset(iso: str | None) -> str:
    return fmt_dt_iso(iso)


def fmt_reset_short(iso: str | None) -> str:
    """Compact reset time for the overview cards: "MM-DD HH:MM" local time."""
    if not iso:
        return "-"
    try:
        dt = datetime.fromisoformat(iso)
        return dt.astimezone().strftime("%m-%d %H:%M")
    except (ValueError, TypeError):  # pragma: no cover - defensive
        return fmt_dt_iso(iso)


def record_remaining_percent(record: dict) -> float | None:
    """Remaining quota percent (100 − percentage) of a percent-kind snapshot
    record, or None when the record carries no usable percentage.  Used by
    the overview cards and the tray quick panel for their quota bars."""
    pct = record.get("percentage")
    if pct is None:
        return None
    try:
        return max(0.0, 100.0 - float(pct))
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return None


def go_fields(record: dict) -> dict:
    """All display strings for one OpenCode Go window record (snapshot dict)."""
    return {
        "used": _num(record.get("used")),
        "total": _num(record.get("limit")),
        "remaining": _num(record.get("remaining")),
        "percentage": fmt_pct(record.get("percentage")),
        "reset": fmt_reset(record.get("reset_at")),
        "status": record.get("status", "unavailable"),
        "error": record.get("error") or "",
    }


def empty_window_fields(resource: str) -> dict:
    """Display strings for a window that produced no record (provider failed)."""
    return {
        "used": "-",
        "total": "-",
        "remaining": "-",
        "percentage": "-",
        "reset": "-",
        "status": "unavailable",
        "error": "",
    }


def zen_fields(record: dict) -> dict:
    """Display strings for the OpenCode Zen balance record (snapshot dict).

    The official API only exposes the balance *state* (see
    providers/opencode_zen.py); the GUI shows exactly that, never an
    invented amount.
    """
    meta = record.get("meta") or {}
    state = meta.get("balance_state", "unknown")
    if state == "insufficient":
        value = "$0.00"
        text = "余额不足(官方 CreditsError;充值见账单链接)"
    elif state == "positive":
        value = "> $0.00"
        text = "余额为正(官方 API 不公开精确金额)"
    else:
        value = "-"
        text = "余额状态未知"
    return {
        "value": value,
        "text": text,
        "state": state,
        "status": record.get("status", "unavailable"),
        "error": record.get("error") or "",
        "billing_url": meta.get("billing_url") or "",
    }


def empty_zen_fields() -> dict:
    return {
        "value": "-",
        "text": "余额状态未知",
        "state": "unknown",
        "status": "unavailable",
        "error": "",
        "billing_url": "",
    }


# --------------------------------------------------------------------------
# account-level summaries (main-window cards, tray menu, quick panel)
# --------------------------------------------------------------------------

_CURRENCY_SYMBOLS = {"CNY": "¥", "USD": "$", "EUR": "€", "JPY": "¥"}


def fmt_money(value, currency: str = "CNY") -> str:
    if value is None:
        return "-"
    try:
        symbol = _CURRENCY_SYMBOLS.get(currency, f"{currency} ")
        return f"{symbol}{float(value):,.2f}"
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return "-"


def primary_metric(record: dict) -> str:
    """One-line headline for a record, kind-appropriate:
    percent -> "5h: 98% remaining"; money -> "¥110.00"; state -> balance text."""
    provider = record.get("provider", "")
    resource = record.get("resource", "")
    label = resource_label(resource)
    meta = record.get("meta") or {}
    if record.get("percentage") is not None:
        pct = record.get("percentage")
        try:
            remaining = 100.0 - float(pct)
            return f"{label}: {remaining:.0f}% left"
        except (TypeError, ValueError):  # pragma: no cover
            pass
    if provider == "deepseek" or (record.get("remaining") is not None
                                  and record.get("percentage") is None):
        currency = meta.get("currency", "CNY")
        return fmt_money(record.get("remaining"), currency)
    state = meta.get("balance_state")
    if state == "positive":
        return f"{label}: > $0.00"
    if state == "insufficient":
        return f"{label}: $0.00"
    return f"{label}: -"


def account_summary(records: list[dict]) -> dict:
    """Summary for one account: primary line + detail line + worst status."""
    if not records:
        return {"primary": "-", "detail": "", "status": "unavailable"}
    order = {"error": 0, "unavailable": 1, "warning": 2, "ok": 3}
    worst = min(records, key=lambda r: order.get(r.get("status", 4), 4))
    primary = "  ·  ".join(primary_metric(r) for r in records
                           if r.get("status") not in ("error", "unavailable"))
    if not primary:
        primary = "-"
    error = worst.get("error")
    detail = f"{worst.get('status', 'unavailable')}"
    if error:
        detail += f" — {error}"
    return {"primary": primary, "detail": detail,
            "status": worst.get("status", "unavailable")}

