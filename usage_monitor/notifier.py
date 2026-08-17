"""Notification interface (reserved for phase 2+).

Phase 1 ships only the CLI, but every monitor run already funnels its
results through a Notifier so Telegram / webhook / desktop notifications
can be added as new notifier classes without touching the monitor or the
providers.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from .models import ProviderFailure, UsageRecord

log = logging.getLogger(__name__)


class Notifier(ABC):
    name: str = "base"

    @abstractmethod
    def notify(
        self,
        records: list[UsageRecord],
        failures: list[ProviderFailure],
    ) -> None:
        """Deliver a monitor run's results."""


class LogNotifier(Notifier):
    """Default phase-1 notifier: structured log lines."""

    name = "log"

    def notify(
        self,
        records: list[UsageRecord],
        failures: list[ProviderFailure],
    ) -> None:
        for r in records:
            if r.status == "ok":
                log.info("OK   %s/%s: %s", r.provider, r.resource, r.to_json())
            else:
                log.warning("WARN %s/%s: %s (%s)", r.provider, r.resource,
                            r.status, r.error)
        for f in failures:
            log.error("FAIL %s: %s", f.provider, f.error)


class NullNotifier(Notifier):
    name = "null"

    def notify(self, records, failures) -> None:  # noqa: D102
        pass


NOTIFIERS: dict[str, type[Notifier]] = {
    "log": LogNotifier,
    "null": NullNotifier,
}


def build_notifier(name: str | None = None) -> Notifier:
    name = name or "log"
    cls = NOTIFIERS.get(name, LogNotifier)
    return cls()
