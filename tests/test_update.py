"""Update from inside the launcher, and the bug report link: a local web server stands in for GitHub."""
import hashlib
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_update as update

NAME = "Chira_Launcher-9.1.0-x86_64.AppImage"


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class Update(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.web = Path(tempfile.mkdtemp(prefix="chira-web-"))
        handler = lambda *a, **k: Handler(*a, directory=str(cls.web), **k)       # noqa: E731
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="chira-app-"))
        self.app = self.folder / "Chira_Launcher-9.0.0-x86_64.AppImage"
        self.app.write_bytes(b"old program")

    def release(self, data=b"new program", digest=None, sums=True, tag="v9.1.0"):
        (self.web / NAME).write_bytes(data)
        (self.web / f"{NAME}.sha256").write_text(f"{digest or hashlib.sha256(data).hexdigest()}  {NAME}\n")
        assets = [{"name": NAME, "size": len(data), "browser_download_url": f"{self.base}/{NAME}"}]
        if sums:
            assets.append({"name": f"{NAME}.sha256", "browser_download_url": f"{self.base}/{NAME}.sha256"})
        (self.web / "latest.json").write_text(json.dumps(
            [{"tag_name": tag, "body": "What is new", "html_url": "https://example.invalid/r", "assets": assets}]))
        return update.releases(f"{self.base}/latest.json")[0]

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())

    def test_the_newest_release(self):
        found = self.release()
        self.assertEqual((found["version"], found["notes"], found["name"]), ("9.1.0", "What is new", NAME))

    def test_every_release_newest_first_without_drafts_or_previews(self):
        def one(tag, **more):
            return {"tag_name": tag, "body": f"notes of {tag}", "published_at": "2026-01-02T03:04:05Z",
                    "html_url": "https://example.invalid/r", "assets": [], **more}
        (self.web / "releases.json").write_text(json.dumps(
            [one("v0.2.0"), one("v0.10.0"), one("v0.11.0", prerelease=True), one("v0.12.0", draft=True),
             one("v0.9.0")]))
        found = update.releases(f"{self.base}/releases.json")
        self.assertEqual([r["version"] for r in found], ["0.10.0", "0.9.0", "0.2.0"])
        self.assertEqual((found[0]["notes"], found[0]["date"]), ("notes of v0.10.0", "2026-01-02"))

    def test_newer_compares_numbers_not_text(self):
        self.assertTrue(update.newer("0.10.0", "0.9.1"))
        self.assertTrue(update.newer("1.0", "0.9.9"))
        self.assertFalse(update.newer("0.2.1", "0.2.1"))
        self.assertFalse(update.newer("0.2", "0.2.1"))
        self.assertFalse(update.newer("nightly", "0.2.1"))

    def test_the_new_program_takes_the_old_ones_place_and_the_old_one_is_kept(self):
        update.install(self.release(), self.app)
        self.assertEqual(self.app.read_bytes(), b"new program")
        self.assertTrue(self.app.stat().st_mode & 0o100)
        self.assertEqual((self.folder / (self.app.name + ".old")).read_bytes(), b"old program")
        self.assertEqual(self.files(), [self.app.name, self.app.name + ".old"])

    def test_a_drive_without_hard_links(self):
        with mock.patch.object(update.os, "link", side_effect=OSError("not supported")):
            update.install(self.release(), self.app)
        self.assertEqual((self.folder / (self.app.name + ".old")).read_bytes(), b"old program")

    def test_a_damaged_download_changes_nothing(self):
        with self.assertRaises(RuntimeError):
            update.install(self.release(digest="0" * 64), self.app)
        self.assertEqual((self.app.read_bytes(), self.files()), (b"old program", [self.app.name]))

    def test_installing_the_same_release_twice_keeps_the_way_back(self):
        release = self.release()
        update.install(release, self.app)
        update.install(release, self.app)
        self.assertEqual((self.folder / (self.app.name + ".old")).read_bytes(), b"old program")

    def test_cancel_after_the_download_changes_nothing(self):
        answers = iter([False, False])                      # closed once the last bytes are in
        with self.assertRaises(RuntimeError):
            update.install(self.release(), self.app, cancelled=lambda: next(answers, True))
        self.assertEqual((self.app.read_bytes(), self.files()), (b"old program", [self.app.name]))

    def test_a_leftover_or_running_download_is_not_touched(self):
        other = self.folder / (self.app.name + ".part")
        other.write_bytes(b"another download")
        update.install(self.release(), self.app)
        self.assertEqual(other.read_bytes(), b"another download")

    def test_only_the_program_that_runs_can_be_replaced(self):
        env = {"APPIMAGE": str(self.app), "APPDIR": str(self.folder / "mount")}
        with mock.patch.dict(update.os.environ, env):
            self.assertIsNone(update.running_appimage())        # from source, inside another AppImage
            with mock.patch.object(update.sys, "frozen", True, create=True), \
                    mock.patch.object(update.sys, "executable", str(self.folder / "mount" / "usr" / "chira")):
                self.assertEqual(update.running_appimage(), self.app)
            with mock.patch.object(update.sys, "frozen", True, create=True):
                self.assertIsNone(update.running_appimage())

    def test_no_checksum_no_install(self):
        with self.assertRaises(RuntimeError):
            update.install(self.release(sums=False), self.app)
        self.assertEqual(self.app.read_bytes(), b"old program")

    def test_cancel_changes_nothing(self):
        with self.assertRaises(RuntimeError):
            update.install(self.release(), self.app, cancelled=lambda: True)
        self.assertEqual(self.files(), [self.app.name])


