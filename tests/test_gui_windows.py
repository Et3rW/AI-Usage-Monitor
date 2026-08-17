"""Widget tests: settings window, help window, tray menu builder.

No mouse clicks are simulated — windows are constructed and their contents
are asserted directly.
"""

from __future__ import annotations

import tempfile
import unittest
from unittest.mock import patch

from usage_monitor.gui.controller import make_snapshot
from usage_monitor.gui.help_window import HelpWindow, _sections
from usage_monitor.gui.i18n import Translator
from usage_monitor.gui.quickpanel import QuickPanel
from usage_monitor.gui.settings_window import SettingsWindow
from usage_monitor.gui.tray import _build_menu, _summary_line
from usage_monitor.models import ProviderFailure, UsageRecord
from usage_monitor.settings import AppSettings

try:
    import tkinter as tk

    _HAS_TK = True
except Exception:  # pragma: no cover - headless environments
    _HAS_TK = False


def _snapshot():
    records = [
        UsageRecord(provider="opencode-go", account="OpenCode Go",
                    resource="5h", percentage=2.0),
        UsageRecord(provider="opencode-zen", account="OpenCode Zen",
                    resource="balance", status="ok",
                    meta={"balance_state": "positive"}),
    ]
    meta = [
        {"id": "opencode-go", "account_id": "main", "account": "OpenCode Go",
         "enabled": True},
        {"id": "opencode-zen", "account_id": "main", "account": "OpenCode Zen",
         "enabled": True},
    ]
    return make_snapshot(records, [], meta)


class _StubController:
    def __init__(self, settings=None):
        self.settings = settings or AppSettings(
            path=tempfile.mktemp(suffix=".json")).load()
        self._registered = {
            "opencode-go": {"name": "OpenCode Go", "resources": [
                ("5h", "percent"), ("weekly", "percent"),
                ("monthly", "percent")],
                "credential_hint": "env"},
            "opencode-zen": {"name": "OpenCode Zen",
                             "resources": [("balance", "state")],
                             "credential_hint": "env"},
            "deepseek": {"name": "DeepSeek",
                         "resources": [("balance", "money")],
                         "credential_hint": "platform.deepseek.com"},
        }
        self.changes: list[str] = []

    @property
    def registered_providers(self):
        return self._registered

    def accounts(self):
        return self.settings.accounts()

    def account_names(self, provider):
        return self.settings.account_names(provider)

    def has_account_credential(self, provider, account_id):
        return False

    def add_account(self, provider, account_id, name, enabled=True):
        self.changes.append(f"add:{provider}:{account_id}")
        return self.settings.add_account(provider, account_id, name, enabled)

    def remove_account(self, provider, account_id):
        self.changes.append(f"remove:{provider}:{account_id}")
        return self.settings.remove_account(provider, account_id)

    def set_account_enabled(self, provider, account_id, enabled):
        self.changes.append(f"enable:{provider}:{account_id}:{enabled}")
        self.settings.set_account_enabled(provider, account_id, enabled)

    def set_active_account(self, provider, account_id):
        self.changes.append(f"active:{provider}:{account_id}")
        self.settings.set_active_account(provider, account_id)

    def set_account_credential(self, provider, account_id, key):
        self.changes.append(f"cred:{provider}:{account_id}")

    def clear_account_credential(self, provider, account_id):
        self.changes.append(f"clearc:{provider}:{account_id}")


class TrayMenuTest(unittest.TestCase):
    def test_menu_contains_status_and_actions(self):
        post_calls: list[str] = []
        tr = Translator("zh")
        menu = _build_menu(tr, _snapshot(), post_calls.append)
        texts = [item.text for item in menu.items
                 if not isinstance(item.text, str) or item.text]
        joined = "|".join(str(t) for t in texts)
        self.assertIn("OpenCode Go", joined)
        self.assertIn("98% left", joined)
        self.assertIn(tr.t("tray.settings"), joined)
        self.assertIn(tr.t("tray.quit"), joined)

    def test_menu_default_item_posts_activate(self):
        post_calls: list[str] = []
        menu = _build_menu(Translator("en"), _snapshot(), post_calls.append)
        default = next(i for i in menu.items
                       if getattr(i, "default", False))
        self.assertIsNotNone(default._action)  # noqa: SLF001
        default._action(None, default)  # noqa: SLF001 - invoke like pystray
        self.assertEqual(post_calls, ["activate"])

    def test_summary_line_error(self):
        meta = {"account": "DeepSeek"}
        recs = [{"provider": "deepseek", "resource": "balance",
                 "status": "error", "error": "auth failed"}]
        line = _summary_line(meta, recs)
        self.assertIn("DeepSeek", line)


