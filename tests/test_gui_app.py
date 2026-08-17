"""GUI widget tests: render snapshots into a real (withdrawn) Tk window.

No mouse clicks are simulated — the test only constructs the dashboard,
feeds it snapshots and asserts the displayed texts, exactly like the app
does on a real refresh.
"""

from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from usage_monitor.gui.app import DashboardApp
from usage_monitor.gui.controller import UsageController, make_snapshot
from usage_monitor.models import ProviderFailure, UsageRecord

try:
    import tkinter as tk

    _HAS_TK = True
except Exception:  # pragma: no cover - headless environments
    _HAS_TK = False


def _go_record(resource: str, pct: float, status="ok", error=None,
               account_id="main", account="OpenCode Go"):
    return UsageRecord(
        provider="opencode-go", account=account, account_id=account_id,
        resource=resource, used=pct, limit=100.0, remaining=100.0 - pct,
        percentage=pct,
        reset_at=datetime(2026, 8, 15, 14, 34, 51, tzinfo=timezone.utc),
        status=status, error=error,
    )


def _sample_snapshot(with_failure: bool = False):
    zen = UsageRecord(
        provider="opencode-zen", account="OpenCode Zen", resource="balance",
        status="warning", error="balance insufficient",
        meta={"balance_state": "insufficient",
              "billing_url": "https://opencode.ai/workspace/x/billing"},
    )
    records = [
        _go_record("5h", 2.0),
        _go_record("weekly", 0.0),
        _go_record("monthly", 0.0),
        zen,
    ]
    failures = []
    if with_failure:
        # whole Go provider failed -> no Go records at all
        records = [zen]
        failures.append(ProviderFailure(
            provider="opencode-go", account="OpenCode Go",
            error="authentication failed"))
    meta = [
        {"id": "opencode-go", "account_id": "main", "account": "OpenCode Go",
         "enabled": True},
        {"id": "opencode-zen", "account_id": "main", "account": "OpenCode Zen",
         "enabled": True},
    ]
    return make_snapshot(records, failures, meta)


class _StubController:
    """Minimal controller stand-in: no threads, feeds a prepared snapshot."""

    def __init__(self, snapshot, settings=None):
        from usage_monitor.settings import AppSettings

        self._snapshot = snapshot
        self.refresh_interval = 300.0
        self.auto_refresh = True
        # own temp file so tests never read/write the user's real settings
        self.settings = settings or AppSettings(
            path=tempfile.mktemp(suffix=".json")).load()
        self.provider_meta = snapshot.get("providers", [])
        self._registered = {
            "opencode-go": {"name": "OpenCode Go", "resources": [
                ("5h", "percent"), ("weekly", "percent"),
                ("monthly", "percent")]},
            "opencode-zen": {"name": "OpenCode Zen",
                             "resources": [("balance", "state")]},
        }

    @property
    def registered_providers(self):
        return self._registered

    def account_names(self, provider):
        names = self.settings.account_names(provider)
        if names:
            return names
        return [{"id": "main", "name": provider, "enabled": True}]

    def accounts(self):
        return self.settings.accounts()

    def has_account_credential(self, provider, account_id):
        return False

    def rebuild(self):
        pass

    def start_refresh(self):
        return False

    def poll(self):
        return [self._snapshot]

    def is_busy(self):
        return False

    def last_snapshot(self):
        return self._snapshot


