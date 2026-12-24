import hashlib
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_mtool as mt


def make_tool(tmp, with_sample=True):
    tool = Path(tmp) / "Tool"
    (tool / "gameLib").mkdir(parents=True)
    (tool / "loaders").mkdir()
    for dll in ("mzHook.dll", "mzHook32.dll", "wolfHook3.dll"):
        (tool / "loaders" / dll).write_bytes(b"MZ")
    (tool / "fakeLocalStorage.json").write_text(json.dumps({"engineSelVal": "Bing", "lastPath": "old"}))
    if with_sample:
        sample = json.loads(json.dumps(mt.DEFAULT_ENTRY))
        sample["constArgs"].update(dllPath="loaders\\wolfHook3.dll", gameExe="Z:\\x\\Game.exe", futureField="kept")
        sample["libConf"]["libConfKey"] = "aaaa"
        (tool / "gameLib" / "aaaa.gljson").write_text(json.dumps(sample))
    return tool


class MToolLibrary(unittest.TestCase):

    def test_hooks_only_for_combinations_seen_in_a_real_library(self):
        self.assertEqual(mt.hook_for("RPG Maker MV", "x86"), "mzHook32.dll")
        self.assertEqual(mt.hook_for("RPG Maker MZ", "x64"), "mzHook.dll")
        self.assertEqual(mt.hook_for("Wolf RPG Editor", "x86"), "wolfHook3.dll")
        self.assertIsNone(mt.hook_for("Wolf RPG Editor", "x64"))
        self.assertIsNone(mt.hook_for("Unity (Mono)", "x64"))
        self.assertIsNone(mt.hook_for("RPG Maker MV", None))

    def test_on_windows_the_path_stays_as_it_is(self):
        import chira_launchcore as core
        with mock.patch.object(core, "WINDOWS", True), tempfile.TemporaryDirectory() as tmp:
            _, entry = mt.build_entry(tmp, r"C:\Games\Moon\Game.exe", "mzHook.dll", True, "Moon")
        self.assertEqual(entry["constArgs"]["gameExe"], r"C:\Games\Moon\Game.exe")

    def test_key_is_md5_of_the_lower_case_windows_path(self):
        win = r"Z:\Home\Me\Game.exe"
        self.assertEqual(mt.lib_key(win), hashlib.md5(win.lower().encode()).hexdigest())
        import chira_launchcore as core
        with mock.patch.object(core, "WINDOWS", False):
            self.assertEqual(mt.windows_path("/home/me/My Game/Game.exe"), "Z:\\home\\me\\My Game\\Game.exe")

    def test_another_games_settings_are_not_copied_and_this_games_are_kept(self):
        tmp = tempfile.mkdtemp()
        tool = make_tool(tmp)
        sample = json.loads((tool / "gameLib" / "aaaa.gljson").read_text())
        sample["argAppend"], sample["constArgs"]["envAppend"] = "--other-game", {"A": "1"}
        sample["libConf"]["comment"] = "other"
        (tool / "gameLib" / "aaaa.gljson").write_text(json.dumps(sample))
        exe = Path(tmp) / "g" / "Game.exe"
        key, entry = mt.build_entry(tool, exe, "wolfHook3.dll", False, "T")
        self.assertEqual((entry["argAppend"], entry["constArgs"]["envAppend"], entry["libConf"]["comment"]),
                         ("", {}, ""))
        entry.update(argAppend="--mine")
        entry["libConf"].update(titleUser="My name", added="1")
        (tool / "gameLib" / f"{key}.gljson").write_text(json.dumps(entry))
        again = mt.build_entry(tool, exe, "wolfHook3.dll", False, "T")[1]
        self.assertEqual((again["argAppend"], again["libConf"]["titleUser"], again["libConf"]["added"]),
                         ("--mine", "My name", "1"))

    def test_a_damaged_entry_for_this_game_is_made_anew(self):
        tmp = tempfile.mkdtemp()
        tool = make_tool(tmp)
        exe = Path(tmp) / "g" / "Game.exe"
        key = mt.lib_key(mt.windows_path(exe))
        (tool / "gameLib" / f"{key}.gljson").write_text('{"constArgs": null, "libConf": null}')
        self.assertEqual(mt.build_entry(tool, exe, "wolfHook3.dll", False, "T")[1]["libConf"]["title"], "T")

    def test_register_game_writes_entry_and_last_game_and_backs_up_settings_once(self):
        tmp = tempfile.mkdtemp()
        tool = make_tool(tmp)
        exe = Path(tmp) / "g" / "Game.exe"
        key = mt.register_game(tool, exe, "wolfHook3.dll", False, "My Title")
        win = mt.windows_path(exe)
        self.assertEqual(key, mt.lib_key(win))
        entry = json.loads((tool / "gameLib" / f"{key}.gljson").read_text())
        self.assertEqual((entry["constArgs"]["gameExe"], entry["constArgs"]["dllPath"], entry["constArgs"]["is64Bit"]),
                         (win, "loaders\\wolfHook3.dll", False))
        self.assertEqual(entry["constArgs"]["futureField"], "kept")       # taken from MTool's own sample
        self.assertEqual((entry["libConf"]["libConfKey"], entry["libConf"]["title"]), (key, "My Title"))
        data = json.loads((tool / "fakeLocalStorage.json").read_text())
        self.assertEqual((data["lastPath"], data["lastLaunchKey"], data["engineSelVal"]), (win, key, "Bing"))
        self.assertEqual(json.loads(data["lastLaunchLibConfig"])["libConf"]["libConfKey"], key)
        bak = tool / "fakeLocalStorage.json.chira-bak"
        self.assertEqual(json.loads(bak.read_text())["lastPath"], "old")
        mt.register_game(tool, exe, "wolfHook3.dll", False, "Again")
        self.assertEqual(json.loads(bak.read_text())["lastPath"], "old")  # the first copy is kept

    def test_without_a_sample_the_default_entry_is_used(self):
        tmp = tempfile.mkdtemp()
        tool = make_tool(tmp, with_sample=False)
        key = mt.register_game(tool, Path(tmp) / "Game.exe", "mzHook.dll", True, "T")
        entry = json.loads((tool / "gameLib" / f"{key}.gljson").read_text())
        self.assertTrue(entry["constArgs"]["is64Bit"])
        self.assertTrue(entry["injectAtOEP"] and entry["makeLaunchBat"])

    def test_not_mtools_folder_or_unknown_hook_is_refused(self):
        tmp = tempfile.mkdtemp()
        with self.assertRaises(ValueError):
            mt.register_game(tmp, Path(tmp) / "Game.exe", "mzHook.dll", True, "T")
        tool = make_tool(tmp)
        with self.assertRaises(ValueError):
            mt.register_game(tool, Path(tmp) / "Game.exe", "nope.dll", True, "T")

    def test_patched_means_injectpath_exists(self):
        tmp = Path(tempfile.mkdtemp())
        self.assertFalse(mt.is_patched(tmp))
        (tmp / "injectPath").write_text("x")
        self.assertTrue(mt.is_patched(tmp))


if __name__ == "__main__":
    unittest.main()