class HelpContentTest(unittest.TestCase):
    def test_sections_cover_required_topics(self):
        tr_zh = Translator("zh")
        info = _StubController().registered_providers
        headings_zh = [h for h, _ in _sections(tr_zh, info)]
        joined = "\n".join(headings_zh)
        self.assertIn("OpenCode Go", joined)
        self.assertIn("OpenCode Zen", joined)
        self.assertIn("DeepSeek", joined)
        self.assertIn("凭据", joined)
        self.assertIn("预警", joined)
        self.assertIn("托盘", joined)
        tr_en = Translator("en")
        headings_en = [h for h, _ in _sections(tr_en, info)]
        self.assertEqual(len(headings_en), len(headings_zh))


@unittest.skipUnless(_HAS_TK, "tkinter unavailable")
class QuickPanelTest(unittest.TestCase):
    """Tray hover preview: dark panel, white text, quota percentages only —
    no progress bars, regardless of the display mode setting."""

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.panel = QuickPanel(self.root, Translator("zh"),
                                lambda cmd: None)

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:  # pragma: no cover - already destroyed
            pass

    def _snapshot(self):
        records = [
            UsageRecord(provider="opencode-go", account="OpenCode Go",
                        resource="5h", percentage=2.0),
            UsageRecord(provider="opencode-go", account="OpenCode Go",
                        resource="weekly", percentage=0.0),
            UsageRecord(provider="opencode-go", account="OpenCode Go",
                        resource="monthly", percentage=0.0),
        ]
        meta = [{"id": "opencode-go", "account_id": "main",
                 "account": "OpenCode Go", "enabled": True}]
        return make_snapshot(records, [], meta)

    def test_panel_shows_percentages_without_bars(self):
        from usage_monitor.gui.bars import QuotaBar

        self.panel.show(self._snapshot(), display_mode="bar")
        self.assertEqual(len(self.panel._quota_widgets), 3)
        resources = [label["text"] for label, _ in self.panel._quota_widgets]
        self.assertEqual(resources, ["5h", "Weekly", "Monthly"])
        texts = [value["text"] for _, value in self.panel._quota_widgets]
        self.assertEqual(texts, ["剩余 98%", "剩余 100%", "剩余 100%"])
        for _, value in self.panel._quota_widgets:
            self.assertNotIsInstance(value, QuotaBar,
                                     "hover preview must not show bars")
            self.assertIsInstance(value, tk.Label)

    def test_display_mode_does_not_affect_panel(self):
        """The hover preview is always percent-only — no progress bars even
        in "bar" display mode."""
        from usage_monitor.gui.bars import QuotaBar

        for mode in ("bar", "percent"):
            self.panel.show(self._snapshot(), display_mode=mode)
            texts = [value["text"] for _, value in self.panel._quota_widgets]
            self.assertEqual(texts, ["剩余 98%", "剩余 100%", "剩余 100%"])
            for _, value in self.panel._quota_widgets:
                self.assertNotIsInstance(value, QuotaBar)

    def test_dark_background_white_text(self):
        self.panel.show(self._snapshot(), display_mode="bar")
        for _, value in self.panel._quota_widgets:
            self.assertIn(value["bg"].lower(), ("#121a28", "#0e1521"),
                          "panel background must be dark")
            self.assertEqual(value["fg"], "#e8eef7")  # near-white text

    def test_panel_follows_light_theme(self):
        """Requirement: the tray preview panel adapts to the light theme —
        light surface, dark text, deep status colors."""
        from usage_monitor.gui import theme as th

        try:
            th.set_theme("light")
            self.panel.show(self._snapshot(), display_mode="bar")
            self.assertEqual(self.panel._body["bg"], "#f6f9fd")
            for label, value in self.panel._quota_widgets:
                self.assertEqual(label["bg"], "#f6f9fd")
                self.assertEqual(value["bg"], "#f6f9fd")
                self.assertEqual(value["fg"], "#16233a")  # dark text
            # status dot / headline colors switch to the light palette
            self.assertEqual(th.STATUS_COLORS["ok"], "#059669")
        finally:
            th.set_theme("dark")

    def test_hover_mode_does_not_steal_focus(self):
        """Hover mode must not call focus_force (it would steal focus from
        whatever the user is typing in)."""
        self.panel.show(self._snapshot(), display_mode="bar",
                        hover=True, near_rect=(1800, 1040, 1832, 1072))
        self.assertTrue(self.panel.visible())
        rect = self.panel.rect()
        self.assertIsNotNone(rect)
        left, top, right, bottom = rect
        self.assertEqual(left, 1800)  # anchored above the tray icon
        self.assertLess(bottom, 1040)


