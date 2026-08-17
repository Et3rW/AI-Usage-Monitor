"""System-tray integration (pystray, Windows).

Behavior contract (from the product spec):
- mouse hover over the tray icon -> quick glance panel (driven by the app's
  hover watcher, see gui/hover.py + DashboardApp._poll_hover),
- left single-click  -> quick glance panel (posted as "activate"; fallback
  for machines where the icon rect is not detectable),
- left double-click  -> toggle main window / minimize (same event, debounced
  by the app layer),
- right-click        -> status summary + settings menu (pystray shows the
  menu on WM_RBUTTONUP automatically).

The menu is rebuilt after every refresh so the right-click menu always shows
live numbers, and the icon tooltip carries a one-line summary.  Balloon
notifications for quota alerts go through ``notify()`` (no extra
dependencies).

Every callback runs on the pystray thread and only posts commands to the
UI queue — it never touches Tk directly.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

from typing import Callable

PostFn = Callable[[str], None]


def _build_menu(tr, snapshot: dict, post: PostFn) -> "object":
    import pystray

    items = [
        pystray.MenuItem(tr.t("tray.activate"),
                         lambda icon, item: post("activate"),
                         default=True),
        pystray.Menu.SEPARATOR,
    ]
    providers = snapshot.get("providers", [])
    records = snapshot.get("records", [])
    by_key: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        by_key.setdefault((r.get("provider", ""), r.get("account_id", "main")),
                          []).append(r)
    for meta in providers:
        key = (meta.get("id", ""), meta.get("account_id", "main"))
        recs = by_key.get(key, [])
        status = meta.get("status", "unavailable")
        if status == "disabled" or not meta.get("enabled", True):
            line = f"{meta.get('account', meta.get('id', '?'))}: {tr.t('tray.offline')}"
        elif status == "error":
            line = f"{meta.get('account', '?')}: {tr.t('status.error')}"
        else:
            line = _summary_line(meta, recs)
        items.append(pystray.MenuItem(line[:60], None, enabled=False))
    items.append(pystray.Menu.SEPARATOR)
    items.extend([
        pystray.MenuItem(tr.t("tray.show"), lambda icon, item: post("show")),
        pystray.MenuItem(tr.t("tray.refresh"), lambda icon, item: post("refresh")),
        pystray.MenuItem(tr.t("tray.settings"), lambda icon, item: post("settings")),
        pystray.MenuItem(tr.t("tray.help"), lambda icon, item: post("help")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(tr.t("tray.quit"), lambda icon, item: post("quit")),
    ])
    return pystray.Menu(*items)


def _summary_line(meta: dict, records: list[dict]) -> str:
    from . import format as fmt

    summary = fmt.account_summary(records)
    return f"{meta.get('account', '?')}: {summary['primary']}"


def _tooltip(tr, snapshot: dict) -> str:
    """One-line tooltip: provider: primary metric, joined."""
    providers = snapshot.get("providers", [])
    records = snapshot.get("records", [])
    by_key: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        by_key.setdefault((r.get("provider", ""), r.get("account_id", "main")),
                          []).append(r)
    parts: list[str] = []
    for meta in providers:
        if not meta.get("enabled", True) or meta.get("status") == "disabled":
            continue
        recs = by_key.get((meta.get("id", ""), meta.get("account_id", "main")), [])
        summary = _summary_line(meta, recs)
        parts.append(summary)
    title = tr.t("app.title")
    if not parts:
        return title
    return f"{title} — {' | '.join(parts)[:90]}"


class TrayManager:
    """Owns the pystray icon; safe to call from any thread."""

    def __init__(self, tr, post: PostFn, image=None):
        self._tr = tr
        self._post = post
        self._image = image
        self._icon = None
        self._started = False

    @property
    def active(self) -> bool:
        return self._started and self._icon is not None

    def start(self) -> bool:
        if self._started:
            return True
        try:
            import pystray

            from .icon import make_icon_image

            image = self._image or make_icon_image(64)
            menu = pystray.Menu(
                pystray.MenuItem(self._tr.t("tray.activate"),
                                 lambda icon, item: self._post("activate"),
                                 default=True),
                pystray.MenuItem(self._tr.t("tray.quit"),
                                 lambda icon, item: self._post("quit")),
            )
            self._icon = pystray.Icon(
                "aum-dashboard", image, self._tr.t("app.title"), menu,
            )
            self._icon.run_detached()
            self._started = True
            log.info("tray icon started")
            return True
        except Exception as e:  # noqa: BLE001 - tray is optional
            log.warning("tray icon unavailable: %s", e)
            self._icon = None
            return False

    def update(self, snapshot: dict) -> None:
        """Rebuild the right-click menu + tooltip from the latest snapshot.
        Called from the UI thread after every render."""
        if not self.active:
            return
        try:
            self._icon.menu = _build_menu(self._tr, snapshot, self._post)
            self._icon.title = _tooltip(self._tr, snapshot)
            self._icon.update_menu()
        except Exception as e:  # noqa: BLE001 - cosmetic
            log.debug("tray update failed: %s", e)

    def notify(self, title: str, message: str) -> None:
        """Show a balloon notification from the tray icon (best effort)."""
        if not self.active:
            return
        try:
            self._icon.notify(message[:255], title[:63])
        except Exception as e:  # noqa: BLE001 - notifications are best-effort
            log.warning("tray notify failed: %s", e)

    def icon_rect(self):
        """Screen rectangle of the tray icon (left, top, right, bottom) or
        None when the icon is unavailable / hidden (overflow area).  Used by
        the hover watcher to show the preview panel."""
        if not self.active:
            return None
        try:
            from . import hover

            return hover.icon_rect(self._icon)
        except Exception as e:  # noqa: BLE001 - hover is best-effort
            log.debug("tray icon rect unavailable: %s", e)
            return None

    def stop(self) -> None:
        if not self.active:
            return
        try:
            self._icon.stop()
        except Exception:  # noqa: BLE001 - best effort
            pass
        self._icon = None
        self._started = False
