"""Save folders: Ludusavi manifest lines, engine rules from the game's files, the crawl, and the install plan."""
import sys
import tempfile
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_savepaths as sp
import chira_saveinstall as sv
import chira_saves as saves

MANIFEST = '''---
"!Anyway!":
  cloud:
    steam: true
  files:
    "<winLocalAppData>/anyway":
      tags:
        - save
      when:
        - os: windows
  installDir:
    Anyway: {}
  steam:
    id: 866510
Stardew Valley:
  files:
    <winAppData>/StardewValley/Saves:
      tags:
        - save
    "<home>/.config/StardewValley/Saves":
      tags:
        - save
      when:
        - os: linux
    <winAppData>/StardewValley/startup_preferences:
      tags:
        - config
  installDir:
    Stardew Valley: {}
  steam:
    id: 413150
"Only Config":
  files:
    <base>/settings.ini:
      tags:
        - config
Generic One:
  files:
    <base>/save:
      tags:
        - save
  installDir:
    Game: {}
Steam Cloud Game:
  files:
    "<root>/userdata/<storeUserId>/1/remote/*.sav": {}
'''


def make_prefix(root):
    appdata = Path(root) / "pfx/drive_c/users/steamuser/AppData"
    for sub in ("Roaming", "Local", "LocalLow"):
        (appdata / sub).mkdir(parents=True)
    (appdata.parent / "Documents").mkdir()
    return appdata


class Manifest(unittest.TestCase):

    def test_parse_keeps_windows_save_paths(self):
        games = sp.parse_manifest(MANIFEST.splitlines())
        self.assertEqual(games["!Anyway!"], {"files": ["<winLocalAppData>/anyway"], "steam": 866510,
                                             "dirs": ["Anyway"]})
        self.assertEqual(games["Stardew Valley"]["files"], ["<winAppData>/StardewValley/Saves"])
        self.assertNotIn("Only Config", games)

    def test_index_lookup_by_name_steam_id_not_generic(self):
        index = sp.build_index(MANIFEST.splitlines())
        self.assertEqual(sp.manifest_entry(index, ["Stardew Valley"])[0], "Stardew Valley")
        self.assertEqual(sp.manifest_entry(index, ["something else"], ["866510"])[0], "!Anyway!")
        self.assertIsNone(sp.manifest_entry(index, ["Game"]))          # installDir "Game" says nothing

    def test_locate_uses_the_manifest_and_skips_steam_userdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            exe = Path(tmp) / "games/Stardew Valley/Stardew Valley.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            saved = sp.index_file, sp._INDEX.copy()
            sp.index_file = lambda: Path(tmp) / "index.json"
            sp._INDEX.clear()
            try:
                found = sp.locate({"path": str(exe), "name": "Stardew Valley"}, appdata,
                                  fetch=lambda url: MANIFEST.encode())
                self.assertEqual(found[0][0], appdata / "Roaming/StardewValley/Saves")
                self.assertIn("Ludusavi", found[0][1])
                self.assertTrue((Path(tmp) / "index.json").is_file())
                self.assertIsNone(sp.expand("<root>/userdata/<storeUserId>/1/remote/*.sav", exe, appdata, []))
            finally:
                sp.index_file = saved[0]
                sp._INDEX.clear()
                sp._INDEX.update(saved[1])

    def test_brackets_in_a_folder_name_are_not_a_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("[Circle] Celeste", "What* [v1]" if sys.platform != "win32" else "What [v1]"):
                game = Path(tmp) / "Games" / name
                game.mkdir(parents=True)
                exe = game / "Game.exe"
                for rule in ("<base>/Saves", "<base>/Saves/*.sav", "<base>/Saves/<storeUserId>/0.sav"):
                    self.assertEqual(sp.expand(rule, exe, None, []), (game / "Saves", False), rule)
                (game / "Saves").mkdir()
                (game / "Saves" / "0.sav").write_text("x")
                for rule in ("<base>/Saves", "<base>/Saves/*.sav"):
                    self.assertEqual(sp.expand(rule, exe, None, []), (game / "Saves", True), rule)

    def test_a_share_with_brackets_ends_the_climb(self):
        from pathlib import PureWindowsPath
        for text, want in ((r"\\nas\[Games]\Celeste\*\Saves", r"\\nas\[Games]\Celeste"), (r"\\?\C:\Games\*", r"\\?\C:\Games"),
                           (r"\\nas\[Games]\*", "\\\\nas\\[Games]\\")):
            self.assertEqual(sp.without_pattern(PureWindowsPath(text)), PureWindowsPath(want), text)

    def test_switched_off_manifest_is_not_fetched(self):
        saves.OFF.add(sp.MANIFEST_LABEL)
        saved = sp._INDEX.copy()
        sp._INDEX.clear()
        try:
            self.assertIsNone(sp.load_index(fetch=lambda url: self.fail("fetched")))
        finally:
            saves.OFF.discard(sp.MANIFEST_LABEL)
            sp._INDEX.update(saved)


