"""Locale Emulator: the download, and the places that offer it."""
import hashlib
import io
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from _env import HOME
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_dialogs as d  # noqa: E402
import chira_le as le  # noqa: E402

LIBRARY = b"MZ the library"


def release():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name in ("LEProc.exe", "LEUpdater.exe", "LocaleEmulator.dll", "Lang/ja.xml"):
            z.writestr(name, name)
        z.writestr("LEInstaller.exe", b"12345" + LIBRARY + b"rest")
    return data.getvalue()


class Now:
    def run(self, work, done):
        try:
            done(work())
        except Exception as error:
            done(error)


class Download(unittest.TestCase):
    def setUp(self):
        self.data = release()
        for name, value in (("folder", lambda: HOME / "le" / "locale-emulator"), ("_download", lambda: self.data),
                            ("SHA256", hashlib.sha256(self.data).hexdigest()), ("LIBRARY_AT", (5, len(LIBRARY))),
                            ("LIBRARY_SHA256", hashlib.sha256(LIBRARY).hexdigest())):
            patch = mock.patch.object(le, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_it_is_ready_to_use_without_its_installer(self):
        for _again in range(2):
            exe = le.install()
            self.assertTrue(exe.is_file())
            self.assertEqual((exe.parent / "LECommonLibrary.dll").read_bytes(), LIBRARY)
            self.assertEqual({p.name for p in exe.parent.iterdir()},
                             {"LEProc.exe", "LocaleEmulator.dll", "Lang", "LECommonLibrary.dll"})
        self.assertEqual([p.name for p in exe.parent.parent.iterdir()], ["locale-emulator"])

    def test_a_changed_download_is_refused(self):
        before = le.install().read_bytes()
        self.data += b"x"
        with self.assertRaises(RuntimeError):
            le.install()
        self.assertEqual((le.folder() / "LEProc.exe").read_bytes(), before)


class Setup(unittest.TestCase):
    def setUp(self):
        self.saved = dict(d.P.data)
        self.addCleanup(lambda: setattr(d.P, "data", self.saved))
        d.P.data["locale_emulator"] = ""
        self.exe = HOME / "LEProc.exe"
        self.exe.touch()

    def wizard(self, windows):
        with mock.patch.object(d, "WINDOWS", windows):
            w = d.SetupWizard(None, {})
        self.addCleanup(w.deleteLater)
        return w

    def test_the_windows_setup_offers_it(self):
        w = self.wizard(True)
        self.assertGreaterEqual(w.pages.indexOf(w.locale_emulator.parentWidget()), 0)
        with mock.patch.object(d, "bridge", lambda: Now()), mock.patch.object(d.P, "save"), \
                mock.patch.object(d.le, "install", return_value=self.exe):
            w.locale_emulator.button.click()
        self.assertEqual(d.P.locale_emulator, self.exe)
        self.assertFalse(w.locale_emulator.button.isVisibleTo(w.locale_emulator))
        self.assertIsNone(getattr(self.wizard(False), "locale_emulator", None))

    def test_a_failed_download_can_be_tried_again(self):
        w = self.wizard(True)
        with mock.patch.object(d, "bridge", lambda: Now()), \
                mock.patch.object(d.le, "install", side_effect=RuntimeError("no network")):
            w.locale_emulator.button.click()
        self.assertIn("no network", w.locale_emulator.state.text())
        self.assertTrue(w.locale_emulator.button.isEnabled())
        self.assertIsNone(d.P.locale_emulator)


if __name__ == "__main__":
    unittest.main()