@unittest.skipUnless(_HAS_TK, "tkinter unavailable")
class DashboardRenderTest(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:  # pragma: no cover - already destroyed
            pass

    def _app(self, snapshot):
        app = DashboardApp(self.root, _StubController(snapshot),
                           tray=False, auto_refresh=False)
        app._closing = True  # stop after() loops
        return app

    def test_cards_show_accounts_and_headline(self):
        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        card = app._cards["opencode-go|main"]
        head = card["frame"].winfo_children()[0]
        self.assertIn("OpenCode Go", head.winfo_children()[0]["text"])
        self.assertIn("5h", card["primary"]["text"])
        self.assertIn("98%", card["primary"]["text"])
        self.assertEqual(card["status"]["text"], "正常")
        zen = app._cards["opencode-zen|main"]
        self.assertIn("Balance", zen["primary"]["text"])

    def test_failure_card_shows_error_status(self):
        snap = _sample_snapshot(with_failure=True)
        app = self._app(snap)
        app._render(snap)
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["status"]["text"], "错误")
        self.assertIn("authentication failed", card["detail"]["text"])

    def test_cards_show_remaining_percent_and_reset_time(self):
        """Bugfix/redesign: the bottom details panel is gone; each quota
        window's remaining percent AND reset time live on the summary card."""
        app = self._app(_sample_snapshot())
        app.controller.settings.display_mode = "percent"
        app._render(_sample_snapshot())
        card = app._cards["opencode-go|main"]
        widgets = card["quota_widgets"]["5h"]
        self.assertEqual(widgets["pct"]["text"], "剩余 98%")
        self.assertRegex(widgets["reset"]["text"],
                         r"^重置: \d{2}-\d{2} \d{2}:\d{2}$")
        # every percent window carries its own reset time
        self.assertIn("重置:", card["quota_widgets"]["weekly"]["reset"]["text"])
        self.assertIn("重置:", card["quota_widgets"]["monthly"]["reset"]["text"])
        # reset times stay visible in bar mode too
        app.controller.settings.display_mode = "bar"
        app._render(_sample_snapshot())
        self.assertRegex(card["quota_widgets"]["5h"]["reset"]["text"],
                         r"^重置: \d{2}-\d{2} \d{2}:\d{2}$")

    def test_no_bottom_details_panel(self):
        """The standalone details panel below the cards was removed; the
        reset data now lives on the cards."""
        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        self.assertFalse(hasattr(app, "_detail_frames"))
        self.assertFalse(hasattr(app, "_details_frame"))

    def test_failed_provider_card_shows_error_and_no_quota_rows(self):
        snap = _sample_snapshot(with_failure=True)
        app = self._app(snap)
        app._render(snap)
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["status"]["text"], "错误")
        self.assertIn("authentication failed", card["detail"]["text"])
        self.assertEqual(card["quota_widgets"], {},
                         "failed provider has no quota rows to show")

    def test_errors_button_counts_failures(self):
        snap = _sample_snapshot(with_failure=True)
        app = self._app(snap)
        app._render(snap)
        self.assertIn("1", app._errors_btn["text"])

    def test_error_panel_lists_failures(self):
        snap = _sample_snapshot(with_failure=True)
        app = self._app(snap)
        app._render(snap)
        app._toggle_errors()
        content = app._error_text.get("1.0", "end")
        self.assertIn("OpenCode Go", content)
        self.assertIn("authentication failed", content)

    def test_refresh_error_shown(self):
        snap = _sample_snapshot()
        snap["refresh"]["error"] = "RuntimeError: backend crashed"
        app = self._app(snap)
        app._render(snap)
        self.assertIn("⚠", app._last_update_label["text"])

    def test_last_update_label(self):
        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        self.assertIn("最后更新:", app._last_update_label["text"])

    def test_english_translations(self):
        snap = _sample_snapshot()
        from usage_monitor.settings import AppSettings

        settings = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
        settings.language = "en"
        app = DashboardApp(self.root, _StubController(snap, settings),
                           tray=False, auto_refresh=False)
        app._closing = True
        app._render(snap)
        self.assertEqual(app._cards["opencode-go|main"]["status"]["text"],
                         "OK")
        self.assertIn("Last update:", app._last_update_label["text"])

    def test_display_mode_toggles_bar_and_percent(self):
        """Bugfix: the display-mode setting actually switches the overview
        cards between a progress bar and a remaining-percentage label."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["quota_bar"].winfo_manager(), "grid")
        self.assertEqual(card["quota_label"].winfo_manager(), "")
        app.controller.settings.display_mode = "percent"
        app._render(snap)
        self.assertEqual(card["quota_label"].winfo_manager(), "grid")
        self.assertIn("98%", card["quota_label"]["text"])
        self.assertEqual(card["quota_bar"].winfo_manager(), "")
        app.controller.settings.display_mode = "bar"
        app._render(snap)
        self.assertEqual(card["quota_bar"].winfo_manager(), "grid")

    def test_cards_show_quota_row_per_window(self):
        """Bugfix: the overview card must show a progress bar / percentage
        for every percent window (5h, weekly, monthly), not just the rolling
        balance."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        card = app._cards["opencode-go|main"]
        widgets = card["quota_widgets"]
        self.assertEqual(set(widgets), {"5h", "weekly", "monthly"})
        # bar mode: every window has a visible bar
        for resource in ("5h", "weekly", "monthly"):
            self.assertEqual(widgets[resource]["bar"].winfo_manager(), "grid")
            self.assertEqual(widgets[resource]["pct"].winfo_manager(), "")
        # percent mode: every window shows its remaining percentage
        app.controller.settings.display_mode = "percent"
        app._render(snap)
        for resource, remaining in (("5h", 98), ("weekly", 100),
                                    ("monthly", 100)):
            self.assertEqual(widgets[resource]["pct"].winfo_manager(), "grid")
            self.assertIn(f"{remaining}%",
                          widgets[resource]["pct"]["text"])
            self.assertEqual(widgets[resource]["bar"].winfo_manager(), "")
        # non-percent accounts (Zen) show no quota rows at all
        zen = app._cards["opencode-zen|main"]
        self.assertEqual(zen["quota_widgets"], {})

    def test_card_account_selector_for_multi_account_providers(self):
        """Bugfix/redesign: the account dropdown moved from the removed
        details panel onto the summary card header."""
        from usage_monitor.settings import AppSettings

        snap = _sample_snapshot()
        settings = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
        settings.add_account("opencode-go", "work", "Work", True)
        controller = _StubController(snap, settings)
        controller._registered["opencode-go"]["accounts"] = ["main", "work"]
        app = DashboardApp(self.root, controller, tray=False,
                           auto_refresh=False)
        app._closing = True
        app._render(snap)
        card = app._cards["opencode-go|main"]
        combo = card["combo"]
        self.assertIsNotNone(combo, "card must offer the account selector")
        self.assertEqual(combo["values"], ("OpenCode Go", "Work"))
        # the newly added account is the active one (add_account switches)
        self.assertEqual(combo.current(), 1)

    def test_disabled_provider_has_no_card(self):
        """Issue 1: services without a configured account (e.g. Moonshot /
        OpenRouter before setup) must NOT appear on the main panel."""
        snap = _sample_snapshot()
        snap["providers"].append({
            "id": "moonshot", "account_id": "main", "account": "Moonshot (Kimi)",
            "enabled": False, "status": "disabled", "error": None})
        app = self._app(snap)
        app._render(snap)
        self.assertNotIn("moonshot|main", app._cards,
                         "unconfigured service must not render a card")
        self.assertIn("opencode-go|main", app._cards)
        self.assertIn("opencode-zen|main", app._cards)

    def test_manually_hidden_card_not_rendered(self):
        """Issue 2: the user can pick which models show on the main panel."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        self.assertIn("opencode-go|main", app._cards)
        app.controller.settings.set_card_visible("opencode-go", "main", False)
        app._render(snap)
        self.assertNotIn("opencode-go|main", app._cards,
                         "hidden card must disappear from the main panel")
        self.assertIn("opencode-zen|main", app._cards,
                      "other cards stay visible")
        app.controller.settings.set_card_visible("opencode-go", "main", True)
        app._render(snap)
        self.assertIn("opencode-go|main", app._cards,
                      "un-hidden card must come back")

    def test_hidden_hint_when_nothing_visible(self):
        """All cards hidden/disconnected: show a hint instead of a blank."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        self.assertEqual(app._no_visible_label.winfo_manager(), "")
        app.controller.settings.set_card_visible("opencode-go", "main", False)
        app.controller.settings.set_card_visible("opencode-zen", "main", False)
        app._render(snap)
        self.assertEqual(app._no_visible_label.winfo_manager(), "grid")
        self.assertIn("主面板", app._no_visible_label["text"])

    def test_quota_bars_scale_with_window(self):
        """Issue 3: quota bars stretch to fill the card width and the card
        grid fills the window — no fixed-width gap, no blank space."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        bar = app._cards["opencode-go|main"]["quota_widgets"]["5h"]["bar"]
        self.assertEqual(bar.grid_info()["sticky"], "ew",
                         "bar must stretch horizontally with the window")
        row = app._cards["opencode-go|main"]["quota_widgets"]["5h"]["frame"]
        self.assertEqual(row.columnconfigure(1)["weight"], 1)
        # card columns are uniform and weighted -> equal widths, no blank
        for col in (0, 1):
            self.assertEqual(
                app._cards_frame.columnconfigure(col)["weight"], 1)
            self.assertEqual(
                app._cards_frame.columnconfigure(col)["uniform"], "cardcol")
        self.assertEqual(app._cards_frame.grid_rowconfigure(0)["weight"], 1)
        # Tk reports sticky letters sorted ("nesw"); check the set instead
        self.assertEqual(set(app._overview_frame.grid_info()["sticky"]),
                         set("nsew"),
                         "overview must expand vertically with the window")
        self.assertEqual(set(app._cards_frame.grid_info()["sticky"]),
                         set("nsew"))

    def test_card_lines_stay_compact_no_stretch_gap(self):
        """Bugfix: at the minimum window size the cards used to grow very
        tall while a single weighted row stretched the headline into a huge
        gap, so the line spacing looked sparse.  Now no card row is weighted:
        the lines sit top-aligned with tight paddings and extra height is
        never spread between them."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        frame = app._cards["opencode-go|main"]["frame"]
        # no weighted row inside the card -> no stretch gap between lines
        for row in range(5):
            self.assertEqual(frame.grid_rowconfigure(row)["weight"], 0,
                             f"card row {row} must not stretch")
        # compact, scaled paddings between the card lines
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["primary"].grid_info()["pady"], (1, 0))
        self.assertEqual(card["quota_rows"].grid_info()["pady"], (2, 0))
        self.assertEqual(card["detail"].grid_info()["pady"], (1, 0))
        self.assertEqual(int(frame.cget("padx")), 10)
        self.assertEqual(int(frame.cget("pady")), 5)

    def test_content_scales_proportionally_with_window(self):
        """Issue: enlarging the window stretched the card boxes but left the
        card content (fonts, paddings, bars) fixed, creating blank space.
        Now the whole UI rebuilds at a uniform scale = min(width/760,
        height/600), so fonts, paddings and bars grow with the window."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)
        app._window_mapped = True

        class _Ev:
            pass

        # exactly 2x the 760x600 design size -> every size doubles
        ev = _Ev()
        ev.widget = app.root
        ev.width, ev.height = 1520, 1200
        app._closing = False
        app._on_root_resize(ev)
        time.sleep(0.25)  # let the 150 ms debounce elapse
        app.root.update()  # run the debounced rebuild
        app._closing = True
        self.assertAlmostEqual(app._ui_scale, 2.0, places=3)
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["frame"].grid_info()["padx"], 8)      # 4 * 2
        from tkinter import font as tkfont

        self.assertEqual(
            tkfont.Font(root=app.root, font=card["primary"]["font"])
            .actual("size"), 20)                                     # 10 * 2
        bar = card["quota_widgets"]["5h"]["bar"]
        self.assertEqual(int(bar["height"]), 28)                    # 14 * 2
        self.assertEqual(bar.grid_info()["padx"], (8, 0))           # (4*2, 0)
        # shrinking back to the design size rescales everything to 1.0
        ev.width, ev.height = 760, 600
        app._closing = False
        app._on_root_resize(ev)
        time.sleep(0.25)
        app.root.update()
        app._closing = True
        self.assertAlmostEqual(app._ui_scale, 1.0, places=3)
        card = app._cards["opencode-go|main"]
        from tkinter import font as tkfont

        self.assertEqual(
            tkfont.Font(root=app.root, font=card["primary"]["font"])
            .actual("size"), 10)
        self.assertEqual(int(card["quota_widgets"]["5h"]["bar"]
                             ["height"]), 14)

    def test_resize_ignored_until_window_mapped(self):
        """Configure events before the window is mapped (e.g. the initial
        size being applied) must not trigger a zoom rebuild."""
        snap = _sample_snapshot()
        app = self._app(snap)
        app._render(snap)

        class _Ev:
            pass

        ev = _Ev()
        ev.widget = app.root
        ev.width, ev.height = 1520, 1200
        app._on_root_resize(ev)
        self.assertEqual(app._resize_job, None,
                         "no rebuild before the window is mapped")
        self.assertAlmostEqual(app._ui_scale, 1.0, places=3)
        app.root.update()

    def test_odd_last_card_spans_full_width(self):
        """With an odd card count the last card spans both columns so no
        blank slot is left on the right."""
        snap = _sample_snapshot()
        snap["providers"] = snap["providers"][:1]
        app = self._app(snap)
        app._render(snap)
        card = app._cards["opencode-go|main"]
        self.assertEqual(card["frame"].grid_info()["columnspan"], 2)

    def test_onboarding_more_models_entry_opens_add_dialog(self):
        """Feature: the onboarding panel's "more models" button opens the
        add-account dialog directly (every supported service in one click)."""
        empty = {"providers": [], "records": [], "failures": [],
                 "refresh": {}, "updated_at": None}
        app = self._app(empty)
        app._render(empty)
        box = app._onboarding
        self.assertIsNotNone(box)
        more_btn = None
        for child in box.winfo_children():
            if isinstance(child, tk.Frame):
                for btn in child.winfo_children():
                    if btn["text"] == "更多模型…":
                        more_btn = btn
        self.assertIsNotNone(more_btn, "onboarding must offer the more-models entry")
        more_btn.invoke()
        self.assertIsNotNone(app.settings_window)
        self.assertTrue(app.settings_window._window.winfo_exists())
        dialogs = [w for w in app.settings_window._window.winfo_children()
                   if isinstance(w, tk.Toplevel)]
        self.assertTrue(dialogs, "add-account dialog must open")
        self.assertEqual(dialogs[-1].title(), "添加账户")

    def test_build_ui_preserves_settings_toplevel(self):
        """Bugfix: rebuilding the main window must not destroy the settings
        window (previously any settings change — e.g. an alerts-page edit —
        made the settings window vanish)."""
        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        app._open_settings()
        win = app.settings_window._window
        self.assertTrue(win.winfo_exists())
        app._build_ui()
        self.assertTrue(win.winfo_exists(), "settings window was destroyed")
        self.assertEqual(app.settings_window._window, win)

    def test_settings_change_keeps_settings_window_open(self):
        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        app._open_settings()
        sw = app.settings_window
        win = sw._window
        entry = sw._threshold_widgets["opencode-go.5h"]
        entry.delete(0, "end")
        entry.insert(0, "15")
        sw._apply_threshold("opencode-go.5h")
        self.assertTrue(win.winfo_exists(),
                        "settings window died after alerts-page edit")
        self.assertTrue(entry.winfo_exists())
        self.assertEqual(app.controller.settings.threshold(
            "opencode-go", "5h"), 15.0)

    def test_overview_title_readable_in_dark_mode(self):
        """Bugfix: the “我的 AI 额度” section title used the default (black)
        label color on the dark page — it was invisible.  It must use the
        theme's primary text color."""
        from usage_monitor.gui import theme as th

        app = self._app(_sample_snapshot())
        app._render(_sample_snapshot())
        self.assertEqual(th.current.name, "dark")
        section = app._overview_frame.winfo_children()[0]
        labels = [w for w in section.winfo_children()
                  if isinstance(w, tk.Label)]
        title = next(l for l in labels if "额度" in l["text"])
        self.assertNotEqual(title["fg"], "#000000",
                            "title must not use the default black fg")
        self.assertEqual(title["fg"], "#e8eef7")  # dark-theme primary text

    def test_light_theme_renders_light_surfaces(self):
        """Light theme: the whole dashboard switches to light surfaces and
        dark text, and the overview title stays readable."""
        from usage_monitor.gui import theme as th
        from usage_monitor.settings import AppSettings

        settings = AppSettings(path=tempfile.mktemp(suffix=".json")).load()
        settings.theme = "light"
        try:
            app = DashboardApp(
                self.root, _StubController(_sample_snapshot(), settings),
                tray=False, auto_refresh=False)
            app._closing = True
            app._render(_sample_snapshot())
            self.assertEqual(th.current.name, "light")
            self.assertEqual(app.root["bg"], "#eef2f7")
            card = app._cards["opencode-go|main"]
            self.assertEqual(card["frame"]["bg"], "#ffffff")
            self.assertEqual(card["primary"]["fg"], "#0f172a")
            self.assertEqual(card["status"]["fg"], "#059669")
            # the overview title uses the light theme's primary text
            section = app._overview_frame.winfo_children()[0]
            labels = [w for w in section.winfo_children()
                      if isinstance(w, tk.Label)]
            title = next(l for l in labels if l["text"])
            self.assertEqual(title["fg"], "#0f172a")
        finally:
            th.set_theme("dark")  # restore the global for other tests


