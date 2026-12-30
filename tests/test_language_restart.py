"""Settings → Look → Language: a Restart now button appears when the choice needs a restart."""
import unittest
from unittest import mock

from _env import HOME, linux_only  # noqa: F401
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import launcher  # noqa: E402


class Base(unittest.TestCase):

    def setUp(self):
        for target, name in ((launcher.Launcher, "check_running"), (launcher, "write_json")):
            patch = mock.patch.object(target, name)
            patch.start()
            self.addCleanup(patch.stop)
        launcher.Launcher.startup_tasks = lambda self: None          # its delayed first-start steps would run in the middle of a later test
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


class Restart(Base):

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


class RestartAfterUpdate(Base):
    """Check for updates → Restart now: the same rule as the language restart."""

    def updated(self):
        dialog = mock.Mock(restart_path="/apps/Chira.AppImage")
        dialog.exec.return_value = launcher.QDialog.Accepted
        with mock.patch.object(launcher, "UpdateDialog", return_value=dialog), \
                mock.patch.object(self.w, "close") as close:
            self.w.check_updates()
        return close

    @linux_only
    def test_restarts_into_the_new_version(self):
        self.updated().assert_called_once()
        self.assertEqual(self.w.restart_into, ["/apps/Chira.AppImage"])

    def test_update_restart_waits_for_a_running_game(self):
        self.w.play_now = {"/games/a.exe": 1}
        with mock.patch.object(launcher, "WINDOWS", False):
            self.updated().assert_not_called()
        self.assertFalse(self.w.restart_into)

    def test_on_windows_the_installer_waits_until_chira_is_closed(self):
        self.w.play_now = {"/games/a.exe": 1}
        with mock.patch.object(launcher, "WINDOWS", True):
            self.updated().assert_not_called()
        self.assertEqual(self.w.restart_into[0], "/apps/Chira.AppImage")
        self.assertNotIn("/RELAUNCH=1", self.w.restart_into)


if __name__ == "__main__":
    unittest.main()
