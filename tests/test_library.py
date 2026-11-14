import json
import os
import tempfile
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_library as lib
import chira_engines as engines


class Names(unittest.TestCase):

    def test_skip_exe_words(self):
        self.assertTrue(lib.skip_exe("Setup.exe"))
        self.assertTrue(lib.skip_exe("unins000.exe"))
        self.assertTrue(lib.skip_exe("UnityCrashHandler64.exe"))
        self.assertTrue(lib.skip_exe("python.exe"))
        self.assertTrue(lib.skip_exe("vc_redist.x64.exe"))
        self.assertTrue(lib.skip_exe("mtool_helper.exe"))
        self.assertFalse(lib.skip_exe("Setupper.exe"))
        self.assertFalse(lib.skip_exe("Pythonista.exe"))
        self.assertFalse(lib.skip_exe("ToolKing.exe"))

    def test_clean_name_keeps_real_words(self):
        self.assertEqual(lib.clean_name("Eng Kingdom"), "Eng Kingdom")
        self.assertEqual(lib.clean_name("Demo Disc"), "Demo Disc")
        self.assertEqual(lib.clean_name("NieR Replicant ver.1.22474487139"), "NieR Replicant")
        self.assertEqual(lib.clean_name("Some_Game-EN-Uncen"), "Some Game")
        self.assertEqual(lib.clean_name("[Ryuugames] Cool Game (EN) v1.0.3"), "Cool Game")
        self.assertEqual(lib.clean_name("Game Name Demo"), "Game Name")


    def test_generic_exe_named_after_its_folder(self):
        group = Path("/g/yumenikki")
        self.assertEqual(lib.display_name(group / "RPG_RT.exe", group), "yumenikki")      # exe in the top folder
        self.assertEqual(lib.display_name(Path("/g/spelunky_1_1/Spelunky.exe"), Path("/g/spelunky_1_1")),
                         "Spelunky")                                                    # a real name stays
        self.assertEqual(lib.display_name(Path("/g/Valheim/Valheim/valheim.exe"), Path("/g/Valheim")), "Valheim")

class Scan(unittest.TestCase):

    def test_symlinked_folders_and_loops(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            real = tmp / "real" / "GameA"
            real.mkdir(parents=True)
            (real / "GameA.exe").write_bytes(b"MZ" * 100)
            lib_dir = tmp / "lib"
            lib_dir.mkdir()
            (lib_dir / "GameA_link").symlink_to(real)
            (lib_dir / "loop").symlink_to(lib_dir)
            found = lib.scan_folder(lib_dir)
            self.assertEqual([d.name for d, _ in found], ["GameA_link"])


class Storage(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        lib.UNREADABLE.clear()
        lib.RECOVERED.clear()
        lib._backed_up.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_wrong_type_not_overwritten(self):
        f = self.dir / "library.json"
        f.write_text("[1, 2]")
        self.assertEqual(lib.load_json(f, {}, expect=dict), {})
        self.assertFalse(lib.save_json(f, {"games": {}}))
        self.assertEqual(f.read_text(), "[1, 2]")

    def test_bak_survives_a_wipe(self):
        f = self.dir / "library.json"
        big = {"games": {f"/g/{n}.exe": {"name": "x" * 50} for n in range(100)}}
        lib.save_json(f, big)            # run 1, first save: no old file
        lib._backed_up.clear()           # run 2
        lib.save_json(f, {"games": {}})  # an accidental wipe
        lib._backed_up.clear()           # run 3
        lib.save_json(f, {"games": {}})
        bak = json.loads((self.dir / "library.json.bak").read_text())
        self.assertEqual(len(bak["games"]), 100)
        self.assertTrue(list((self.dir / "backups").glob("library.*.json")))

    def test_no_temp_files_left(self):
        f = self.dir / "x.json"
        lib.atomic_write(f, "{}")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["x.json"])

    def test_save_error_reported(self):
        seen = []
        lib.ON_SAVE_ERROR = lambda p, e: seen.append(p)
        try:
            ro = self.dir / "ro"
            ro.mkdir()
            ro.chmod(0o500)
            if os.access(ro, os.W_OK):          # running as root: can't test
                self.skipTest("directory is writable anyway")
            self.assertFalse(lib.save_json(ro / "sub" / "a.json", {}))
            self.assertTrue(seen)
        finally:
            lib.ON_SAVE_ERROR = None
            (self.dir / "ro").chmod(0o700)


class LibraryClass(unittest.TestCase):

    def setUp(self):
        lib.UNREADABLE.clear()
        lib._backed_up.clear()
        lib.LIBRARY_FILE.unlink(missing_ok=True)

    def test_removed_persists_and_relink_moves_cover(self):
        L = lib.Library()
        L.add("/g/old/Game.exe", save=False)
        L.games["/g/old/Game.exe"].update(rating=5, notes="good")
        cover = lib.cover_path("/g/old/Game.exe")
        cover.parent.mkdir(parents=True, exist_ok=True)
        cover.write_bytes(b"img")
        L.relink("/g/old/Game.exe", "/g/new/Game.exe")
        self.assertEqual(L.games["/g/new/Game.exe"]["rating"], 5)
        self.assertTrue(lib.cover_path("/g/new/Game.exe").is_file())
        L.remove("/g/new/Game.exe")
        again = lib.Library()
        self.assertIn("/g/new/Game.exe", again.removed)
        self.assertNotIn("/g/new/Game.exe", again.games)

    def test_bad_entries_repaired(self):
        lib.LIBRARY_FILE.parent.mkdir(parents=True, exist_ok=True)
        lib.LIBRARY_FILE.write_text(json.dumps({"games": {"/g/A.exe": {"rating": 3}, "/g/B.exe": "junk"}}))
        L = lib.Library()
        self.assertEqual(L.games["/g/A.exe"]["name"], "A")
        self.assertEqual(L.games["/g/A.exe"]["path"], "/g/A.exe")
        self.assertNotIn("/g/B.exe", L.games)


class Engines(unittest.TestCase):

    def test_wwise_pck_is_not_godot(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            exe = tmp / "Thing.exe"
            exe.write_bytes(b"MZ" + b"\0" * 2000)
            (tmp / "sounds.pck").write_bytes(b"AKPK" + b"\0" * 100)
            self.assertNotEqual(engines.detect(exe)["engine"], "Godot")
            (tmp / "Thing.pck").write_bytes(b"GDPC" + b"\0" * 100)
            self.assertEqual(engines.detect(exe)["engine"], "Godot")


if __name__ == "__main__":
    unittest.main()