class ManifestRetry(unittest.TestCase):

    def test_a_failed_download_is_not_tried_again_for_a_while(self):
        from unittest import mock
        tries = []

        def offline(url):
            tries.append(url)
            raise OSError("offline")
        with mock.patch.dict(sp._INDEX, clear=True), \
                mock.patch.object(sp, "index_file", lambda: Path(tempfile.mkdtemp()) / "none.json"):
            self.assertIsNone(sp.load_index(fetch=offline))
            self.assertIsNone(sp.load_index(fetch=offline))
            self.assertEqual(len(tries), 1)
            sp._INDEX["failed"] -= sp.RETRY_AFTER + 1          # a while later
            sp.load_index(fetch=offline)
            self.assertEqual(len(tries), 2)
            sp.load_index(fetch=offline, refresh=True)         # asked for: tried at once
            self.assertEqual(len(tries), 3)


class EngineRules(unittest.TestCase):

    def test_unity_app_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            exe = Path(tmp) / "g/Witch.exe"
            (exe.parent / "Witch_Data").mkdir(parents=True)
            (exe.parent / "Witch_Data/app.info").write_text("LovePotion\nWitch potion\n")
            places = sp.engine_places(exe, appdata)
            self.assertEqual(places[0][0], appdata / "LocalLow/LovePotion/Witch potion")

    def test_renpy_save_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            exe = Path(tmp) / "g/Bliss.exe"
            (exe.parent / "game").mkdir(parents=True)
            (exe.parent / "game/options.rpy").write_text('define config.save_directory = "bliss-123"\n')
            self.assertEqual(sp.engine_places(exe, appdata)[0][0], appdata / "Roaming/RenPy/bliss-123")

    def test_a_game_cannot_name_a_save_folder_outside_the_prefix(self):
        """app.info and config.save_directory come from the downloaded game."""
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            exe = Path(tmp) / "g/Witch.exe"
            (exe.parent / "Witch_Data").mkdir(parents=True)
            (exe.parent / "game").mkdir()
            for bad in ("/etc", "../../..", "a/../../..", "..\\..", "C:\\Windows"):
                (exe.parent / "Witch_Data/app.info").write_text(f"{bad}\nx\n")
                (exe.parent / "game/options.rpy").write_text(f'define config.save_directory = "{bad}"\n')
                with self.subTest(bad):
                    why = [w for _, w in sp.engine_places(exe, appdata)]
                    self.assertNotIn("Unity, from app.info", why)
                    self.assertNotIn("Ren'Py, from the game's options", why)

    def test_renpy_from_rpa_archive_before_the_first_run(self):
        """Most Ren'Py games ship options.rpy(c) inside game/archive.rpa: the save folder is known with no save yet."""
        import pickle
        import zlib
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            exe = Path(tmp) / "g/Bliss.exe"
            game = exe.parent / "game"
            game.mkdir(parents=True)
            body = b'define config.save_directory = "bliss-1755743025"\n'
            key = 0x42424242
            header_len = 34
            index = {"options.rpy": [(header_len ^ key, len(body) ^ key, b"")]}
            data = body
            blob = zlib.compress(pickle.dumps(index, protocol=2))
            head = b"RPA-3.0 %016x %08x\n" % (header_len + len(data), key)
            self.assertEqual(len(head), header_len)
            (game / "archive.rpa").write_bytes(head + data + blob)
            self.assertEqual(sp.renpy_save_directory(game), "bliss-1755743025")
            self.assertEqual(sp.engine_places(exe, appdata)[0][0], appdata / "Roaming/RenPy/bliss-1755743025")

    def test_renpy_compiled_options(self):
        import zlib
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "game"
            game.mkdir()
            # the shape of the pickled Define node: store.config, save_directory, then the quoted value
            script = b"\x8c\x0cstore.config\x94h!\x8c\x0esave_directory\x94h#h%)\x81\x94(K\x01h)(\x8c!\"wolf-1638310771\"\x94"
            packed = zlib.compress(script)
            rpyc = b"RENPY RPC2" + (1).to_bytes(4, "little") + (34).to_bytes(4, "little") \
                + len(packed).to_bytes(4, "little") + (0).to_bytes(12, "little") + packed
            (game / "options.rpyc").write_bytes(rpyc)
            self.assertEqual(sp.renpy_save_directory(game), "wolf-1638310771")

    def test_rpa_index_cannot_run_code(self):
        import pickle
        import zlib
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "game"
            game.mkdir()

            class Boom:
                def __reduce__(self):
                    return (print, ("pwned",))
            blob = zlib.compress(pickle.dumps({"options.rpy": Boom()}, protocol=2))
            head = b"RPA-3.0 %016x %08x\n" % (34, 0)
            (game / "archive.rpa").write_bytes(head + blob)
            self.assertIsNone(sp.renpy_save_directory(game))

    def test_rpa_entry_shorter_than_its_prefix_does_not_read_the_whole_file(self):
        """length - len(prefix) was negative, and read(-n) reads everything."""
        import pickle
        import zlib
        with tempfile.TemporaryDirectory() as tmp:
            key = 0x42424242
            index = {"options.rpy": [(34 ^ key, 1 ^ key, b"0123456789")]}
            head = b"RPA-3.0 %016x %08x\n" % (34, key)
            archive = Path(tmp) / "archive.rpa"
            archive.write_bytes(head + zlib.compress(pickle.dumps(index, protocol=2)))
            self.assertEqual(sp._rpa_files(archive, ("options.rpy",)), {})

    def test_compiled_script_that_unpacks_to_too_much_is_not_read(self):
        import zlib
        from unittest import mock
        script = b'save_directory "wolf-1"' + b"0" * 5000
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            (game / "options.rpyc").write_bytes(zlib.compress(script))
            self.assertEqual(sp.renpy_save_directory(game), "wolf-1")
            with mock.patch.object(sp, "MAX_SCRIPT", 1000):
                self.assertIsNone(sp.renpy_save_directory(game))

    def test_wolf_rpg(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Moonlit Shrine/Game.exe"
            exe.parent.mkdir()
            (exe.parent / "Data.wolf").touch()
            self.assertEqual(sp.engine_places(exe, None)[0][0], exe.parent / "Save")


class Crawl(unittest.TestCase):

    def test_prefix_folder_of_another_game_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = make_prefix(tmp)
            other = appdata / "LocalLow/KiteSoft/Garden Keeper/Saves"
            mine = appdata / "LocalLow/Studio/Moonlit Shrine/Saves"
            for d in (other, mine):
                d.mkdir(parents=True)
                (d / "slot1.sav").touch()
            exe = Path(tmp) / "games/Moonlit Shrine/Game.exe"
            exe.parent.mkdir(parents=True)
            found = [f for f, _ in sp.crawl(exe, appdata, ["Moonlit Shrine"])]
            self.assertIn(mine, found)
            self.assertNotIn(other, found)


class InstallPlan(unittest.TestCase):

    def test_unknown_files_keep_their_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "unpacked/Hollow Knight"
            (root / "sub").mkdir(parents=True)
            (root / "user1.bin").write_bytes(b"x")
            (root / "sub/meta.bin").write_bytes(b"x")
            (root / "readme.txt").write_text("hi")
            (root / "cover.png").write_bytes(b"x")
            files = sv.find_save_files(Path(tmp) / "unpacked")
            self.assertEqual(sorted(p.name for p, _ in files), ["meta.bin", "user1.bin"])
            target = Path(tmp) / "LocalLow/Team Cherry/Hollow Knight"
            plan = sv.plan(files, target, Path(tmp) / "unpacked")
            self.assertEqual(sorted(d.relative_to(target).as_posix() for _, d, _ in plan), ["sub/meta.bin", "user1.bin"])
            other = Path(tmp) / "elsewhere"           # a folder named otherwise: the archive's folder stays
            plan = sv.plan(files, other, Path(tmp) / "unpacked")
            self.assertEqual(sorted(d.relative_to(other).as_posix() for _, d, _ in plan),
                             ["Hollow Knight/sub/meta.bin", "Hollow Knight/user1.bin"])


if __name__ == "__main__":
    unittest.main()
