"""Shared visual themes for the GUI — "Aurora Night" (dark) + "Aurora Day" (light).

The whole app — main window, tray quick panel, settings, help, detail
dialogs — shares one palette per theme so every surface feels like part of
the same instrument.  Two themes are shipped:

- ``DARK``  "Aurora Night": deep night-blue dashboard with an aurora accent
  (teal → violet): near-black navy page, raised card surfaces with hairline
  borders, status colors tuned for dark backgrounds.
- ``LIGHT`` "Aurora Day": the same design language on a soft slate page with
  white cards and deeper status colors (picked for contrast on light
  surfaces).

The user picks "dark" / "light" / "system" in Settings → General; in
"system" mode the app follows the Windows light/dark preference
(AppsUseLightTheme) and switches live when Windows switches.

How the palette is shared: every color (and the ``STATUS_COLORS`` /
``STATUS_BORDER`` maps) is a module-level name here — the single source of
truth.  ``set_theme()`` rebinds those names to the selected theme's values,
so widgets that read ``theme.C_BG`` (or ``from . import theme as th`` +
``th.C_BG``) at build OR render time always see the current theme.  The
module-level names are rebound in place, which is why consumers must access
them through the module (``th.C_BG``), never ``from .theme import C_BG``
(that would copy a stale value at import time).

Fonts (Segoe UI) are shared by both themes:
    FONT_TITLE   window / section titles (13 bold)
    FONT_CARD    card titles (11 bold)
    FONT_BODY    regular text (10)
    FONT_SMALL   captions (8)
    FONT_MONO    numbers / monospace (Consolas 9)
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class Theme:
    """One immutable palette; every attribute is a color or color map."""

    def __init__(self, name: str, *, dark: bool, **palette: str):
        self.name = name
        self.dark = dark
        for key, value in palette.items():
            setattr(self, key, value)


# ---------------------------------------------------------------------------
# Aurora Night (dark) — the original design.
# ---------------------------------------------------------------------------
DARK = Theme(
    "dark", dark=True,
    # surfaces
    C_BG="#0d1320",             # deep night navy page
    C_BG_ALT="#111827",         # raised page band
    C_CARD="#151d2c",           # card surface
    C_CARD_HI="#1b2536",        # card surface while hovered
    C_FIELD="#0f1622",          # inputs / tree fields
    C_BORDER="#243048",         # hairline borders
    C_BORDER_HI="#3b4a6b",      # strong hairlines / hover borders
    C_HOVER="#5eead4",          # card border while hovered (bright teal)
    # status
    C_OK="#34d399",             # healthy / emerald
    C_WARN="#fbbf24",           # warning / amber
    C_ERR="#f87171",            # error / coral
    C_DIM="#8fa3c0",            # secondary text
    C_FAINT="#5c6f8f",          # tertiary text
    # accents
    C_ACCENT="#2dd4bf",         # primary action teal
    C_ACCENT_HI="#5eead4",      # hovered teal
    C_ACCENT2="#8b5cf6",        # aurora violet
    C_ACCENT2_HI="#a78bfa",     # lighter violet
    C_TEXT="#e8eef7",           # primary text
    C_BAR_BG="#1f2b3e",         # quota bar track
    C_LINK="#38bdf8",           # links
    # long-form / onboarding / buttons
    C_SOFT_TEXT="#b9c8de",      # long-form reading text (help window)
    C_ONBOARD_BG="#131b2b",     # first-run callout
    C_ONBOARD_BORDER="#39456b",
    C_ONBOARD_TEXT="#c9d4e4",
    C_BTN_GO="#2dd4bf",         # "add OpenCode Go" (bright teal)
    C_BTN_GO_ACTIVE="#5eead4",
    C_BTN_GO_FG="#03251f",      # dark text on bright teal
    C_BTN_ZEN="#8b5cf6",        # "add OpenCode Zen" (violet)
    C_BTN_ZEN_ACTIVE="#a78bfa",
    C_BTN_ZEN_FG="#170b33",
    C_BTN_MORE="#2a3850",       # "more models" neutral steel
    C_BTN_MORE_ACTIVE="#36486b",
    C_BTN_SOFT="#1d2839",       # flat neutral button (header / card actions)
    C_BTN_SOFT_ACTIVE="#2a3850",
    # ttk widget surfaces (notebook tabs, selection, scrollbars)
    TAB_BG="#1a2334",
    TAB_ACTIVE="#243048",
    SELECT_BG="#1e3a4a",
    BTN_PRESSED="#161e2c",
    BTN_DISABLED="#182030",
    SCROLL="#2b3a55",
    SCROLL_ACTIVE="#3b4a6b",
    # per-status card hairline tints (main window cards)
    STATUS_BORDER={
        "warning": "#3f3a22",
        "error": "#452430",
        "unavailable": "#2b3548",
    },
    # errors toggle button when there is something to show
    ERR_BTN_BG="#2a1c22",
    ERR_BTN_HI="#3a2530",
    # tray hover preview panel
    PANEL_BG="#121a28",
    PANEL_BG_HOVER="#0e1521",
    PANEL_TEXT="#e8eef7",
    PANEL_DIM="#8fa3c0",
    PANEL_BORDER="#2b3a55",
    PANEL_SEP="#1f2a3d",
    PANEL_BTN="#1e2939",
    PANEL_BTN_ACTIVE="#2b3a55",
    # status color map (status -> color), used by cards / hero / panel
    STATUS_COLORS={
        "ok": "#34d399",
        "warning": "#fbbf24",
        "error": "#f87171",
        "unavailable": "#8fa3c0",
        "disabled": "#5c6f8f",
    },
)

# ---------------------------------------------------------------------------
# Aurora Day (light) — same design language, tuned for light surfaces.
# ---------------------------------------------------------------------------
LIGHT = Theme(
    "light", dark=False,
    # surfaces
    C_BG="#eef2f7",             # soft slate page
    C_BG_ALT="#e3e9f2",         # raised page band
    C_CARD="#ffffff",           # card surface
    C_CARD_HI="#f2f6fb",        # card surface while hovered
    C_FIELD="#ffffff",          # inputs / tree fields
    C_BORDER="#d4dde9",         # hairline borders
    C_BORDER_HI="#a7b6cc",      # strong hairlines / hover borders
    C_HOVER="#0d9488",          # card border while hovered (deep teal)
    # status
    C_OK="#059669",             # healthy / emerald
    C_WARN="#b45309",           # warning / amber (dark enough on white)
    C_ERR="#dc2626",            # error / red
    C_DIM="#5b6b84",            # secondary text
    C_FAINT="#8a99b0",          # tertiary text
    # accents
    C_ACCENT="#0d9488",         # primary action teal
    C_ACCENT_HI="#0f766e",      # hovered teal
    C_ACCENT2="#7c3aed",        # aurora violet
    C_ACCENT2_HI="#6d28d9",     # deeper violet
    C_TEXT="#0f172a",           # primary text
    C_BAR_BG="#dbe3ee",         # quota bar track
    C_LINK="#0369a1",           # links
    # long-form / onboarding / buttons
    C_SOFT_TEXT="#334155",      # long-form reading text (help window)
    C_ONBOARD_BG="#e9f1fc",     # first-run callout (light blue tint)
    C_ONBOARD_BORDER="#b6c9e6",
    C_ONBOARD_TEXT="#334155",
    C_BTN_GO="#0d9488",         # "add OpenCode Go" (teal)
    C_BTN_GO_ACTIVE="#0f766e",
    C_BTN_GO_FG="#ffffff",      # white text on teal
    C_BTN_ZEN="#7c3aed",        # "add OpenCode Zen" (violet)
    C_BTN_ZEN_ACTIVE="#6d28d9",
    C_BTN_ZEN_FG="#ffffff",
    C_BTN_MORE="#dfe6f0",       # "more models" neutral steel
    C_BTN_MORE_ACTIVE="#ccd8e8",
    C_BTN_SOFT="#e4eaf3",       # flat neutral button (header / card actions)
    C_BTN_SOFT_ACTIVE="#d3deeb",
    # ttk widget surfaces (notebook tabs, selection, scrollbars)
    TAB_BG="#dfe6f0",
    TAB_ACTIVE="#c9d5e5",
    SELECT_BG="#cfe0f5",
    BTN_PRESSED="#d6dfec",
    BTN_DISABLED="#edf1f7",
    SCROLL="#c3cedd",
    SCROLL_ACTIVE="#a7b6cc",
    # per-status card hairline tints (main window cards)
    STATUS_BORDER={
        "warning": "#e8d9a8",
        "error": "#eebfc4",
        "unavailable": "#c7d2e0",
    },
    # errors toggle button when there is something to show
    ERR_BTN_BG="#fbe4e6",
    ERR_BTN_HI="#f6cdd1",
    # tray hover preview panel
    PANEL_BG="#f6f9fd",
    PANEL_BG_HOVER="#eef3fa",
    PANEL_TEXT="#16233a",
    PANEL_DIM="#5b6b84",
    PANEL_BORDER="#c4d0e0",
    PANEL_SEP="#dce4ef",
    PANEL_BTN="#e6edf6",
    PANEL_BTN_ACTIVE="#d3deeb",
    # status color map (status -> color), used by cards / hero / panel
    STATUS_COLORS={
        "ok": "#059669",
        "warning": "#b45309",
        "error": "#dc2626",
        "unavailable": "#5b6b84",
        "disabled": "#8a99b0",
    },
)

THEMES = {DARK.name: DARK, LIGHT.name: LIGHT}

# The active theme.  All module-level color names below mirror it; never
# import those names with ``from .theme import ...`` — read them through the
# module (``th.C_BG``) so they always resolve to the current theme.
current = DARK

# Bind the module-level palette names at import time (starting with DARK).
# ``set_theme()`` rebinds them to the active theme's values, so attribute
# access through the module always yields the current palette.  Names must
# exist from the start because some consumers use them as default argument
# values evaluated at import time (those defaults are then resolved again
# at call time, see e.g. app._flat_button).
for _key, _value in vars(current).items():
    if _key in ("name", "dark"):
        continue
    globals()[_key] = _value
del _key, _value


def set_theme(name: str) -> str:
    """Activate the named theme ("dark" | "light"); rebinds every palette
    name to the new theme's values.  Returns the effective theme name."""
    global current
    theme = THEMES.get(name, DARK)
    if theme is not current:
        current = theme
        for key, value in vars(theme).items():
            if key in ("name", "dark"):
                continue
            globals()[key] = value
        log.info("theme switched to %s", theme.name)
    return current.name


