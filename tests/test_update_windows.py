"""The "Check for updates" and "Report a bug" windows (GitHub and the browser are faked)."""
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from _env import HOME, linux_only
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_ui_update as ui  # noqa: E402

RELEASE = {"version": "99.0", "notes": "New things", "page": "https://example.invalid/r",
           "date": "2026-01-02", "name": "C.AppImage", "url": "u", "size": 1, "sha256_url": "s"}


class Now:
    """The worker thread and the hop back to the window, at once."""
    def run(self, work, done):
        try:
            done(work())
        except Exception as error:
            done(error)

    def post(self, call):
        call()


class Windows(unittest.TestCase):

    def setUp(self):
        for target, name, value in ((ui, "bridge", lambda: Now()), (ui.update, "releases", lambda: [RELEASE])):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def window(self, appimage=None):
        patch = mock.patch.object(ui.update, "running_app", return_value=appimage)
        patch.start()
        self.addCleanup(patch.stop)
        dialog = ui.UpdateDialog(None)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_newest_already(self):
        with mock.patch.object(ui.update, "releases", lambda: [{**RELEASE, "version": "0.0.1"}]):
            dialog = self.window()
        self.assertIn("newest", dialog.state.text())
        self.assertTrue(dialog.go.isHidden())

    def test_no_network(self):
        def fail():
            raise OSError("offline")
        with mock.patch.object(ui.update, "releases", fail):
            dialog = self.window()
        self.assertIn("offline", dialog.state.text())

    def test_from_source_it_opens_the_release_page(self):
        dialog = self.window()
        self.assertIn("git pull", dialog.state.text())
        with mock.patch.object(ui, "open_private") as opened:
            dialog.go.click()
        opened.assert_called_once_with(RELEASE["page"])

    def test_a_release_still_being_uploaded_offers_its_page(self):
        with mock.patch.object(ui.update, "releases", lambda: [{**RELEASE, "url": None}]):
            dialog = self.window(Path("/x.AppImage"))
        self.assertEqual(dialog.go.text(), "Open release page")

    @unittest.skipUnless(ui.WINDOWS, "Windows only")
    def test_download_then_install(self):
        setup = HOME / "Chira-setup.exe"
        dialog = self.window(HOME / "chira.exe")
        with mock.patch.object(ui.update, "fetch_setup", return_value=setup) as fetch, \
                mock.patch.object(ui.update, "remember_new"):
            dialog.go.click()
        self.assertEqual(fetch.call_args[0][0], RELEASE)
        self.assertIsNone(dialog.restart_path)
        self.assertEqual(dialog.go.text(), "Install and restart")
        dialog.go.click()
        self.assertEqual(dialog.restart_path, setup)

    @linux_only
    def test_download_then_restart(self):
        appimage = HOME / "C.AppImage"
        dialog = self.window(appimage)
        self.assertIn("99.0", dialog.state.text())
        with mock.patch.object(ui.update, "install") as install:
            dialog.go.click()
        self.assertEqual(install.call_args[0][:2], (RELEASE, appimage))
        self.assertIsNone(dialog.restart_path)
        self.assertEqual(dialog.go.text(), "Restart now")
        dialog.go.click()
        self.assertEqual(dialog.restart_path, appimage)

    def test_a_failed_download_can_be_tried_again(self):
        dialog = self.window(Path("/x.AppImage"))
        with mock.patch.object(ui.update, "install", side_effect=RuntimeError("checksum mismatch")):
            dialog.go.click()
        self.assertIn("checksum mismatch", dialog.state.text())
        self.assertTrue(dialog.go.isEnabled())

    def test_text_too_long_for_a_link_goes_to_the_clipboard(self):
        dialog = ui.BugReportDialog(None)
        self.addCleanup(dialog.deleteLater)
        dialog.text.setPlainText("typed " * 3000)
        with mock.patch.object(ui, "open_path"):
            dialog.go.click()
        self.assertEqual(QApplication.clipboard().text(), "typed " * 3000)

    def test_the_bug_report_is_shown_and_opened_as_edited(self):
        dialog = ui.BugReportDialog(None, "Game: Alpha")
        self.addCleanup(dialog.deleteLater)
        self.assertIn("Game: Alpha", dialog.text.toPlainText())
        dialog.text.setPlainText("only this")
        with mock.patch.object(ui, "open_path") as opened:
            dialog.go.click()
        self.assertEqual(parse_qs(urlsplit(opened.call_args[0][0]).query)["body"], ["only this"])

    def anonymous(self, **send):
        for name, value in (("REPORT_URL", "https://reports.example.invalid"),):
            patch = mock.patch.object(ui.update, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(ui.update, "send_report", **send)
        sent = patch.start()
        self.addCleanup(patch.stop)
        dialog = ui.BugReportDialog(None)
        self.addCleanup(dialog.deleteLater)
        dialog.text.setPlainText("it broke")
        dialog.contact.setText("  someone on discord ")
        dialog.anonymous.click()
        return dialog, sent

    def test_no_anonymous_button_until_a_server_is_set(self):
        with mock.patch.object(ui.update, "REPORT_URL", ""):
            dialog = ui.BugReportDialog(None)
        self.addCleanup(dialog.deleteLater)
        self.assertIsNone(dialog.anonymous)

    def test_anonymous_send_sends_the_shown_text_once(self):
        dialog, sent = self.anonymous(return_value=None)
        sent.assert_called_once_with("it broke", "someone on discord")
        self.assertIn("sent", dialog.state.text().lower())
        self.assertFalse(dialog.anonymous.isEnabled())

    def test_a_failed_anonymous_send_keeps_the_text_and_can_be_retried(self):
        dialog, sent = self.anonymous(side_effect=OSError("offline"))
        self.assertIn("offline", dialog.state.text())
        self.assertEqual(dialog.text.toPlainText(), "it broke")
        self.assertTrue(dialog.anonymous.isEnabled())


if __name__ == "__main__":
    unittest.main()
