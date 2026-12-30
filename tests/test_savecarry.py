"""The saves of a copy being removed go to the copy that stays."""
import tempfile
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401
import chira_savecarry as carry


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class Plan(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old, self.new = self.tmp / "Witch v1.0", self.tmp / "Witch v1.1"
        for root in (self.old, self.new):
            put(root / "Game.exe", "MZ")
        self.gone, self.keep = ({"path": str(r / "Game.exe"), "name": "Witch"} for r in (self.old, self.new))

    def pairs(self, *appdata):
        return [(a.relative_to(self.tmp).as_posix(), b.relative_to(self.tmp).as_posix(), exists)
                for a, b, exists in carry.plan(self.gone, self.keep, *appdata)]

    def test_rpg_maker_saves_go_to_the_same_folder(self):
        for root in (self.old, self.new):
            put(root / "www" / "js" / "rpg_managers.js")
        put(self.old / "www" / "save" / "file1.rpgsave", "mine")
        put(self.old / "www" / "save" / "same.rpgsave", "s")
        put(self.new / "www" / "save" / "same.rpgsave", "s")
        put(self.old / "www" / "save" / "config.rpgsave", "a")
        put(self.new / "www" / "save" / "config.rpgsave", "b")
        self.assertEqual(self.pairs(), [("Witch v1.0/www/save/config.rpgsave", "Witch v1.1/www/save/config.rpgsave", True),
                                        ("Witch v1.0/www/save/file1.rpgsave", "Witch v1.1/www/save/file1.rpgsave", False)])

    def test_game_files_are_never_taken_for_saves(self):
        put(self.old / "Game.rgss3a")
        put(self.old / "Save01.rvdata2")
        put(self.old / "System.rvdata2")
        put(self.old / "SaveTool.exe")
        put(self.old / "content" / "data01.pak")
        put(self.old / "content" / "level.sav")
        self.assertEqual([a for a, _, _ in self.pairs()], ["Witch v1.0/Save01.rvdata2"])

    def test_a_folder_that_may_hold_game_files_gives_only_its_saves(self):
        for root, text in ((self.old, "one"), (self.new, "two")):
            put(root / "UserData" / "shaders" / "base.pak", text)
            put(root / "data" / "storage" / "items.json", text)
        put(self.old / "UserData" / "slot1.sav")
        self.assertEqual([a for a, _, _ in self.pairs()], ["Witch v1.0/UserData/slot1.sav"])

    def test_a_save_folder_inside_such_a_folder_counts_whole(self):
        put(self.old / "UserData" / "global.sav")
        put(self.old / "UserData" / "Saves" / "slot1.json")
        put(self.old / "UserData" / "base.pak")
        self.assertEqual(sorted(a for a, _, _ in self.pairs()),                 # Windows sorts paths without case
                         ["Witch v1.0/UserData/Saves/slot1.json", "Witch v1.0/UserData/global.sav"])

    def test_saves_next_to_the_exe_and_numbered_folders_are_seen(self):
        put(self.old / "progress.sav")
        put(self.old / "save.dat")
        put(self.old / "SaveData1" / "slot.bin")
        self.assertEqual(sorted(a for a, _, _ in self.pairs()),
                         ["Witch v1.0/SaveData1/slot.bin", "Witch v1.0/progress.sav", "Witch v1.0/save.dat"])

    def test_unity_saves_follow_the_kept_copys_own_folder(self):
        for root, product in ((self.old, "Witch"), (self.new, "Witch 1.1")):
            put(root / "Game_Data" / "app.info", f"Studio\n{product}")
        one, two = self.tmp / "p1" / "AppData", self.tmp / "p2" / "AppData"
        put(one / "LocalLow" / "Studio" / "Witch" / "slot1.dat")
        put(one / "LocalLow" / "Studio" / "Witch" / "Player.log")
        put(one / "LocalLow" / "Studio" / "Witch" / "Unity" / "x" / "Analytics")
        self.assertEqual(self.pairs(one, two), [("p1/AppData/LocalLow/Studio/Witch/slot1.dat",
                                                 "p2/AppData/LocalLow/Studio/Witch 1.1/slot1.dat", False)])

    def test_a_shared_folder_needs_nothing(self):
        for root in (self.old, self.new):
            put(root / "Game_Data" / "app.info", "Studio\nWitch")
        shared = self.tmp / "p" / "AppData"
        put(shared / "LocalLow" / "Studio" / "Witch" / "slot1.dat")
        self.assertEqual(self.pairs(shared, shared), [])


if __name__ == "__main__":
    unittest.main()
