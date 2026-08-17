"""CLI: OpenCode Usage Monitor (phase 1).

Renders the standard monitor output, e.g.:

    OpenCode Usage Monitor
    OpenCode Go
      5h       2.0% used   resets 2026-08-15 14:34:51
      Weekly   0.0% used   resets 2026-08-17 00:00:00
      Monthly  0.0% used   resets 2026-09-15 09:23:28
    OpenCode Zen
      Balance  $0.00  (insufficient)
    Updated: 2026-08-15 12:34:56

Numbers come only from the official data sources; anything the source does
not expose is shown as such instead of being invented.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime

from .config import load_config
from .models import ProviderFailure, UsageRecord
from .monitor import Monitor
from .notifier import build_notifier
from .providers import build_providers

TITLE = "OpenCode Usage Monitor"


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
    )


def _local(dt: datetime | None) -> str:
    if dt is None:
        return "-"
    try:
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OSError):  # pragma: no cover
        return dt.strftime("%Y-%m-%d %H:%M:%S")


def _fmt_money(value: float | None) -> str:
    return f"${value:,.2f}" if value is not None else "-"


def _fmt_percent(pct: float | None) -> str:
    return "-" if pct is None else f"{pct:.1f}%"


def _render_go_row(r: UsageRecord) -> str:
    label = {"5h": "5h", "weekly": "Weekly", "monthly": "Monthly"}.get(
        r.resource, r.resource
    )
    if r.percentage is None:
        return f"  {label:<8} unavailable"
    parts = [
        f"  {label:<8} {_fmt_percent(r.percentage)} used",
        f"resets {_local(r.reset_at)}",
    ]
    if r.error:
        parts.append(f"({r.error})")
    return "   ".join(parts)


def _render_generic_row(r: UsageRecord) -> str:
    """Kind-aware row for any future provider (percent / money / state)."""
    label = f"{r.resource:<10}"
    if r.percentage is not None:
        try:
            remaining = 100.0 - float(r.percentage)
            text = f"{label} {_fmt_percent(r.percentage)} used · {remaining:.0f}% left"
        except (TypeError, ValueError):  # pragma: no cover - defensive
            text = f"{label} {_fmt_percent(r.percentage)} used"
    elif r.remaining is not None:
        symbol = {"CNY": "¥", "USD": "$", "EUR": "€"}.get(
            (r.meta or {}).get("currency", "USD"), "")
        try:
            text = f"{label} {symbol}{r.remaining:,.2f} remaining"
        except (TypeError, ValueError):  # pragma: no cover - defensive
            text = f"{label} unavailable"
    else:
        text = f"{label} unavailable"
    if r.error:
        text += f"  ({r.error})"
    if r.reset_at:
        text += f"  resets {_local(r.reset_at)}"
    return text


def _render_zen_balance(r: UsageRecord) -> str:
    state = r.meta.get("balance_state", "unknown")
    if state == "insufficient":
        line = "  Balance   $0.00  (insufficient)"
    elif state == "positive":
        line = "  Balance   > $0.00  (positive; exact amount not exposed by official API)"
    else:
        line = "  Balance   unavailable"
    if r.error:
        line += f"  [{r.error}]"
    billing = r.meta.get("billing_url")
    if billing:
        line += f"\n             billing: {billing}"
    return line


def render(records: list[UsageRecord], failures: list[ProviderFailure]) -> str:
    lines = [TITLE]
    grouped: dict[tuple[str, str], list[UsageRecord]] = {}
    for r in records:
        grouped.setdefault((r.provider, r.account_id), []).append(r)

    multi_account: set[str] = set()
    for provider, _ in grouped:
        multi_account.add(provider)
    for (provider, _), recs in grouped.items():
        if sum(1 for p, _ in grouped if p == provider) == 1:
            multi_account.discard(provider)

    for (provider, account_id), recs in grouped.items():
        display = recs[0].account if recs else provider
        if provider in multi_account:
            display = f"{display}  [{account_id}]"
        lines.append(display)
        for r in recs:
            if provider in ("opencode-go", "codex"):
                lines.append(_render_go_row(r))
            elif provider == "opencode-zen":
                lines.append(_render_zen_balance(r))
            else:  # generic future providers (kind-aware)
                lines.append(_render_generic_row(r))

    for f in failures:
        lines.append(f"{f.account}  [error] {f.error}")

    if records:
        latest = max(r.updated_at for r in records)
        lines.append(f"Updated: {_local(latest)}")
    return "\n".join(lines)


def _parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        prog="aum",
        description="AI service usage / balance monitor (phase 1: OpenCode Go + Zen).",
    )
    ap.add_argument("--config", help="path to JSON config file (or $AUM_CONFIG)")
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    ap.add_argument("--watch", type=float, metavar="SECONDS",
                    help="keep running and refresh every SECONDS")
    ap.add_argument("--notifier", choices=("log", "null"), default="null",
                    help="notification sink (phase 2 adds telegram/webhook)")
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    _setup_logging(args.verbose)
    try:
        config = load_config(args.config)
    except FileNotFoundError:
        print(f"config file not found: {args.config}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"invalid config JSON: {e}", file=sys.stderr)
        return 2

    providers = build_providers(config)
    if not providers:
        print("no providers enabled", file=sys.stderr)
        return 2
    monitor = Monitor(providers)
    notifier = build_notifier(args.notifier)

    def one_run() -> int:
        records, failures = monitor.run()
        notifier.notify(records, failures)
        if args.json:
            payload = {
                "title": TITLE,
                "updated_at": max(
                    (r.updated_at.isoformat() for r in records), default=None
                ),
                "records": [r.to_dict() for r in records],
                "failures": [f.to_dict() for f in failures],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(render(records, failures))
        # 0 = ran fine (provider-level errors are displayed, not fatal);
        # 1 = every provider failed.
        return 1 if not records and failures else 0

    exit_code = one_run()
    if args.watch:
        import time

        try:
            while True:
                time.sleep(args.watch)
                one_run()
        except KeyboardInterrupt:
            print()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
