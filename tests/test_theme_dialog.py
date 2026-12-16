"""The Theme window: everything fits a laptop screen without scrolling, and the background preview."""
import unittest
from unittest import mock

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from test_launcher_gui import app, fresh, v2
import chira_styles
from chira_dialogs import SettingRow
from chira_ui_history import HistoryModel
from chira_ui_theme import ColorButton, ThemeDialog


class ThemeWindow(unittest.TestCase):
    def setUp(self):
        v2.theme.install(app)
        self.w = fresh()
        self.d = ThemeDialog(self.w)

    def tearDown(self):
        self.d.reject()
        self.w.close()

    def test_all_settings_fit_a_768_pixel_high_screen(self):
        content = self.d._scroll_area.widget().sizeHint()
        self.assertLessEqual(content.height(), 600)
        self.assertLessEqual(self.d.sizeHint().width(), 1000)

    def test_holding_preview_shows_only_the_background(self):
        button = self.d.preview_button
        button.pressed.emit()
        self.assertTrue(self.w.tabs.isHidden())
        self.assertTrue(self.w.status.isHidden())
        self.assertAlmostEqual(self.d.windowOpacity(), 0.0)
        button.released.emit()
        self.assertFalse(self.w.tabs.isHidden())
        self.assertFalse(self.w.status.isHidden())
        self.assertAlmostEqual(self.d.windowOpacity(), 1.0)


class ConsoleButtons(unittest.TestCase):
    def test_primary_and_download_buttons_keep_their_fill(self):
        # Console gives every button with a role the card colour; white-text roles need their own fill back,
        # or their label is invisible in a light theme.
        css = chira_styles.QSS["console"]
        for role, fill in (("primary", "$primary"), ("download", "$success")):
            rule = f'QPushButton[role="{role}"] {{ background: {fill}; color: $on_primary; }}'
            self.assertIn(rule, css)
            self.assertGreater(css.index(rule), css.index("QPushButton[role] {"))


class LongTranslations(unittest.TestCase):
    """Texts longer than the English ones must widen things, not be cut."""
    LONG = "A much longer text than the English one, as translations often are"

    def shown(self, widget):
        """The widget laid out in the app's style, with all the space it asks for."""
        v2.theme.install(app)
        widget.show()
        widget.layout().activate()      # no event loop: other tests leave timers behind
        return widget

    def test_colour_buttons_never_shrink_below_their_text(self):
        box = QWidget()
        row = QHBoxLayout(box)
        button = ColorButton(self.LONG)
        button.set_value("")
        row.addWidget(button)
        row.addWidget(QLabel("x"), 1)
        self.shown(box).resize(10, 40)                       # squeezed as far as the layout allows
        row.activate()
        self.assertGreaterEqual(button.width(), button.fontMetrics().horizontalAdvance(self.LONG))
        box.close()

    def test_a_settings_dropdown_grows_to_its_longest_choice(self):
        combo = QComboBox()
        combo.addItem(self.LONG)
        row = SettingRow("languages", "Title", "Description", combo, 200)
        self.shown(row).resize(1600, 80)                     # room to spare, whatever the screen allows
        row.layout().activate()
        self.assertGreaterEqual(combo.width(), combo.sizeHint().width())
        self.assertGreater(combo.sizeHint().width(), 200)
        row.close()

    def test_history_columns_are_as_wide_as_their_headers(self):
        v2.theme.install(app)
        longer = ("Game",) + tuple(f"{c} {self.LONG}" for c in HistoryModel.COLUMNS[1:])
        with mock.patch.object(HistoryModel, "COLUMNS", longer):
            w = fresh()
            header = w.history_page.table.horizontalHeader()
            for i in range(1, len(longer)):
                self.assertGreaterEqual(header.sectionSize(i), header.sectionSizeHint(i))
            w.close()


class RemovedColumn(unittest.TestCase):
    def test_in_library_column_holds_a_removal_date_on_one_line(self):
        v2.theme.install(app)
        w = fresh()
        table = w.history_page.table
        self.assertGreater(table.columnWidth(5), table.fontMetrics().horizontalAdvance("Removed 2026-12-13"))
        w.close()


if __name__ == "__main__":
    unittest.main()
