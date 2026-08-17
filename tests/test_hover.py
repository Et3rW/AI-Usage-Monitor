"""Unit tests: tray-hover detection logic (no display, no mouse clicks).

The watcher only combines injected probes (icon rect, cursor pos, panel
state) — exactly what the app wires to the real Win32 calls, so the
show/hide decision can be tested without a tray icon.
"""

from __future__ import annotations

import unittest

from usage_monitor.gui.hover import HoverWatcher, rect_contains

ICON = (1800, 1040, 1832, 1072)     # typical tray icon rect (bottom-right)
PANEL = (1700, 900, 1860, 1030)     # panel shown just above the icon


class RectContainsTest(unittest.TestCase):
    def test_inside_and_outside(self):
        self.assertTrue(rect_contains(ICON, (1800, 1040)))
        self.assertTrue(rect_contains(ICON, (1816, 1056)))
        self.assertTrue(rect_contains(ICON, (1832, 1072)))  # inclusive edges
        self.assertFalse(rect_contains(ICON, (1799, 1056)))
        self.assertFalse(rect_contains(ICON, (1816, 1039)))
        self.assertFalse(rect_contains(ICON, (0, 0)))


class HoverWatcherTest(unittest.TestCase):
    def _watcher(self, **over):
        state = {"visible": False}
        calls: list[str] = []

        def make(**kw):
            defaults = dict(
                icon=lambda: ICON,
                cursor=lambda: (1816, 1056),
                visible=lambda: state["visible"],
                panel=lambda: PANEL,
                show=lambda: (state.update(visible=True), calls.append("show")),
                hide=lambda: (state.update(visible=False), calls.append("hide")),
            )
            defaults.update(kw)
            return (defaults["icon"], defaults["cursor"],
                    defaults["visible"], defaults["panel"],
                    defaults["show"], defaults["hide"], state, calls)

        icon, cursor, visible, panel, show, hide, state, calls = make(**over)
        w = HoverWatcher(icon, cursor, visible, panel, show, hide)
        return w, state, calls

    def test_cursor_over_icon_shows_panel(self):
        w, state, calls = self._watcher()
        self.assertEqual(w.poll(), "show")
        self.assertTrue(state["visible"])
        self.assertEqual(calls, ["show"])

    def test_no_repeat_while_hovering_icon(self):
        w, state, calls = self._watcher()
        w.poll()
        self.assertIsNone(w.poll(), "must not re-show while visible")
        self.assertEqual(calls, ["show"])

    def test_cursor_over_panel_keeps_it_open(self):
        w, state, calls = self._watcher(
            visible=lambda: True, cursor=lambda: (1750, 950))
        self.assertIsNone(w.poll(), "panel must stay open while hovered")
        self.assertEqual(calls, [], "must not hide or re-show")

    def test_cursor_left_icon_and_panel_hides(self):
        w, state, calls = self._watcher(
            visible=lambda: True, cursor=lambda: (100, 100))
        self.assertEqual(w.poll(), "hide")
        self.assertFalse(state["visible"])
        self.assertEqual(calls, ["hide"])

    def test_icon_unavailable_leaves_state_alone(self):
        w, state, calls = self._watcher(
            icon=lambda: None, visible=lambda: True,
            cursor=lambda: (100, 100))
        self.assertIsNone(w.poll(), "cannot judge without the icon rect")
        self.assertEqual(calls, [], "must not hide without the icon rect")

    def test_cursor_unavailable_noop(self):
        w, state, calls = self._watcher(cursor=lambda: None)
        self.assertIsNone(w.poll())
        self.assertEqual(calls, [])

    def test_hide_then_reshow_cycle(self):
        w, state, calls = self._watcher()
        w.poll()                                   # show
        w.poll()                                   # stay
        state["visible"] = True
        w2, state2, calls2 = self._watcher(
            visible=lambda: True, cursor=lambda: (50, 50))
        self.assertEqual(w2.poll(), "hide")        # moved away
        w3, state3, calls3 = self._watcher(cursor=lambda: (1816, 1056))
        self.assertEqual(w3.poll(), "show")        # hover again
        self.assertTrue(state3["visible"])


if __name__ == "__main__":
    unittest.main()
