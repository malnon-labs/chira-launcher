import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

import _env
from _env import HOME  # noqa: F401  (sets HOME first)
import chira_saveinstall as si


class SaveInstall(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()          # GitHub's Windows gives a short RUNNER~1 path
        self.game = self.tmp / "game"
        (self.game / "www" / "save").mkdir(parents=True)
        self.exe = self.game / "Game.exe"
        self.exe.write_bytes(b"MZ")

    def make_zip(self, names, extra=None):
        z = self.tmp / "save.zip"
        with zipfile.ZipFile(z, "w") as f:
            for n in names:
                f.writestr(n, "data-" + n)
            for n, c in (extra or {}).items():
                f.writestr(n, c)
        return z

    def test_unpack_find_plan_install_and_undo(self):
        z = self.make_zip(["Save/file1.rpgsave", "Save/file2.rpgsave", "readme.txt"])
        out = si.unpack(z, self.tmp / "out")
        files = si.find_save_files(out)
        self.assertEqual([p.name for p, _ in files], ["file1.rpgsave", "file2.rpgsave"])
        target = si.suggest_target(files, self.exe)
        self.assertEqual(target, (self.game / "www" / "save").resolve())
        (target / "file1.rpgsave").write_text("old")
        items = si.plan(files, target)
        self.assertEqual([e for _, _, e in items], [True, False])
        backup = si.install(items, self.tmp / "backups", "Game")
        self.assertEqual((target / "file1.rpgsave").read_text(), "data-Save/file1.rpgsave")
        self.assertTrue((target / "file2.rpgsave").exists())
        self.assertEqual(si.undo(backup), 2)
        self.assertEqual((target / "file1.rpgsave").read_text(), "old")
        self.assertFalse((target / "file2.rpgsave").exists())

    def test_zip_slip_is_refused(self):
        z = self.make_zip(["ok.rpgsave"], {"../evil.rpgsave": "x"})
        with self.assertRaises(ValueError):
            si.unpack(z, self.tmp / "out")
        self.assertFalse((self.tmp / "evil.rpgsave").exists())

    def test_vx_ace_saves_go_next_to_the_game(self):
        z = self.make_zip(["Save01.rvdata2"])
        files = si.find_save_files(si.unpack(z, self.tmp / "o"))
        self.assertEqual(si.suggest_target(files, self.exe), self.game)

    def test_archive_links_prefer_same_site_and_browser_hosts_are_left(self):
        page = '<a href="https://mega.nz/file/x">m</a><a href="/files/save.zip">z</a>'
        self.assertEqual(si.archive_links(page, "https://site.example/post"),
                         ["https://site.example/files/save.zip"])
        with self.assertRaises(si.NeedsBrowser):
            si.download("https://mega.nz/file/x", self.tmp, fetch=lambda u: b"")
        with self.assertRaises(si.NeedsBrowser):
            si.download("https://site.example/post", self.tmp, fetch=lambda u: b'<a href="https://mega.nz/f.zip">m</a>')


class Backups(unittest.TestCase):

    def test_two_installs_in_one_second_keep_two_backups(self):
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        (tmp / "new.sav").write_text("new")
        (tmp / "game.sav").write_text("first")
        with mock.patch.object(si.time, "strftime", lambda fmt: "20990101-000000"):
            first = si.install([(tmp / "new.sav", tmp / "game.sav", True)], tmp / "backups")
            second = si.install([(tmp / "new.sav", tmp / "game.sav", True)], tmp / "backups")
        self.assertNotEqual(first, second)
        si.undo(second)
        si.undo(first)
        self.assertEqual((tmp / "game.sav").read_text(), "first")


class NothingIsLostSilently(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "new.sav").write_text("new")
        (self.tmp / "game.sav").write_text("old")
        self.items = [(self.tmp / "new.sav", self.tmp / "game.sav", True)]

    def test_no_game_file_changes_before_the_way_back_is_written(self):
        from unittest import mock

        def full(*a, **k):
            raise OSError("No space left on device")
        with mock.patch.object(Path, "write_text", full), self.assertRaises(OSError):
            si.install(self.items, self.tmp / "backups")
        self.assertEqual((self.tmp / "game.sav").read_text(), "old")

    def test_an_undo_that_fails_says_so_and_can_be_retried(self):
        from unittest import mock
        backup = si.install(self.items, self.tmp / "backups")

        def refused(*a, **k):
            raise PermissionError("refused")
        with mock.patch.object(si.shutil, "copy2", refused), self.assertRaises(OSError):
            si.undo(backup)
        self.assertEqual(si.undo(backup), 1)
        self.assertEqual((self.tmp / "game.sav").read_text(), "old")

    def test_undo_keeps_progress_made_after_the_install(self):
        created = self.tmp / "slot2.sav"
        backup = si.install(self.items + [(self.tmp / "new.sav", created, False)], self.tmp / "backups")
        (self.tmp / "game.sav").write_text("played on")            # the game saved since
        created.write_text("played on too")
        si.undo(backup)
        self.assertEqual((self.tmp / "game.sav").read_text(), "old")
        self.assertFalse(created.exists())
        kept = sorted(p.read_text() for p in (backup / "before-undo").iterdir())
        self.assertEqual(kept, ["played on", "played on too"])

    def test_undo_of_untouched_files_keeps_no_extra_copies(self):
        backup = si.install(self.items, self.tmp / "backups")
        si.undo(backup)
        self.assertFalse((backup / "before-undo").exists())

    def test_a_broken_manifest_is_a_value_error(self):
        backup = si.install(self.items, self.tmp / "backups")
        (backup / "manifest.json").write_text('{"created": 5}')
        with self.assertRaises(ValueError):
            si.undo(backup)

    def test_a_failed_copy_that_cannot_be_put_back_is_not_called_unchanged(self):
        from unittest import mock
        real = shutil.copy2
        calls = []

        def breaks(src, dest):
            calls.append(dest)
            if len(calls) == 2:                        # the install copy: half a file, then the drive goes
                Path(dest).write_text("half")
            if len(calls) >= 2:
                raise OSError("drive gone")
            return real(src, dest)
        with mock.patch.object(si.shutil, "copy2", breaks), self.assertRaises(si.NotRestored) as raised:
            si.install(self.items, self.tmp / "backups")
        self.assertIn("backups", str(raised.exception))
        self.assertTrue((raised.exception.backup / "manifest.json").is_file())

    def test_a_failed_copy_that_is_put_back(self):
        from unittest import mock
        real = shutil.copy2

        def breaks(src, dest):
            if Path(src).name == "new.sav":
                Path(dest).write_text("half")
                raise OSError("read error")
            return real(src, dest)
        with mock.patch.object(si.shutil, "copy2", breaks), self.assertRaises(OSError) as raised:
            si.install(self.items, self.tmp / "backups")
        self.assertNotIsInstance(raised.exception, si.NotRestored)
        self.assertEqual((self.tmp / "game.sav").read_text(), "old")

    def test_a_save_that_differs_only_in_letter_case_is_replaced(self):
        (self.tmp / "Save01.rvdata2").write_text("old")
        source = self.tmp / "in" / "save01.rvdata2"
        source.parent.mkdir()
        source.write_text("new")
        self.assertEqual(si.plan([(source, "RPG Maker VX Ace")], self.tmp),
                         [(source, self.tmp / "Save01.rvdata2", True)])

    def test_folders_that_differ_only_in_letter_case_are_the_same_folder(self):
        (self.tmp / "target" / "Slot1").mkdir(parents=True)
        (self.tmp / "target" / "Slot1" / "Data.bin").write_text("old")
        source = self.tmp / "in" / "slot1" / "data.bin"
        source.parent.mkdir(parents=True)
        source.write_text("new")
        self.assertEqual(si.plan([(source, si.ANY)], self.tmp / "target", self.tmp / "in"),
                         [(source, self.tmp / "target" / "Slot1" / "Data.bin", True)])

    def test_a_password_protected_zip_says_so(self):
        from unittest import mock
        with zipfile.ZipFile(self.tmp / "locked.zip", "w") as z:
            z.writestr("a.sav", "x")
        for error in (RuntimeError("File 'a.sav' is encrypted, password required for extraction"),
                      NotImplementedError("That compression method is not supported")):
            with self.subTest(error), mock.patch.object(si.zipfile.ZipFile, "extractall", side_effect=error), \
                    mock.patch.object(si, "_encrypted", return_value=True), \
                    self.assertRaisesRegex(ValueError, "password"):
                si.unpack(self.tmp / "locked.zip", self.tmp / "o")

    def test_a_unity_easy_save_has_a_suggested_folder(self):
        (self.tmp / "SaveFile.es3").write_text("x")
        (self.tmp / "Game.exe").write_bytes(b"MZ")
        files = [(self.tmp / "SaveFile.es3", "Unity (Easy Save)")]
        self.assertEqual(si.suggest_target(files, self.tmp / "Game.exe"), self.tmp)

    def test_one_broken_link_does_not_hide_the_good_one(self):
        page = '<a href="http://[bad">b</a><a href="/a.zip">z</a>'
        self.assertEqual(si.archive_links(page, "https://site.example/p"), ["https://site.example/a.zip"])
        with self.assertRaises(si.NeedsBrowser):
            si.download("https://site.example/p", self.tmp, fetch=lambda u: b'<a href="http://[bad">b</a>')

    def test_a_download_cut_off_partway_is_not_a_save(self):
        import io

        class Response(io.BytesIO):
            headers = {"Content-Length": "100000"}
        with self.assertRaisesRegex(ValueError, "cut off"):
            si.download("https://site.example/save.zip", self.tmp / "dl",
                        opener=lambda request, timeout: Response(b"PK" + b"0" * 7))
        self.assertEqual(list((self.tmp / "dl").iterdir()), [])


class Unpack(unittest.TestCase):

    @unittest.skipUnless(shutil.which("7z"), "needs 7-Zip")
    def test_a_password_protected_7z_says_so_instead_of_waiting(self):
        import subprocess
        tmp = Path(tempfile.mkdtemp())
        (tmp / "a.sav").write_bytes(b"0" * 100)
        subprocess.run(["7z", "a", "-psecret", str(tmp / "locked.7z"), str(tmp / "a.sav")], check=True,
                       capture_output=True)
        with self.assertRaisesRegex(ValueError, "password"):
            si.unpack(tmp / "locked.7z", tmp / "o")

    def test_rar_falls_back_to_unrar_when_7z_cannot_open_it(self):
        import subprocess
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        rar = tmp / "x.rar"
        rar.write_bytes(b"Rar!\x1a\x07\x00junk")
        calls = []

        def fake_run(command, **kw):
            calls.append((command[0], command[1]))
            code = 2 if command[0].startswith("7z") else 0
            return subprocess.CompletedProcess(command, code, "", "Cannot open the file as archive")
        with mock.patch.object(si.subprocess, "run", fake_run), \
                mock.patch.object(si.shutil, "which", lambda t: "/usr/bin/" + t if t in ("7z", "unrar") else None):
            si.unpack(rar, tmp / "o")
        # 7-Zip can't read it, so unrar lists it and then unpacks it
        self.assertEqual(calls, [("7z", "l"), ("unrar", "lt"), ("unrar", "x")])

    def test_a_zip_that_unpacks_to_too_much_is_refused(self):
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(tmp / "big.zip", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("a.sav", b"0" * 600)
            z.writestr("b.sav", b"0" * 600)
        with mock.patch.object(si, "MAX_UNPACKED", 1000), self.assertRaises(ValueError):
            si.unpack(tmp / "big.zip", tmp / "o")
        self.assertEqual(list((tmp / "o").iterdir()), [])

    @unittest.skipUnless(shutil.which("7z"), "needs 7-Zip")
    def test_a_7z_that_unpacks_to_too_much_is_refused(self):
        import subprocess
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        (tmp / "a.sav").write_bytes(b"0" * 5000)
        subprocess.run(["7z", "a", str(tmp / "big.7z"), str(tmp / "a.sav")], check=True, capture_output=True)
        with mock.patch.object(si, "MAX_UNPACKED", 1000), self.assertRaises(ValueError):
            si.unpack(tmp / "big.7z", tmp / "o")
        self.assertEqual(list((tmp / "o").iterdir()), [])
        si.unpack(tmp / "big.7z", tmp / "ok")                       # within the limit it still unpacks
        self.assertEqual((tmp / "ok" / "a.sav").stat().st_size, 5000)

    def test_a_7z_with_a_name_that_climbs_out_is_not_unpacked(self):
        import subprocess
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        archive = tmp / "x.7z"
        archive.write_bytes(b"7z\xbc\xaf'\x1cjunk")
        for name in ("../../evil", "/etc/evil", "a\\..\\..\\evil"):
            calls = []

            def fake_run(command, **kw):
                calls.append(command[1])
                return subprocess.CompletedProcess(command, 0, f"Path = x.7z\n----------\nPath = {name}\nSize = 1\n", "")
            with self.subTest(name), mock.patch.object(si.subprocess, "run", fake_run), \
                    mock.patch.object(si.shutil, "which", lambda t: "/usr/bin/7z" if t == "7z" else None):
                with self.assertRaises(ValueError):
                    si.unpack(archive, tmp / "o")
                self.assertNotIn("x", calls)

    @unittest.skipUnless(shutil.which("7z"), "needs 7-Zip")
    def test_another_format_named_7z_is_not_unpacked(self):
        """7-Zip opens whatever it finds inside, and for bzip2 and others lists no size: the limit was skipped."""
        import bz2
        tmp = Path(tempfile.mkdtemp())
        (tmp / "x.7z").write_bytes(bz2.compress(b"0" * 5_000_000))
        with self.assertRaises(ValueError):
            si.unpack(tmp / "x.7z", tmp / "o")
        self.assertEqual(list((tmp / "o").iterdir()), [])

    def test_terraria_player_and_world_files_count_as_saves(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "sunbeam.plr").write_bytes(b"x")
        (tmp / "readme.txt").write_text("hi")
        self.assertEqual([p.name for p, label in si.find_save_files(tmp)], ["sunbeam.plr"])


class Download(unittest.TestCase):
    """The real urllib path against a local web server: a post page that links to a zip, the zip itself,
    a page with only a file-host link, and a host that answers with HTML instead of the file."""

    @classmethod
    def setUpClass(cls):
        import http.server
        import io
        import threading
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Save/file1.rpgsave", "data")
        cls.zip_bytes = buf.getvalue()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                routes = {
                    "/post": ("text/html", b'<a href="https://mega.nz/f">mega</a><a href="/files/save.zip">zip</a>'),
                    "/files/save.zip": ("application/zip", cls.zip_bytes),
                    "/megaonly": ("text/html", b'<a href="https://mega.nz/f">mega</a>'),
                    "/files/fake.zip": ("text/html", b"<!doctype html><html>captcha</html>"),
                }
                kind, body = routes.get(self.path, ("text/plain", b""))
                code = 403 if self.path == "/files/blocked.zip" else 200 if self.path in routes else 404
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    def test_site_that_refuses_scripts_means_open_in_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(si.NeedsBrowser):
                si.download(self.base + "/files/blocked.zip", tmp)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_post_page_to_unpacked_save_files(self):
        out = Path(tempfile.mkdtemp())
        progress = []
        archive = si.download(self.base + "/post", out, progress.append)
        self.assertEqual(archive.name, "save.zip")
        self.assertEqual(archive.read_bytes(), self.zip_bytes)
        self.assertTrue(any("Downloading" in t for t in progress))
        files = si.find_save_files(si.unpack(archive, out / "u"))
        self.assertEqual([p.name for p, _ in files], ["file1.rpgsave"])

    def test_direct_archive_link(self):
        archive = si.download(self.base + "/files/save.zip", tempfile.mkdtemp())
        self.assertEqual(archive.read_bytes(), self.zip_bytes)

    def test_file_host_only_page_needs_the_browser(self):
        with self.assertRaises(si.NeedsBrowser) as caught:
            si.download(self.base + "/megaonly", tempfile.mkdtemp())
        self.assertIn("mega.nz", str(caught.exception))

    def test_html_instead_of_a_file_needs_the_browser_and_leaves_nothing(self):
        out = Path(tempfile.mkdtemp())
        with self.assertRaises(si.NeedsBrowser):
            si.download(self.base + "/files/fake.zip", out)
        self.assertEqual(list(out.iterdir()), [])


class BadDownloads(unittest.TestCase):

    class Response:
        def __init__(self, url, body=b"PK data " * 100):
            import io
            self.url, self.body, self.headers = url, io.BytesIO(body), {}

        def geturl(self):
            return self.url

        def read(self, size=-1):
            return self.body.read(size)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def get(self, final_url, expected):
        out = Path(tempfile.mkdtemp())
        with self.assertRaises(expected):
            si.download("https://site.example/save.zip", out, opener=lambda *a, **k: self.Response(final_url))
        self.assertEqual(list(out.iterdir()), [])                 # no half file stays behind

    def test_a_redirect_away_from_the_web_is_refused(self):
        self.get("ftp://site.example/save.zip", ValueError)

    def test_a_redirect_to_a_file_host_needs_the_browser(self):
        self.get("https://mega.nz/file/abc", si.NeedsBrowser)

    def test_a_file_over_the_limit_leaves_nothing(self):
        from unittest import mock
        with mock.patch.object(si, "MAX_DOWNLOAD", 100):
            self.get("https://site.example/save.zip", ValueError)

    def test_a_download_that_takes_for_ever_is_stopped(self):
        from unittest import mock
        with mock.patch.object(si, "DOWNLOAD_DEADLINE", -1):
            self.get("https://site.example/save.zip", ValueError)

    def test_pages_and_covers_check_the_redirect_and_the_time_too(self):
        from unittest import mock
        import chira_covers as covers
        get = _env._real_get
        for url, patch in (("ftp://site.example/x", {}), ("https://site.example/x", {"DEADLINE": -1})):
            with self.subTest(url), mock.patch.multiple(covers, create=False, TIMEOUT=covers.TIMEOUT, **patch), \
                    mock.patch.object(covers.urllib.request, "urlopen", lambda *a, **k: self.Response(url)), \
                    self.assertRaises(ValueError):
                get("https://site.example/x")


class Urls(unittest.TestCase):

    def test_japanese_and_spaces_are_encoded_once(self):
        url = si.safe_url("https://example.com/savedata/ひだまり 農園 save.zip")
        self.assertEqual(url, "https://example.com/savedata/%E3%81%B2%E3%81%A0%E3%81%BE%E3%82%8A%20%E8%BE%B2"
                              "%E5%9C%92%20save.zip")
        self.assertEqual(si.safe_url(url), url)
        self.assertEqual(si.safe_url("https://a.b/x.zip?k=v&n=1"), "https://a.b/x.zip?k=v&n=1")

    def test_page_links_come_out_encoded(self):
        page = '<a href="/savedata/ひだまり 農園 save.zip">dl</a>'
        self.assertEqual(si.archive_links(page, "https://example.com/post/1"),
                         [si.safe_url("https://example.com/savedata/ひだまり 農園 save.zip")])


class DownloadsWatch(unittest.TestCase):
    """The save downloaded in the browser is found by being new in Downloads, whatever its name."""

    def test_only_new_finished_archives_count(self):
        dl = Path(tempfile.mkdtemp())
        (dl / "old.zip").write_bytes(b"PK")
        before = si.snapshot(dl)
        self.assertEqual(si.new_archives(dl, before), [])
        (dl / "notes.txt").write_text("x")                     # not an archive
        (dl / "save1.zip").write_bytes(b"")                     # Firefox's empty placeholder...
        (dl / "save1.zip.part").write_bytes(b"PK")              # ...while the download runs
        self.assertEqual(si.new_archives(dl, before), [])
        (dl / "save1.zip.part").unlink()
        (dl / "save1.zip").write_bytes(b"PK\x03\x04data")
        self.assertEqual([p.name for p in si.new_archives(dl, before)], ["save1.zip"])

    def test_a_replaced_file_of_the_same_name_counts(self):
        dl = Path(tempfile.mkdtemp())
        (dl / "save.rar").write_bytes(b"Rar!")
        before = si.snapshot(dl)
        (dl / "save.rar").write_bytes(b"Rar!longer")
        self.assertEqual([p.name for p in si.new_archives(dl, before)], ["save.rar"])

    def test_engine_mismatch(self):
        rpg = [(Path("file1.rpgsave"), "RPG Maker MV/MZ")]
        self.assertIsNone(si.engine_mismatch(rpg, "RPG Maker MZ · x64 · MTool files"))
        self.assertIn("Unity", si.engine_mismatch(rpg, "Unity Mono · x64"))
        self.assertIsNone(si.engine_mismatch(rpg, None))
        self.assertIsNone(si.engine_mismatch([(Path("a.sav"), "other")], "Unity IL2CPP · x64"))
        self.assertIsNone(si.engine_mismatch([(Path("a"), si.ANY)], "Wolf RPG Editor · x86"))


if __name__ == "__main__":
    unittest.main()