def system_prefers_light() -> bool:
    """True when Windows is in light-app mode (AppsUseLightTheme = 1).

    Reads HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\
    Personalize.  Non-Windows platforms and unreadable registries default
    to dark (the app's heritage look)."""
    try:
        import winreg
    except ImportError:  # pragma: no cover - non-Windows
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return bool(value)
    except OSError:
        return False
    except Exception:  # noqa: BLE001 - best effort
        log.debug("system theme detection failed", exc_info=True)
        return False


def resolve_theme(mode: str) -> str:
    """Effective theme name for a settings value: "dark" | "light" always
    win; "system" resolves to the Windows preference."""
    if mode == "light":
        return "light"
    if mode == "system":
        return "light" if system_prefers_light() else "dark"
    return "dark"


# -- fonts -----------------------------------------------------------------
FONT_TITLE = ("Segoe UI", 13, "bold")
FONT_CARD = ("Segoe UI", 11, "bold")
FONT_BODY = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 8)
FONT_MONO = ("Consolas", 9)
FONT_BIG_NUMBER = ("Segoe UI", 16, "bold")


def apply_ttk_style(style, font=FONT_BODY) -> None:
    """Theme-styling for the ttk widgets (settings window, detail dialog,
    treeview, combobox popdowns…) so they match the active theme instead of
    the raw Vista defaults.

    ``style`` is a ``ttk.Style`` bound to the app root; ``font`` is the
    (already UI-scaled) body font.  Only options the "clam" theme honors
    are touched — the rest keep the native Windows look.
    """
    try:
        root = style.master
        # combobox dropdown listbox: ttk cannot style it directly, use the
        # Tk option database so popdowns match the active theme
        for opt, value in (
            ("*TCombobox*Listbox.background", C_FIELD),
            ("*TCombobox*Listbox.foreground", C_TEXT),
            ("*TCombobox*Listbox.selectBackground", SELECT_BG),
            ("*TCombobox*Listbox.selectForeground", C_TEXT),
            ("*TCombobox*Listbox.borderWidth", 1),
            ("*TCombobox*Listbox.relief", "flat"),
            ("*TCombobox*Listbox.highlightThickness", 0),
            ("*TCombobox*Listbox.font", font),
        ):
            root.option_add(opt, value)
    except Exception:  # pragma: no cover - cosmetic
        pass

    # unstyled ttk widgets fall back to the theme's page colors
    style.configure(".", background=C_BG, foreground=C_TEXT,
                    fieldbackground=C_FIELD, bordercolor=C_BORDER,
                    lightcolor=C_BORDER, darkcolor=C_BORDER,
                    troughcolor=C_BG, arrowcolor=C_DIM,
                    insertcolor=C_TEXT, selectbackground=SELECT_BG,
                    selectforeground=C_TEXT, focuscolor=C_ACCENT,
                    font=font)

    # notebook tabs: quiet steel bar, selected tab with accent text
    style.configure("TNotebook", background=C_BG, borderwidth=0,
                    bordercolor=C_BG, tabmargins=(0, 4, 0, 0))
    style.configure("TNotebook.Tab", background=TAB_BG,
                    foreground=C_DIM, padding=(18, 7), borderwidth=0,
                    font=font)
    style.map("TNotebook.Tab",
              background=[("selected", C_CARD), ("active", TAB_ACTIVE)],
              foreground=[("selected", C_ACCENT_HI), ("active", C_TEXT)])

    # group boxes (detail dialog record cards): card surface on the page
    style.configure("TLabelframe", background=C_CARD, bordercolor=C_BORDER,
                    relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=C_CARD,
                    foreground=C_TEXT, font=(font[0], font[1], "bold"))

    # flat theme buttons
    style.configure("TButton", background=C_BTN_SOFT, foreground=C_TEXT,
                    bordercolor=C_BORDER, borderwidth=1, padding=(12, 6),
                    focuscolor=C_ACCENT, font=font)
    style.map("TButton",
              background=[("pressed", BTN_PRESSED),
                          ("active", C_BTN_SOFT_ACTIVE),
                          ("disabled", BTN_DISABLED)],
              foreground=[("disabled", C_FAINT)])

    # entries / spinboxes / comboboxes: theme fields, hairline borders
    for kind in ("TEntry", "TSpinbox", "TCombobox"):
        style.configure(kind, fieldbackground=C_FIELD, background=C_FIELD,
                        foreground=C_TEXT, insertcolor=C_TEXT,
                        bordercolor=C_BORDER, lightcolor=C_BORDER,
                        darkcolor=C_BORDER, padding=(6, 3), font=font,
                        arrowcolor=C_DIM)
        style.map(kind,
                  bordercolor=[("focus", C_ACCENT)],
                  lightcolor=[("focus", C_ACCENT)],
                  darkcolor=[("focus", C_ACCENT)],
                  fieldbackground=[("readonly", C_FIELD)],
                  foreground=[("disabled", C_FAINT)])

    # checkboxes / radio buttons: theme labels, accent indicators (clam
    # honors these — vista draws native white indicators)
    style.configure("TCheckbutton", background=C_BG, foreground=C_TEXT,
                    indicatorcolor=C_ACCENT, bordercolor=C_BORDER,
                    lightcolor=C_BG_ALT, darkcolor=C_BG_ALT, font=font)
    style.map("TCheckbutton",
              background=[("active", C_BG_ALT)],
              indicatorcolor=[("selected", C_ACCENT)],
              foreground=[("disabled", C_FAINT)])
    style.configure("TRadiobutton", background=C_BG, foreground=C_TEXT,
                    indicatorcolor=C_ACCENT, bordercolor=C_BORDER,
                    lightcolor=C_BG_ALT, darkcolor=C_BG_ALT, font=font)
    style.map("TRadiobutton",
              background=[("active", C_BG_ALT)],
              indicatorcolor=[("selected", C_ACCENT)],
              foreground=[("disabled", C_FAINT)])

    # accounts tree
    style.configure("Treeview", background=C_FIELD, fieldbackground=C_FIELD,
                    foreground=C_TEXT, borderwidth=0, rowheight=30,
                    font=font)
    style.configure("Treeview.Heading", background=TAB_BG,
                    foreground=C_DIM, font=(font[0], font[1], "bold"),
                    borderwidth=0, padding=(10, 6))
    style.map("Treeview",
              background=[("selected", SELECT_BG)],
              foreground=[("selected", C_TEXT)])
    style.map("Treeview.Heading", background=[("active", TAB_ACTIVE)])

    # scrollbars
    style.configure("Vertical.TScrollbar", background=SCROLL,
                    troughcolor=C_BG, borderwidth=0, arrowcolor=C_DIM)
    style.map("Vertical.TScrollbar", background=[("active", SCROLL_ACTIVE)])
    style.configure("Horizontal.TScrollbar", background=SCROLL,
                    troughcolor=C_BG, borderwidth=0, arrowcolor=C_DIM)
    style.map("Horizontal.TScrollbar", background=[("active", SCROLL_ACTIVE)])

    # separators
    style.configure("TSeparator", background=C_BORDER)