@unittest.skipUnless(_HAS_TK, "tkinter unavailable")
class DashboardEndToEndTest(unittest.TestCase):
    """Full pipeline: real UsageController (fake providers) → view, driven
    by the tk event loop — no mouse clicks."""

    def test_async_refresh_reaches_widgets(self):
        from usage_monitor.base import Provider
        from usage_monitor.cache import RateLimiter
        from usage_monitor.models import UsageRecord

        class _FakeGo(Provider):
            name = "opencode-go"
            display_name = "OpenCode Go"

            def fetch(self):
                return [UsageRecord(provider=self.name,
                                    account="OpenCode Go",
                                    resource="5h", used=3.0, limit=100.0,
                                    remaining=97.0, percentage=3.0)]

        prov = _FakeGo()
        prov._limiter = RateLimiter()  # noqa: SLF001
        root = tk.Tk()
        root.withdraw()
        try:
            # The patch context must stay open while the background refresh
            # runs: _ensure_backend() resolves build_providers() lazily inside
            # the worker thread.
            with patch("usage_monitor.gui.controller.build_providers",
                       return_value=[prov]), \
                    patch("usage_monitor.gui.controller.load_config",
                          return_value={"providers": {},
                                        "gui": {"refresh_interval": 300}}):
                from usage_monitor.settings import AppSettings

                ctrl = UsageController(settings=AppSettings(
                    path=tempfile.mktemp(suffix=".json")).load())
                app = DashboardApp(root, ctrl, tray=False, auto_refresh=False)
                deadline = time.monotonic() + 10.0
                while not app._rendered_once and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.02)
            self.assertTrue(app._rendered_once,
                            "app never rendered a snapshot")
            card = app._cards["opencode-go|main"]
            self.assertIn("97%", card["primary"]["text"])
            self.assertEqual(card["status"]["text"], "正常")
            app._closing = True
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
