"""Unit tests: the theme system (dark/light palettes, set_theme,
"system" resolution, status colors)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor.gui import theme as th
from usage_monitor.gui import format as fmt


class ThemePaletteTest(unittest.TestCase):
    def setUp(self):
        self._saved = th.current.name
        th.set_theme("dark")

    def tearDown(self):
        th.set_theme(self._saved)

    def test_both_themes_expose_every_palette_key(self):
        """Dark and light must carry the same keys so a switch can never
        leave a widget referencing a missing color."""
        dark_keys = set(vars(th.DARK)) - {"name", "dark"}
        light_keys = set(vars(th.LIGHT)) - {"name", "dark"}
        self.assertEqual(dark_keys, light_keys)
        self.assertIn("C_BG", dark_keys)
        self.assertIn("PANEL_BG", dark_keys)
        self.assertIn("STATUS_BORDER", dark_keys)
        self.assertIn("STATUS_COLORS", dark_keys)
        self.assertIn("ERR_BTN_BG", dark_keys)

    def test_default_theme_is_dark(self):
        self.assertEqual(th.current.name, "dark")
        self.assertTrue(th.current.dark)
        self.assertEqual(th.C_BG, "#0d1320")
        self.assertEqual(th.C_TEXT, "#e8eef7")

    def test_set_theme_light_rebinds_module_names(self):
        th.set_theme("light")
        self.assertEqual(th.current.name, "light")
        self.assertFalse(th.current.dark)
        # the module-level names follow the active theme
        self.assertEqual(th.C_BG, "#eef2f7")
        self.assertEqual(th.C_CARD, "#ffffff")
        self.assertEqual(th.C_TEXT, "#0f172a")
        self.assertEqual(th.PANEL_BG, "#f6f9fd")
        # status colors switch to the light-tuned set
        self.assertEqual(th.STATUS_COLORS["ok"], "#059669")

    def test_set_theme_unknown_falls_back_to_dark(self):
        th.set_theme("banana")
        self.assertEqual(th.current.name, "dark")

    def test_switch_back_to_dark(self):
        th.set_theme("light")
        th.set_theme("dark")
        self.assertEqual(th.current.name, "dark")
        self.assertEqual(th.C_BG, "#0d1320")

    def test_resolve_theme_modes(self):
        self.assertEqual(th.resolve_theme("dark"), "dark")
        self.assertEqual(th.resolve_theme("light"), "light")
        self.assertEqual(th.resolve_theme("system"), "dark")
        with patch("usage_monitor.gui.theme.system_prefers_light",
                   return_value=True):
            self.assertEqual(th.resolve_theme("system"), "light")
        with patch("usage_monitor.gui.theme.system_prefers_light",
                   return_value=False):
            self.assertEqual(th.resolve_theme("system"), "dark")
        # unknown modes resolve to dark (heritage look)
        self.assertEqual(th.resolve_theme("banana"), "dark")

    def test_status_colors_follow_theme(self):
        self.assertEqual(fmt.status_colors()["ok"], th.STATUS_COLORS["ok"])
        th.set_theme("light")
        self.assertEqual(fmt.status_colors()["ok"], "#059669")
        self.assertNotEqual(fmt.status_colors()["ok"],
                            th.DARK.STATUS_COLORS["ok"])
        th.set_theme("dark")
        self.assertEqual(fmt.status_colors()["ok"], "#34d399")

    def test_light_status_colors_have_contrast_on_white(self):
        """Light-theme status colors must be dark enough to read on the
        white card surface (rough luminance sanity check)."""
        th.set_theme("light")

        def luminance(hex_color: str) -> float:
            r = int(hex_color[1:3], 16) / 255.0
            g = int(hex_color[3:5], 16) / 255.0
            b = int(hex_color[5:7], 16) / 255.0
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        for status in ("ok", "warning", "error", "unavailable"):
            lum = luminance(th.STATUS_COLORS[status])
            self.assertLess(lum, 0.55,
                            f"{status} color {th.STATUS_COLORS[status]} "
                            f"too light for white cards")
        # and dark-theme text colors stay light for the navy page
        th.set_theme("dark")
        self.assertGreater(luminance(th.C_TEXT), 0.7)


if __name__ == "__main__":
    unittest.main()