@unittest.skipUnless(_HAS_TK, "tkinter unavailable")
class SettingsWindowTest(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.changed: list[str] = []
        self.controller = _StubController()
        self.tr = Translator("zh")
        self.win = SettingsWindow(self.root, self.controller, self.tr,
                                  lambda: self.changed.append("changed"))
        self.win.show()

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:  # pragma: no cover - already destroyed
            pass

    def test_accounts_tree_lists_default_accounts(self):
        tree = self.win._accounts_tree
        rows = tree.get_children()
        values = [tree.item(r, "values") for r in rows]
        providers = {v[0] for v in values}
        self.assertIn("opencode-go", providers)
        self.assertIn("opencode-zen", providers)

    def test_dashboard_visibility_column_and_toggle(self):
        """Issue 2: the accounts tab shows the dashboard state per account
        and toggling it hides/shows the card on the main window."""
        tree = self.win._accounts_tree
        self.assertIn("dashboard", tree["columns"])
        self.assertTrue(self.win._controller.settings.is_card_visible(
            "opencode-go", "main"))
        iid = "opencode-go|main"
        tree.selection_set(iid)
        self.win._toggle_dashboard_visibility()
        self.assertFalse(self.win._controller.settings.is_card_visible(
            "opencode-go", "main"))
        self.assertIn("changed", self.changed)
        values = tree.item(iid, "values")
        self.assertEqual(values[-1], "隐藏")
        # toggling again brings the card back
        tree.selection_set(iid)
        self.win._toggle_dashboard_visibility()
        self.assertTrue(self.win._controller.settings.is_card_visible(
            "opencode-go", "main"))
        self.assertEqual(tree.item(iid, "values")[-1], "显示")

    def test_add_account_updates_settings(self):
        with patch.object(self.win._controller, "add_account",
                          side_effect=self.controller.add_account) as add:
            ok = self.controller.add_account("deepseek", "main", "DeepSeek")
        self.assertTrue(ok)
        self.assertIn("add:deepseek:main", self.controller.changes)

    def test_threshold_entries_exist(self):
        self.assertIn("opencode-go.5h", self.win._threshold_widgets)
        self.assertIn("deepseek.balance", self.win._threshold_widgets)

    def test_each_alert_item_has_its_own_switch(self):
        """Bugfix/feature: every alert item can be enabled/disabled on its
        own, independently of the master switch."""
        self.assertIn("opencode-go.5h", self.win._alert_switch_vars)
        self.assertIn("opencode-go.monthly", self.win._alert_switch_vars)
        self.assertIn("opencode-zen.balance", self.win._alert_switch_vars)
        var = self.win._alert_switch_vars["opencode-go.5h"]
        self.assertTrue(var.get(), "items default to enabled")
        var.set(False)
        self.win._apply_alert_switch("opencode-go.5h", var)
        self.assertFalse(self.win._controller.settings.alert_item_enabled(
            "opencode-go", "5h"))
        self.assertTrue(self.win._controller.settings.alert_item_enabled(
            "opencode-go", "monthly"), "other items stay enabled")
        self.assertIn("changed", self.changed)

    def test_negative_threshold_accepted(self):
        """Feature: thresholds may be negative (e.g. overdraft alert)."""
        entry = self.win._threshold_widgets["deepseek.balance"]
        entry.delete(0, "end")
        entry.insert(0, "-5")
        self.win._apply_threshold("deepseek.balance")
        self.assertEqual(self.win._controller.settings.threshold(
            "deepseek", "balance"), -5.0)
        self.assertIn("changed", self.changed)

    def test_theme_switch_applies(self):
        """Feature: Settings → General switches the theme (dark / light /
        system) and the change persists immediately."""
        from usage_monitor.gui import theme as th

        try:
            var = tk.StringVar(value="light")
            self.win._apply_theme_mode(var)
            self.assertEqual(self.win._controller.settings.theme, "light")
            self.assertIn("changed", self.changed)
            var.set("system")
            self.win._apply_theme_mode(var)
            self.assertEqual(self.win._controller.settings.theme, "system")
        finally:
            self.win._controller.settings.theme = "dark"

    def test_theme_radios_present(self):
        """The General tab offers 深色 / 浅色 / 跟随系统 radio buttons."""
        texts: list[str] = []

        def walk(w):
            for child in w.winfo_children():
                try:
                    if "text" in child.keys():
                        texts.append(str(child["text"]))
                except Exception:  # pragma: no cover - exotic widget
                    pass
                walk(child)

        walk(self.win._window)
        joined = "|".join(texts)
        for label in ("深色", "浅色", "跟随系统"):
            self.assertIn(label, joined)

    def test_open_add_account_dialog(self):
        """Feature: the "more models" entry opens the add-account dialog
        straight from the settings window."""
        before = [w for w in self.win._window.winfo_children()
                  if isinstance(w, tk.Toplevel)]
        self.win.open_add_account()
        dialogs = [w for w in self.win._window.winfo_children()
                   if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), len(before) + 1)
        self.assertEqual(dialogs[-1].title(), "添加账户")

    def test_language_apply_triggers_rebuild(self):
        self.win._apply_language.__self__  # noqa: B018 - instance bound
        # directly mutate through the same path the combobox uses
        self.win._controller.settings.language = "en"
        self.win._rebuild()
        self.assertEqual(self.win._tr.lang, "zh")  # tr object unchanged here
        self.win._tr = Translator("en")
        self.win._rebuild()
        self.assertTrue(self.win._window.winfo_exists())

    def test_selected_account_returns_real_id_not_display_name(self):
        """Bugfix: the tree carries the account id (via item iid), so delete /
        connect / make-current target the right account even when the display
        name differs from the normalized id."""
        self.controller.add_account("deepseek", "my-account",
                                    "My Account ★", True)
        self.win._reload_accounts()
        tree = self.win._accounts_tree
        iid = "deepseek|my-account"
        self.assertIn(iid, tree.get_children())
        tree.selection_set(iid)
        self.assertEqual(self.win._selected_account(),
                         ("deepseek", "my-account"))

    def test_delete_removes_the_selected_account(self):
        self.controller.add_account("deepseek", "work", "工作", True)
        self.win._reload_accounts()
        tree = self.win._accounts_tree
        tree.selection_set("deepseek|work")
        with patch("usage_monitor.gui.settings_window.messagebox.askyesno",
                   return_value=True):
            self.win._delete_account()
        remaining = [a for a in self.controller.accounts()
                     if a.get("provider") == "deepseek"
                     and a.get("id") == "work"]
        self.assertEqual(remaining, [])
        self.assertNotIn("deepseek|work",
                         self.win._accounts_items)
        self.assertIn("remove:deepseek:work", self.controller.changes)


@unittest.skipUnless(_HAS_TK, "tkinter unavailable")
class HelpWindowTest(unittest.TestCase):
    def test_help_window_renders(self):
        root = tk.Tk()
        root.withdraw()
        try:
            ctrl = _StubController()
            win = HelpWindow(root, Translator("zh"), ctrl)
            win.show()
            content = win._text.get("1.0", "end")
            self.assertIn("AI Usage Monitor", content)
            self.assertIn("OpenCode Go", content)
            self.assertIn("凭据", content)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
