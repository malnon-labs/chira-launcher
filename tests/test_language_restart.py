"""Settings → Look → Language: a Restart now button appears when the choice needs a restart."""
import unittest
from unittest import mock

from _env import HOME  # noqa: F401
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import launcher  # noqa: E402


class Restart(unittest.TestCase):

    def setUp(self):
        for target, name in ((launcher.Launcher, "check_running"), (launcher, "write_json")):
            patch = mock.patch.object(target, name)
            patch.start()
            self.addCleanup(patch.stop)
        self.w = launcher.Launcher()
        self.addCleanup(self.w.deleteLater)
        self.w.profiles.setdefault("ui", {}).pop("language", None)
        for name, value in (("shown", "en"), ("available", lambda: ["en", "de"]), ("system_language", lambda: "en")):
            patch = mock.patch.object(launcher.i18n, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        combo = self.w.language_combo
        combo.blockSignals(True)
        combo.clear()
        for code in ("", "en", "de"):
            combo.addItem(code or "system", code)
        combo.blockSignals(False)

    def pick(self, code):
        self.w.language_combo.setCurrentIndex(self.w.language_combo.findData(code))

    def test_hidden_at_first(self):
        self.assertTrue(self.w.restart_row.isHidden())

    def test_shown_for_another_language_and_gone_when_put_back(self):
        self.pick("de")
        self.assertFalse(self.w.restart_row.isHidden())
        self.pick("en")
        self.assertTrue(self.w.restart_row.isHidden())

    def test_pressing_it_closes_and_asks_for_a_new_start(self):
        with mock.patch.object(self.w, "close") as close:
            self.w.restart_button.click()
        close.assert_called_once()
        self.assertTrue(self.w.restart_into)

    def test_not_while_a_game_is_running(self):
        self.w.play_now = {"/games/a.exe": 1}
        with mock.patch.object(self.w, "close") as close:
            self.w.restart_button.click()
        close.assert_not_called()
        self.assertFalse(self.w.restart_into)


if __name__ == "__main__":
    unittest.main()
