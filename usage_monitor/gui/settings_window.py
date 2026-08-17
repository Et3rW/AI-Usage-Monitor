"""Settings window: General / Alerts / Accounts.

Every change applies immediately (the app rebuilds on the next refresh), so
there is no "restart required" step.  Credentials are written only through
the controller into the local credential store — never into settings.json,
snapshots or logs.
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk

from . import fx
from . import theme as th
from .i18n import Translator

log = logging.getLogger(__name__)


def _style_entry(entry: tk.Entry) -> tk.Entry:
    """Flat dark entry: hairline border, teal focus ring."""
    entry.configure(relief="flat", bd=1, highlightthickness=1,
                    highlightbackground=th.C_BORDER, highlightcolor=th.C_ACCENT,
                    bg=th.C_FIELD, fg=th.C_TEXT, insertbackground=th.C_TEXT)
    return entry


class SettingsWindow:
    def __init__(self, root: tk.Tk, controller, tr: Translator,
                 on_changed):
        self._root = root
        self._controller = controller
        self._tr = tr
        self._on_changed = on_changed
        self._window: tk.Toplevel | None = None
        self._notebook: ttk.Notebook | None = None
        self._status_label: tk.Label | None = None
        self._threshold_widgets: dict[str, tk.Entry] = {}
        self._alert_switch_vars: dict[str, tk.BooleanVar] = {}
        self._accounts_tree: ttk.Treeview | None = None
        self._accounts_items: dict[str, tuple[str, str]] = {}
        self._accounts_btn_connect: ttk.Button | None = None
        self._accounts_btn_delete: ttk.Button | None = None
        self._accounts_btn_credential: ttk.Button | None = None
        self._accounts_btn_current: ttk.Button | None = None
        self._accounts_btn_dashboard: ttk.Button | None = None

    # -- window lifecycle ------------------------------------------------
    def show(self, tab: str | None = None) -> None:
        if self._window is not None and self._window.winfo_exists():
            self._window.deiconify()
            self._window.lift()
            self.select_tab(tab)
            self._reload_accounts()
            return
        win = tk.Toplevel(self._root)
        win.title(self._tr.t("settings.title"))
        win.minsize(640, 520)
        win.geometry("720x580")
        win.transient(self._root)
        win.configure(bg=th.C_BG)
        fx.round_corners(win)
        fx.dark_title_bar(win, dark=th.current.dark)
        self._window = win
        self._build(win)
        win.protocol("WM_DELETE_WINDOW", self._close)
        self._reload_accounts()
        self.select_tab(tab)

    def select_tab(self, tab: str | None) -> None:
        """Jump to a notebook tab by name ("general" / "alerts" / "accounts")."""
        if tab is None or self._notebook is None or not self._notebook.winfo_exists():
            return
        mapping = {"general": 0, "alerts": 1, "accounts": 2}
        index = mapping.get(tab)
        if index is not None:
            try:
                self._notebook.select(index)
            except tk.TclError:  # pragma: no cover - defensive
                pass

    def open_add_account(self) -> None:
        """Directly open the add-account dialog (used by the "more models"
        entry on the main window, so the user lands on the full service
        list in one click)."""
        if self._window is not None and self._window.winfo_exists():
            try:
                self._add_account_dialog()
            except Exception:  # noqa: BLE001 - cosmetic
                log.exception("add-account dialog failed")

    def _close(self) -> None:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # pragma: no cover - already gone
                pass
        self._window = None

    # -- construction ----------------------------------------------------
    def _build(self, win: tk.Toplevel) -> None:
        tr = self._tr
        # brand header: app mark + title + aurora underline
        header = tk.Frame(win, bg=th.C_BG)
        header.pack(fill="x", padx=14, pady=(10, 0))
        mark = tk.Canvas(header, width=18, height=18, bg=th.C_BG,
                         highlightthickness=0, bd=0)
        mark.pack(side="left")
        mark.create_arc(2, 2, 16, 16, start=180, extent=180, style="arc",
                        outline=th.C_ACCENT2, width=2)
        mark.create_line(9, 9, 6.5, 4.5, fill=th.C_ACCENT, width=2,
                         capstyle="round")
        tk.Label(header, text=tr.t("settings.title"), bg=th.C_BG, fg=th.C_TEXT,
                 font=("Segoe UI", 12, "bold")).pack(side="left",
                                                     padx=(8, 0))
        underline = tk.Frame(win, bg=th.C_BG)
        underline.pack(fill="x", padx=14, pady=(6, 0))
        tk.Frame(underline, bg=th.C_ACCENT, width=26, height=1).pack(
            side="left")
        tk.Frame(underline, bg=th.C_ACCENT2, width=26, height=1).pack(
            side="left", padx=(5, 0))
        tk.Frame(underline, bg=th.C_BORDER, height=1).pack(side="left",
                                                        fill="x",
                                                        expand=True)

        notebook = ttk.Notebook(win)
        notebook.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        self._notebook = notebook

        general = ttk.Frame(notebook, padding=12)
        alerts = ttk.Frame(notebook, padding=12)
        accounts = ttk.Frame(notebook, padding=12)
        notebook.add(general, text=tr.t("settings.tab.general"))
        notebook.add(alerts, text=tr.t("settings.tab.alerts"))
        notebook.add(accounts, text=tr.t("settings.tab.accounts"))

        self._build_general(general)
        self._build_alerts(alerts)
        self._build_accounts(accounts)

        self._status_label = tk.Label(win, text="", fg=th.C_OK, anchor="w",
                                      bg=th.C_BG)
        self._status_label.pack(fill="x", padx=14, pady=(0, 2))
        ttk.Button(win, text=tr.t("settings.close"),
                   command=self._close).pack(pady=(0, 10))

    def _flash_saved(self, text: str | None = None) -> None:
        if self._status_label is None:
            return
        label = self._status_label
        label["text"] = text or self._tr.t("settings.general.saved")

        def _clear():
            try:
                label.config(text="")
            except Exception:  # pragma: no cover - window already gone
                pass

        try:
            label.after(4000, _clear)
        except Exception:  # pragma: no cover - window already gone
            pass

    def _changed(self) -> None:
        """Settings mutated: persist-side effects then tell the app."""
        self._flash_saved()
        if self._on_changed is not None:
            try:
                self._on_changed()
            except Exception:  # noqa: BLE001 - a settings bug must not kill UI
                log.exception("settings apply failed")

    # -- tab 1: general --------------------------------------------------
    def _build_general(self, parent: ttk.Frame) -> None:
        tr = self._tr
        settings = self._controller.settings
        pad = {"padx": 8, "pady": 4}

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        ttk.Label(row, text=tr.t("settings.general.language")).pack(
            side="left")
        lang = ttk.Combobox(row, state="readonly", width=14,
                            values=[tr.t("settings.general.lang_zh"),
                                    tr.t("settings.general.lang_en")])
        lang.current(0 if settings.language == "zh" else 1)
        lang.pack(side="left", padx=(12, 0))
        lang.bind("<<ComboboxSelected>>", lambda e: self._apply_language(lang))

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        ttk.Label(row, text=tr.t("settings.general.display_mode")).pack(
            side="left")
        mode = tk.StringVar(value=settings.display_mode)
        ttk.Radiobutton(row, text=tr.t("settings.general.mode_bar"),
                        variable=mode, value="bar",
                        command=lambda: self._apply_mode(mode)).pack(
            side="left", padx=(12, 0))
        ttk.Radiobutton(row, text=tr.t("settings.general.mode_percent"),
                        variable=mode, value="percent",
                        command=lambda: self._apply_mode(mode)).pack(
            side="left", padx=(8, 0))

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        ttk.Label(row, text=tr.t("settings.general.theme")).pack(
            side="left")
        theme_var = tk.StringVar(value=settings.theme)
        for value, key in (("dark", "settings.theme.dark"),
                           ("light", "settings.theme.light"),
                           ("system", "settings.theme.system")):
            ttk.Radiobutton(
                row, text=tr.t(key), variable=theme_var, value=value,
                command=lambda v=theme_var: self._apply_theme_mode(v)).pack(
                side="left", padx=(12, 0))

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        ttk.Label(row, text=tr.t("settings.general.refresh_interval")).pack(
            side="left")
        interval = tk.StringVar(value=str(int(settings.refresh_interval)))
        spin = ttk.Spinbox(row, from_=15, to=3600, width=8,
                           textvariable=interval)
        spin.pack(side="left", padx=(12, 0))
        spin.bind("<Return>",
                  lambda e: self._apply_interval(interval))
        spin.bind("<FocusOut>",
                  lambda e: self._apply_interval(interval))

        def _checkbox(parent, key, label):
            var = tk.BooleanVar(value=getattr(settings, key))
            cb = ttk.Checkbutton(parent, text=label, variable=var)
            cb.pack(anchor="w", **pad)
            return var, cb

        parent.columnconfigure(0, weight=1)
        var_boot, cb_boot = _checkbox(parent, "start_on_boot",
                                      tr.t("settings.general.start_on_boot"))
        cb_boot.config(command=lambda: self._apply_autostart(var_boot))
        var_tray, cb_tray = _checkbox(parent, "minimize_to_tray",
                                      tr.t("settings.general.minimize_to_tray"))
        cb_tray.config(command=lambda: self._apply_flag(
            "minimize_to_tray", var_tray))
        var_alerts, cb_alerts = _checkbox(parent, "alerts_enabled",
                                          tr.t("settings.general.alerts_master"))
        cb_alerts.config(command=lambda: self._apply_flag(
            "alerts_enabled", var_alerts))

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        ttk.Label(row, text=tr.t("settings.general.alert_cooldown")).pack(
            side="left")
        cooldown = tk.StringVar(
            value=str(int(settings.alert_cooldown_minutes)))
        cspin = ttk.Spinbox(row, from_=0, to=1440, width=8,
                            textvariable=cooldown)
        cspin.pack(side="left", padx=(12, 0))
        cspin.bind("<Return>", lambda e: self._apply_cooldown(cooldown))
        cspin.bind("<FocusOut>", lambda e: self._apply_cooldown(cooldown))

        ttk.Separator(parent).pack(fill="x", pady=10)
        ttk.Label(parent, text=tr.t("settings.general.about"),
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", **pad)
        ttk.Label(parent, text=tr.t("settings.general.about_text",
                                    version=_version()),
                  wraplength=620, justify="left").pack(anchor="w", **pad)

    def _apply_language(self, combobox: ttk.Combobox) -> None:
        lang = "zh" if combobox.current() == 0 else "en"
        self._controller.settings.language = lang
        self._tr = Translator(lang)
        self._changed()
        self._rebuild()

    def _rebuild(self) -> None:
        """Recreate the window content in the new language."""
        win = self._window
        if win is None or not win.winfo_exists():
            return
        for child in win.winfo_children():
            child.destroy()
        self._threshold_widgets = {}
        self._alert_switch_vars = {}
        self._build(win)
        self._reload_accounts()

    def _apply_mode(self, var: tk.StringVar) -> None:
        self._controller.settings.display_mode = var.get()
        self._changed()

    def _apply_theme_mode(self, var: tk.StringVar) -> None:
        """Theme radio clicked: persist "dark" | "light" | "system"; the
        app re-applies the palette and rebuilds every surface (including
        this window) immediately."""
        self._controller.settings.theme = var.get()
        self._changed()

    def _apply_interval(self, var: tk.StringVar) -> None:
        try:
            self._controller.settings.refresh_interval = float(var.get())
            self._changed()
        except ValueError:
            var.set(str(int(self._controller.settings.refresh_interval)))

    def _apply_cooldown(self, var: tk.StringVar) -> None:
        try:
            self._controller.settings.alert_cooldown_minutes = float(var.get())
        except ValueError:
            var.set(str(int(self._controller.settings.alert_cooldown_minutes)))

    def _apply_autostart(self, var: tk.BooleanVar) -> None:
        from ..autostart import sync

        wanted = var.get()
        ok = sync(wanted)
        self._controller.settings.start_on_boot = wanted
        if not ok:
            var.set(not wanted)
            self._flash_saved(self._tr.t(
                "settings.general.autostart_failed", error="registry"))
            return
        self._changed()

    def _apply_flag(self, key: str, var: tk.BooleanVar) -> None:
        setattr(self._controller.settings, key, var.get())
        self._changed()

    # -- tab 2: alerts ---------------------------------------------------
    def _build_alerts(self, parent: ttk.Frame) -> None:
        tr = self._tr
        self._threshold_widgets = {}
        self._alert_switch_vars: dict[str, tk.BooleanVar] = {}
        ttk.Label(parent, text=tr.t("settings.alerts.explain"),
                  wraplength=640, justify="left").pack(anchor="w", pady=(0, 10))

        items = self._alert_items()
        if not items:
            ttk.Label(parent, text=tr.t("settings.alerts.no_thresholds")
                      ).pack(anchor="w")
            return

        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(3, weight=1)
        ttk.Label(frame, text=tr.t("settings.alerts.enable"),
                  font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Label(frame, text=tr.t("settings.alerts.item"),
                  font=("Segoe UI", 9, "bold")).grid(row=0, column=1,
                                                     sticky="w", padx=(0, 12))
        ttk.Label(frame, text=tr.t("settings.alerts.threshold"),
                  font=("Segoe UI", 9, "bold")).grid(row=0, column=2,
                                                     sticky="w", padx=(0, 8))
        ttk.Label(frame, text=tr.t("settings.alerts.unit"),
                  font=("Segoe UI", 9, "bold")).grid(row=0, column=3,
                                                     sticky="w")

        for i, (key, provider_name, resource_label, kind, value) in enumerate(
                items, start=1):
            provider, _, resource = key.partition(".")
            enabled = self._controller.settings.alert_item_enabled(
                provider, resource)
            var = tk.BooleanVar(value=enabled)
            cb = ttk.Checkbutton(
                frame, variable=var,
                command=lambda k=key, v=var: self._apply_alert_switch(k, v))
            cb.grid(row=i, column=0, sticky="w", padx=(0, 12), pady=3)
            self._alert_switch_vars[key] = var
            ttk.Label(frame, text=f"{provider_name} · {resource_label}").grid(
                row=i, column=1, sticky="w", padx=(0, 12), pady=3)
            if kind == "state":
                state_value = tr.t("settings.alerts.state")
                ttk.Label(frame, text=state_value).grid(
                    row=i, column=2, sticky="w", padx=(0, 8), pady=3)
                unit = ""
            else:
                entry = _style_entry(tk.Entry(frame, width=10,
                                              justify="right"))
                entry.insert(0, f"{value:g}" if value is not None else "")
                entry.grid(row=i, column=2, sticky="w", padx=(0, 8), pady=3)
                self._threshold_widgets[key] = entry
                entry.bind("<Return>", lambda e, k=key: self._apply_threshold(k))
                entry.bind("<FocusOut>",
                           lambda e, k=key: self._apply_threshold(k))
                unit = (tr.t("settings.alerts.pct") if kind == "percent"
                        else tr.t("settings.alerts.money"))
            ttk.Label(frame, text=unit).grid(row=i, column=3, sticky="w",
                                             pady=3)
        ttk.Label(frame, text=tr.t("settings.alerts.disabled")).grid(
            row=len(items) + 1, column=0, columnspan=4, sticky="w",
            pady=(10, 0))

    def _apply_alert_switch(self, key: str, var: tk.BooleanVar) -> None:
        provider, _, resource = key.partition(".")
        self._controller.settings.set_alert_item_enabled(
            provider, resource, var.get())
        self._changed()

    def _alert_items(self) -> list[tuple[str, str, str, str, float | None]]:
        """[(key, provider_name, resource_label, kind, value)]"""
        out: list[tuple] = []
        info = self._controller.registered_providers
        settings = self._controller.settings
        for pid, meta in info.items():
            for resource, kind in meta.get("resources", []):
                key = f"{pid}.{resource}"
                value = settings.threshold(pid, resource)
                out.append((key, meta.get("name", pid),
                            _resource_label(resource), kind, value))
        return out

    def _apply_threshold(self, key: str) -> None:
        entry = self._threshold_widgets.get(key)
        if entry is None:
            return
        raw = entry.get().strip()
        provider, _, resource = key.partition(".")
        if raw == "":
            self._controller.settings.set_threshold(provider, resource, None)
        else:
            try:
                # negative thresholds are allowed (e.g. alert when the
                # balance is overdrawn below -5)
                value = float(raw)
                self._controller.settings.set_threshold(provider, resource,
                                                         value)
            except ValueError:
                current = self._controller.settings.threshold(provider,
                                                              resource)
                entry.delete(0, "end")
                entry.insert(0, f"{current:g}" if current is not None else "")
                return
        self._changed()

    # -- tab 3: accounts -------------------------------------------------
    def _build_accounts(self, parent: ttk.Frame) -> None:
        tr = self._tr
        ttk.Label(parent, text=tr.t("settings.accounts.explain"),
                  wraplength=640, justify="left").pack(anchor="w", pady=(0, 8))

        tree = ttk.Treeview(
            parent,
            columns=("provider", "account", "credential", "enabled",
                     "dashboard"),
            show="headings", height=8)
        tree.heading("provider", text=tr.t("common.provider"))
        tree.heading("account", text=tr.t("common.account"))
        tree.heading("credential", text=tr.t("settings.accounts.credential"))
        tree.heading("enabled", text=tr.t("common.enabled"))
        tree.heading("dashboard", text=tr.t("settings.accounts.dashboard"))
        tree.column("provider", width=130)
        tree.column("account", width=170)
        tree.column("credential", width=80)
        tree.column("enabled", width=60)
        tree.column("dashboard", width=60, anchor="center")
        tree.pack(fill="both", expand=True)
        self._accounts_tree = tree

        btns = ttk.Frame(parent)
        btns.pack(fill="x", pady=(8, 4))
        ttk.Button(btns, text=tr.t("settings.accounts.add"),
                   command=self._add_account_dialog).pack(side="left")
        self._accounts_btn_connect = ttk.Button(
            btns, text=tr.t("settings.accounts.connect"),
            command=self._toggle_account)
        self._accounts_btn_connect.pack(side="left", padx=(8, 0))
        self._accounts_btn_current = ttk.Button(
            btns, text=tr.t("settings.accounts.switch"),
            command=self._make_current)
        self._accounts_btn_current.pack(side="left", padx=(8, 0))
        self._accounts_btn_dashboard = ttk.Button(
            btns, text=tr.t("settings.accounts.toggle_dashboard"),
            command=self._toggle_dashboard_visibility)
        self._accounts_btn_dashboard.pack(side="left", padx=(8, 0))
        self._accounts_btn_credential = ttk.Button(
            btns, text=tr.t("settings.accounts.credential") + "…",
            command=self._credential_dialog)
        self._accounts_btn_credential.pack(side="left", padx=(8, 0))
        self._accounts_btn_delete = ttk.Button(
            btns, text=tr.t("common.delete"),
            command=self._delete_account)
        self._accounts_btn_delete.pack(side="left", padx=(8, 0))
        ttk.Label(parent, text=tr.t("settings.accounts.hint"),
                  foreground=th.C_DIM).pack(anchor="w", pady=(2, 0))
        ttk.Label(parent, text=tr.t("settings.accounts.dashboard_hint"),
                  foreground=th.C_DIM, wraplength=640, justify="left").pack(
            anchor="w", pady=(2, 0))

    def _selected_account(self) -> tuple[str, str] | None:
        tree = self._accounts_tree
        if tree is None:
            return None
        sel = tree.selection()
        if not sel:
            return None
        return self._accounts_items.get(str(sel[0]))

    def _reload_accounts(self) -> None:
        tree = self._accounts_tree
        if tree is None:
            return
        tr = self._tr
        settings = self._controller.settings
        tree.delete(*tree.get_children())
        self._accounts_items = {}
        for acc in self._controller.accounts():
            provider = str(acc.get("provider", ""))
            account_id = str(acc.get("id", ""))
            enabled = bool(acc.get("enabled", True))
            has_cred = self._controller.has_account_credential(
                provider, account_id)
            current = settings.active_account(provider) == account_id
            visible = settings.is_card_visible(provider, account_id)
            name = str(acc.get("name", account_id))
            if current:
                name += f"  ★"
            iid = f"{provider}|{account_id}"
            self._accounts_items[iid] = (provider, account_id)
            tree.insert("", "end", iid=iid, values=(
                provider,
                name,
                tr.t("settings.accounts.set") if has_cred
                else tr.t("settings.accounts.missing"),
                tr.t("common.yes") if enabled else tr.t("common.no"),
                tr.t("settings.accounts.show") if visible
                else tr.t("settings.accounts.hide"),
            ))

    def _toggle_dashboard_visibility(self) -> None:
        """Show/hide the selected account's card on the main window."""
        sel = self._selected_account()
        if sel is None:
            return
        provider, account_id = sel
        settings = self._controller.settings
        visible = settings.is_card_visible(provider, account_id)
        settings.set_card_visible(provider, account_id, not visible)
        self._reload_accounts()
        self._changed()

    def _toggle_account(self) -> None:
        sel = self._selected_account()
        if sel is None:
            return
        provider, account_id = sel
        for acc in self._controller.accounts():
            if acc.get("provider") == provider and acc.get("id") == account_id:
                enabled = not bool(acc.get("enabled", True))
                self._controller.set_account_enabled(provider, account_id,
                                                     enabled)
                break
        self._reload_accounts()
        self._changed()

    def _make_current(self) -> None:
        sel = self._selected_account()
        if sel is None:
            return
        self._controller.set_active_account(*sel)
        self._reload_accounts()
        self._changed()

    def _delete_account(self) -> None:
        sel = self._selected_account()
        if sel is None:
            return
        provider, account_id = sel
        name = account_id
        for acc in self._controller.accounts():
            if acc.get("provider") == provider and acc.get("id") == account_id:
                name = str(acc.get("name", account_id))
                break
        tr = self._tr
        if not messagebox.askyesno(
                tr.t("settings.tab.accounts"),
                tr.t("settings.accounts.delete_confirm", name=name),
                parent=self._window):
            return
        delete_cred = messagebox.askyesno(
            tr.t("settings.tab.accounts"),
            tr.t("settings.accounts.delete_credential"),
            parent=self._window)
        if delete_cred:
            self._controller.clear_account_credential(provider, account_id)
        self._controller.remove_account(provider, account_id)
        self._reload_accounts()
        self._changed()

    def _credential_dialog(self) -> None:
        sel = self._selected_account()
        if sel is None or self._window is None:
            return
        provider, account_id = sel
        tr = self._tr
        win = tk.Toplevel(self._window)
        win.title(tr.t("settings.accounts.credential_dialog_title",
                       account=account_id))
        win.transient(self._window)
        win.resizable(False, False)
        win.configure(bg=th.C_BG)
        fx.round_corners(win)
        fx.dark_title_bar(win, dark=th.current.dark)
        ttk.Label(win, text=tr.t("settings.accounts.credential_explain"),
                  wraplength=460, justify="left").pack(
            padx=14, pady=(12, 8), anchor="w")
        entry = _style_entry(tk.Entry(win, width=52, show="•"))
        entry.pack(padx=14, pady=(0, 8))
        entry.focus_set()
        btns = ttk.Frame(win)
        btns.pack(pady=(0, 12))

        def save():
            self._controller.set_account_credential(provider, account_id,
                                                    entry.get())
            win.destroy()
            self._reload_accounts()
            self._flash_saved(tr.t("settings.accounts.credential_saved"))

        ttk.Button(btns, text=tr.t("common.save"),
                   command=save).pack(side="left")
        ttk.Button(btns, text=tr.t("common.cancel"),
                   command=win.destroy).pack(side="left", padx=(8, 0))
        entry.bind("<Return>", lambda e: save())

    def _add_account_dialog(self) -> None:
        if self._window is None:
            return
        tr = self._tr
        info = self._controller.registered_providers
        win = tk.Toplevel(self._window)
        win.title(tr.t("settings.accounts.add_title"))
        win.transient(self._window)
        win.resizable(False, False)
        win.configure(bg=th.C_BG)
        fx.round_corners(win)
        fx.dark_title_bar(win, dark=th.current.dark)

        grid = ttk.Frame(win)
        grid.pack(padx=14, pady=12)
        grid.columnconfigure(1, weight=1)
        ttk.Label(grid, text=tr.t("settings.accounts.add_provider")).grid(
            row=0, column=0, sticky="w", padx=(0, 10), pady=3)
        provider_var = tk.StringVar()
        provider_box = ttk.Combobox(
            grid, state="readonly", width=30, textvariable=provider_var,
            values=[f"{m.get('name', pid)} ({pid})"
                    for pid, m in info.items()])
        provider_box.current(0)
        provider_box.grid(row=0, column=1, sticky="ew", pady=3)

        ttk.Label(grid, text=tr.t("settings.accounts.add_name")).grid(
            row=1, column=0, sticky="w", padx=(0, 10), pady=3)
        name_var = tk.StringVar()
        _style_entry(tk.Entry(grid, textvariable=name_var, width=32)).grid(
            row=1, column=1, sticky="ew", pady=3)

        ttk.Label(grid, text=tr.t("settings.accounts.add_key")).grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=3)
        key_var = tk.StringVar()
        _style_entry(tk.Entry(grid, textvariable=key_var, width=32,
                              show="•")).grid(row=2, column=1, sticky="ew",
                                              pady=3)
        ttk.Label(grid, text=tr.t("settings.accounts.add_key_placeholder"),
                  foreground=th.C_DIM).grid(row=3, column=1, sticky="w")

        err = tk.Label(win, text="", fg=th.C_ERR, bg=th.C_BG)
        err.pack(padx=14)

        btns = ttk.Frame(win)
        btns.pack(pady=(0, 12))

        def submit():
            provider = provider_box.get()
            pid = provider.split(" (")[-1].rstrip(")")
            name = name_var.get().strip() or pid
            account_id = _normalize(name) or "main"
            if not self._controller.add_account(pid, account_id, name, True):
                err["text"] = tr.t("settings.accounts.duplicate")
                return
            key = key_var.get().strip()
            if key:
                self._controller.set_account_credential(pid, account_id, key)
            win.destroy()
            self._reload_accounts()
            self._changed()

        ttk.Button(btns, text=tr.t("settings.accounts.add_btn"),
                   command=submit).pack(side="left")
        ttk.Button(btns, text=tr.t("common.cancel"),
                   command=win.destroy).pack(side="left", padx=(8, 0))
        win.bind("<Return>", lambda e: submit())


def _normalize(text: str) -> str:
    out = []
    for ch in text.strip().lower():
        if ch.isalnum() or ch in ("-", "_"):
            out.append(ch)
        else:
            out.append("-")
    return "".join(out).strip("-")[:32]


def _resource_label(resource: str) -> str:
    return {
        "5h": "5h",
        "daily": "Daily",
        "weekly": "Weekly",
        "monthly": "Monthly",
        "primary": "Primary",
        "secondary": "Secondary",
        "credits": "Credits",
        "balance": "Balance",
    }.get(resource, resource)


def _version() -> str:
    try:
        from .. import __version__

        return str(__version__)
    except Exception:  # pragma: no cover - defensive
        return ""
