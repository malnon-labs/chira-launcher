"""The private-window setting: the switch must suit the program that is actually started."""
import subprocess
import unittest
from unittest import mock

from _env import HOME, linux_only  # noqa: F401  (throwaway HOME first)
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_common as common  # noqa: E402


class PrivateWindow(unittest.TestCase):

    def started(self, default, installed, flatpaks=()):
        answer = subprocess.CompletedProcess([], 0, default + "\n", "")
        def run(command, **kw):
            if command[0] == "flatpak":
                return subprocess.CompletedProcess(command, 0 if command[2] in flatpaks else 1)
            return answer
        with mock.patch.object(common.subprocess, "run", run), \
                mock.patch.object(common.shutil, "which", lambda n: f"/usr/bin/{n}" if n in installed else None), \
                mock.patch.object(common.subprocess, "Popen") as popen, mock.patch.object(common, "track"), \
                mock.patch.object(common, "open_path") as plain, mock.patch.object(common, "PRIVATE_BROWSER", [True]):
            common.open_private("https://example.invalid/")
        return popen.call_args[0][0][:2] if popen.called else "normal" if plain.called else None

    @linux_only
    def test_each_browser_gets_its_own_switch(self):
        self.assertEqual(self.started("firefox.desktop", {"firefox"}), ["/usr/bin/firefox", "--private-window"])
        self.assertEqual(self.started("chromium_chromium.desktop", {"chromium", "firefox"}),
                         ["/usr/bin/chromium", "--incognito"])
        self.assertEqual(self.started("google-chrome.desktop", {"firefox"}), ["/usr/bin/firefox", "--private-window"])
        self.assertEqual(self.started("zen.desktop", {"zen"}), ["/usr/bin/zen", "--private-window"])
        self.assertEqual(self.started("unknown.desktop", {"firefox"}), ["/usr/bin/firefox", "--private-window"])
        self.assertEqual(self.started("unknown.desktop", set()), "normal")


    @linux_only
    def test_a_program_with_no_known_switch_is_not_started(self):
        self.assertEqual(self.started("com.brave.browser.desktop", {"browser", "firefox"}),
                         ["/usr/bin/firefox", "--private-window"])

    @linux_only
    def test_flatpak_ids_keep_their_letter_case(self):
        self.assertEqual(self.started("com.google.Chrome.desktop", {"flatpak", "firefox"}, {"com.google.Chrome"}),
                         ["/usr/bin/flatpak", "run"])
        self.assertEqual(self.started("app.zen_browser.zen.desktop", {"flatpak"}, {"app.zen_browser.zen"}),
                         ["/usr/bin/flatpak", "run"])


if __name__ == "__main__":
    unittest.main()
