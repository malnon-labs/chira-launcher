"""Every icon name the code asks for has its SVG in icons/, and a missing one degrades to text, not a crash."""
import re
import unittest

from _env import ROOT

from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

import chira_icons  # noqa: E402

app = QApplication.instance() or QApplication([])
# menu_icon("x") / tab_icon("x") / icon("x"), and set_icon(<widget>, "x"[, size]) as the call's last argument
CALL = re.compile(r'\b(?:menu_icon|tab_icon|icon)\("([a-z0-9-]+)"|, "([a-z0-9-]+)"(?:, \d+)?\)')
SET_ICON_LINE = re.compile(r"set_icon\(")
ROLES = {"primary", "secondary", "download", "danger", "launch"}   # set_role(..., "x") on the same line


class Icons(unittest.TestCase):

    def test_every_used_icon_is_bundled(self):
        names = set()
        for path in ROOT.glob("*.py"):
            for line in path.read_text(encoding="utf-8").splitlines():
                for a, b in CALL.findall(line):
                    if a or (SET_ICON_LINE.search(line) and b not in ROLES):
                        names.add(a or b)
        # the two loops that hand names to set_icon (view buttons, tool buttons)
        names |= {"list", "layout-grid", "plus", "pencil", "trash", "chevron-up", "chevron-down"}
        missing = sorted(n for n in names if not (ROOT / "icons" / f"{n}.svg").exists())
        self.assertEqual(missing, [])
        self.assertGreater(len(names), 40)
        self.assertTrue((ROOT / "icons" / "LICENSE").is_file())

    def test_fallback_symbols_point_at_real_icons(self):
        for name in chira_icons.FALLBACK:
            self.assertTrue(chira_icons.available(name), name)

    def test_missing_icon_falls_back_to_text(self):
        b = QToolButton()
        chira_icons.set_icon(b, "chevron-left")
        self.assertFalse(b.icon().isNull())
        saved = chira_icons.QSvgRenderer
        chira_icons.QSvgRenderer = None                  # as if PySide6 had no QtSvg
        try:
            b = QToolButton()
            chira_icons.set_icon(b, "chevron-left")
            self.assertEqual(b.text(), "‹")
            self.assertTrue(b.icon().isNull())
            b = QToolButton()
            b.setText("Filter")
            chira_icons.set_icon(b, "funnel")
            self.assertEqual(b.text(), "Filter")             # a labelled button just keeps its label
        finally:
            chira_icons.QSvgRenderer = saved


if __name__ == "__main__":
    unittest.main()