class UpdateWindow(unittest.TestCase):

    def window(self, found):
        from PySide6.QtWidgets import QApplication, QWidget
        QApplication.instance() or QApplication([])
        import chira_ui_update as ui
        with mock.patch.object(ui, "bridge"):                       # no request: the answer is handed in
            dialog = ui.UpdateDialog(None)
        dialog.checked(found)
        return dialog

    def release(self, version, notes):
        return {"version": version, "notes": notes, "date": "2026-01-02", "page": "https://example.invalid/r",
                "name": None, "url": None, "size": None, "sha256_url": None}

    def test_up_to_date_still_shows_what_each_version_brought(self):
        dialog = self.window([self.release(update.APP_VERSION, "Fixed the frobnicator"),
                              self.release("0.0.1", "First release")])
        self.assertIn("newest version", dialog.state.text())
        text = dialog.notes.toPlainText()
        self.assertIn(f"{update.APP_VERSION} — 2026-01-02 · installed", text)
        self.assertLess(text.index("Fixed the frobnicator"), text.index("First release"))
        self.assertTrue(dialog.go.isHidden())

    def test_a_newer_version_is_offered_above_the_notes(self):
        dialog = self.window([self.release("999.0.0", "Shiny"), self.release(update.APP_VERSION, "Old")])
        self.assertIn("999.0.0", dialog.state.text())
        self.assertIn("Shiny", dialog.notes.toPlainText())
        self.assertFalse(dialog.go.isHidden())

    def test_no_releases_or_no_network(self):
        for found in ([], OSError("offline")):
            self.assertIn("Could not check", self.window(found).state.text())


class BugReport(unittest.TestCase):

    def test_the_link_opens_a_new_issue_with_the_text(self):
        url = update.issue_url("What happened:\n\nit broke & stopped")
        parts = urlsplit(url)
        self.assertEqual((parts.netloc, parts.path), ("github.com", "/malnon-labs/chira-launcher/issues/new"))
        query = parse_qs(parts.query)
        self.assertEqual(query["body"], ["What happened:\n\nit broke & stopped"])
        self.assertEqual(query["labels"], ["bug"])

    def test_a_long_report_is_cut_to_what_a_link_can_hold(self):
        self.assertLess(len(update.issue_url("x" * 40000)), 8000)
        self.assertLess(len(update.issue_url("é" * 40000)), 8000)

    def test_the_user_name_is_not_in_shortened_or_drive_paths(self):
        with mock.patch.object(update.Path, "home", return_value=Path("/home/alice")):
            text = update.report_text("…/alice/Disk and /run/media/alice/Disk/x and Z:\\home\\alice\\g")
        self.assertNotIn("alice", text)

    def test_a_long_diagnosis_is_cut_before_the_user_reads_it(self):
        text = update.report_text("\n".join(f"error line {i} " + "x" * 60 for i in range(400)))
        self.assertNotIn("(cut", update.parse_body(update.issue_url(text))[-40:])
        self.assertEqual(text.count("```"), 2)
        self.assertIn("error line 0 ", text)
        self.assertIn("Copy report", text)

    def test_the_report_holds_the_setup_and_no_folders_of_the_user(self):
        text = update.report_text("Diagnosis: /home/someone/Games/Secret/Game.exe failed")
        for part in ("Chira", "Distribution:", "Desktop:", "Python", "Secret/Game.exe"):
            self.assertIn(part, text)
        self.assertNotIn("/home/someone", text)
        self.assertNotIn(str(HOME), update.report_text(f"prefix in {HOME}"))


if __name__ == "__main__":
    unittest.main()
