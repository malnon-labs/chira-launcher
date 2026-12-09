import tempfile
import unittest
import zipfile
from pathlib import Path

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_saveinstall as si


class SaveInstall(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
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


class Unpack(unittest.TestCase):

    def test_rar_falls_back_to_unrar_when_7z_cannot_open_it(self):
        import subprocess
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        rar = tmp / "x.rar"
        rar.write_bytes(b"Rar!\x1a\x07\x00junk")
        calls = []

        def fake_run(command, **kw):
            calls.append(command[0])
            code = 2 if command[0].startswith("7z") else 0
            return subprocess.CompletedProcess(command, code, "", "Cannot open the file as archive")
        with mock.patch.object(si.subprocess, "run", fake_run), \
                mock.patch.object(si.shutil, "which", lambda t: "/usr/bin/" + t if t in ("7z", "unrar") else None):
            si.unpack(rar, tmp / "o")
        self.assertEqual(calls, ["7z", "unrar"])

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
