"""What a user sees: colours, sizes and main buttons (from a review of the windows themselves, 2026-12-30)."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from test_launcher_gui import HOME, PROFILES, app, close_leftover_windows, fresh, v2, write_profiles  # noqa: F401


class Looks(unittest.TestCase):
    def setUp(self):
        close_leftover_windows()
        write_profiles()
        self.w = fresh()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def theme(self, preset, **more):
        before = dict(self.w.theme_cfg)
        self.addCleanup(lambda: self.w.apply_theme(before))
        self.w.apply_theme({**before, **v2.theme.preset_theme(preset), "ui_style": "console", **more})

    def test_the_launch_card_has_the_themes_colour_at_once(self):
        for preset in ("cherry", "cream", "midnight"):
            self.w.close()                                  # it saves the profiles: before the theme is written there
            v2.theme.set_overrides({})                      # as at the start of the app: only the desktop's colours yet
            data = json.loads(PROFILES.read_text())
            data["ui"]["theme"] = {**v2.theme.preset_theme(preset), "ui_style": "console"}
            PROFILES.write_text(json.dumps(data))
            self.w = fresh()
            self.w.show()
            v2.QApplication.processEvents()
            back = v2.QApplication.palette().window().color().lightness()
            chip = self.w.hero_status.grab().toImage()       # as painted: its palette was right when this was not
            self.assertLess(abs(chip.pixelColor(chip.width() - 12, 5).lightness() - back), 60, preset)
            text = v2.QApplication.palette().text().color().name()
            for row in range(self.w.library_list.count()):
                item = self.w.library_list.item(row)
                if item.data(v2.Qt.UserRole) and os.path.isfile(item.data(v2.Qt.UserRole)):
                    self.assertEqual(item.foreground().color().name(), text, preset)
            c = v2.QApplication.palette().window().color()
            self.assertIn(f"rgba({c.red()},{c.green()},{c.blue()},", self.w.hero_card_frame.styleSheet(), preset)

    def test_the_panel_is_the_same_without_a_cover(self):
        self.theme("cherry", bg_enabled=False)
        self.assertTrue(self.w.bg_source.isNull())
        c = v2.QApplication.palette().window().color()
        self.assertRegex(self.w.styleSheet(), rf"mainTabs::pane {{ background: rgba\({c.red()},{c.green()},{c.blue()},")

    def test_the_window_follows_the_desktops_dark_switch(self):
        self.theme("system")
        self.w.show()
        app.processEvents()
        light, before = app.palette(), self.w.hero_status.styleSheet()
        self.addCleanup(app.setPalette, light)
        app.setPalette(v2.QPalette(v2.QColor("#2a2e32"), v2.QColor("#202326")))
        for _ in range(5):
            app.processEvents()
        c = app.palette().window().color()
        for sheet in (self.w.styleSheet(), self.w.hero_card_frame.styleSheet()):
            self.assertIn(f"rgba({c.red()},{c.green()},{c.blue()},", sheet)
        self.assertNotEqual(self.w.hero_status.styleSheet(), before)
        items = [self.w.library_list.item(i) for i in range(self.w.library_list.count())]
        rows = [i for i in items if i.data(v2.Qt.UserRole) and os.path.isfile(i.data(v2.Qt.UserRole))]
        self.assertTrue(rows)
        self.assertEqual({i.foreground().color().name() for i in rows}, {app.palette().text().color().name()})

    def test_accent_text_is_readable_in_every_theme(self):
        from chira_theme import THEME_PRESETS, contrast
        for style in ("console", "classic"):
            for preset in THEME_PRESETS:
                self.theme(preset["id"], ui_style=style)
                t, pal = v2.theme.tokens(), v2.QApplication.palette()
                for back in (t["surface_window"], t["surface_card"], pal.base().color().name()):
                    self.assertGreaterEqual(contrast(t["accent_label"], back), 4.5, (style, preset["id"], back))
                if preset["colors"]:
                    self.assertGreaterEqual(contrast(pal.link().color().name(), t["surface_window"]), 4.5, preset["id"])

    def test_status_dots_do_not_share_a_colour(self):
        from chira_ui_gamepage import STATUS_DOT
        from chira_ui_library import STATUS_COLOURS
        self.assertEqual(len(set(STATUS_DOT.values())), 4)
        self.assertNotIn(None, STATUS_DOT.values())                 # the accent may be the red of "Exe missing"
        self.assertEqual({k: STATUS_DOT[k] for k in STATUS_COLOURS}, STATUS_COLOURS)

    def test_the_tool_window_opens_tall_enough(self):
        d = v2.ToolDialog(self.w)
        d.show()
        v2.QApplication.processEvents()
        for row in (d.path, d.prefix_dir):
            if row.isVisible():
                for w in row.findChildren(v2.QPushButton) + [row.edit]:
                    self.assertGreaterEqual(w.height(), w.minimumSizeHint().height())
                    self.assertLessEqual(w.geometry().bottom(), row.height())
        d.close()
        d.deleteLater()

    def test_the_size_slider_stays_usable_in_a_small_window(self):
        self.w.show()
        self.w.tabs.setCurrentWidget(self.w.library_page)
        self.w.resize(840, 560)
        v2.QApplication.processEvents()
        self.assertGreaterEqual(self.w.size_slider.width(), 80)
        self.assertLessEqual(self.w.width(), 860)

    def test_a_very_long_name_ends_in_dots_on_its_second_line(self):
        from chira_ui_gamepage import TitleLabel
        name = "The Extremely Long Voyage of Captain Barnaby Whistlethorpe and the Seventeen Clocks"
        t = TitleLabel()
        t.setStyleSheet("QLabel { font-size: 20pt; font-weight: 700; }")
        t.setText(name)
        t.resize(420, 90)
        t.show()
        v2.QApplication.processEvents()
        self.assertEqual(t.shown().count("\n"), 1)
        self.assertTrue(t.shown().endswith("…"))
        self.assertEqual((t.text(), t.toolTip()), (name, name))
        t.resize(4000, 90)
        v2.QApplication.processEvents()
        self.assertEqual((t.shown(), t.toolTip()), (name, ""))
        t.resize(420, 90)
        t.setText("x" * 120)                                 # nowhere to break it
        self.assertTrue(t.shown().endswith("…"))
        t.setText("<img src='/x.png'> " + name)
        self.assertNotIn("<img", t.toolTip())
        t.deleteLater()

    def test_every_dialog_shows_what_to_press(self):
        entry = {"path": str(HOME / "Games" / "x" / "a.exe"), "name": "Lantern Harbor"}
        with mock.patch.object(v2.covers, "candidates", lambda *a, **k: iter(())):
            made = [v2.CoverPicker(self.w, entry), v2.TagDialog(self.w, [entry], []), v2.FoldersDialog(self.w)]
            for d in made:
                main = [b for b in d.findChildren(v2.QPushButton) if b.property("role") == "primary"]
                self.assertEqual(len(main), 1, type(d).__name__)
                d.close()
                d.deleteLater()

    def test_an_empty_library_offers_add_folder_as_the_main_button(self):
        w = self.w
        w.library.games.clear()
        w.game = None
        w.update_hero()
        self.assertEqual(w.launch_button.text(), "Add folder…")
        self.assertFalse(w.diag_button.isEnabled())
        with mock.patch.object(w, "add_folder") as add, mock.patch.object(w, "launch_game") as launch:
            w.launch_button.click()
        self.assertEqual((add.call_count, launch.call_count), (1, 0))
        w.library.games["/g/a.exe"] = {"path": "/g/a.exe", "name": "A", "added": 1}
        w.game = Path("/g/a.exe")
        w.update_hero()
        self.assertEqual(w.launch_button.text(), "Launch")
        self.assertTrue(w.diag_button.isEnabled())

    def test_setup_says_whether_ai_will_be_on(self):
        with mock.patch.object(v2.ocsetup, "find", lambda: None):
            d = v2.SetupWizard(self.w, {})
        self.assertTrue(d.no_ai.isChecked())
        self.assertFalse(d.values()["ai"])
        d.use_opencode.click()
        self.assertTrue(d.ai.isChecked() and d.values()["ai"])
        d.no_ai.click()
        self.assertFalse(d.values()["ai"])
        d.deleteLater()


if __name__ == "__main__":
    unittest.main()
