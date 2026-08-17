"""Monitor engine: run every provider concurrently and in isolation.

Contract: one provider failing (network, auth, bad schema, timeout) must
never affect the others.  Each provider runs in its own thread; results are
collected as either a list of UsageRecords or a ProviderFailure.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .base import Provider
from .models import ProviderFailure, UsageRecord

log = logging.getLogger(__name__)


class Monitor:
    def __init__(self, providers: list[Provider], max_workers: int | None = None):
        self.providers = providers
        self.max_workers = max_workers or max(1, len(providers))

    def run(self) -> tuple[list[UsageRecord], list[ProviderFailure]]:
        records: list[UsageRecord] = []
        failures: list[ProviderFailure] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(p.run): p for p in self.providers}
            for future, provider in futures.items():
                try:
                    result = future.result()
                except Exception as e:  # noqa: BLE001 - isolation contract
                    log.exception("%s crashed inside run()", provider.name)
                    failures.append(ProviderFailure(
                        provider=provider.name,
                        account=provider.display_name,
                        error=f"{type(e).__name__}: {e}",
                    ))
                    continue
                if isinstance(result, ProviderFailure):
                    failures.append(result)
                else:
                    records.extend(result)
        # Stable sort by provider only: keeps each provider's own resource
        # order (e.g. Go: 5h, weekly, monthly).
        records.sort(key=lambda r: r.provider)
        return records, failures

    def as_dict(self) -> dict[str, Any]:
        records, failures = self.run()
        return {
            "updated_at": max(
                (r.updated_at.isoformat() for r in records), default=None
            ),
            "records": [r.to_dict() for r in records],
            "failures": [f.to_dict() for f in failures],
        }
