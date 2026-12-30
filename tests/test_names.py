"""The library name of a game: its folder, corrected by the title in its own files when both name the same game."""
import json
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401
import chira_library as lib


class Names(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.group = Path(temp.name) / "nov7"

    def name(self, folder, title=None, exe="Game.exe"):
        root = self.group / folder
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / exe).write_bytes(b"MZ")
        if title:
            (root / "data" / "System.json").write_text(json.dumps({"gameTitle": title}), encoding="utf-8")
        return lib.display_name(root / exe, self.group)

    def test_a_folder_that_says_nothing_gives_way_to_the_stored_title(self):
        for folder in ("Game", "build2", "New folder (3)", "RJ01000006", "v1.0.3", "Release"):
            self.assertEqual(self.name(folder, "ほしぞら！喫茶店"), "ほしぞら！喫茶店", folder)

    def test_a_folder_above_still_names_the_game(self):
        self.assertEqual(self.name("Moonlit Shrine/build2"), "Moonlit Shrine")

    def test_a_good_folder_name_is_kept(self):
        for folder, title in (("与看店少女的30天", "philo"), ("Chamber Quest", "Another Name"),
                              ("Hotel 2", "Hotel"), ("Hotel 2", "Hotel 3"), ("Extra Credit", "Extra Credit"),
                              ("Fragrant Olive", "Fragrant Olive ～A Long Fall～"), ("MesuGakiGal", "MesugakiGal")):
            self.assertEqual(self.name(folder, title), folder)

    def test_a_number_can_be_the_name(self):
        self.assertEqual(self.name("2048"), "2048")
        self.assertEqual(self.name("428", exe="start.exe"), "428")

    def test_outside_a_games_folder_the_title_comes_before_the_folders_above(self):
        for folder in ("usb/build2", "Games/RJ01000006"):
            self.name(folder, "Golden Cat")
            self.assertEqual(lib.display_name(self.group / folder / "Game.exe"), "Golden Cat")
        self.name("Moonlit Shrine/build2")
        self.assertEqual(lib.display_name(self.group / "Moonlit Shrine/build2/Game.exe"), "Moonlit Shrine")

    def test_spaces_are_never_lost_to_an_exe_name(self):
        for folder, exe, want in (("moonlit shrine", "MoonlitShrine.exe", "Moonlit Shrine"),
                                  ("my_little_farm", "MyLittleFarm.exe", "My Little Farm"),
                                  ("hero core", "HEROCORE.exe", "hero core"), ("моя игра", "МояИгра.exe", "моя игра")):
            self.assertEqual(self.name(folder, exe=exe), want)

    def test_initials_become_the_words(self):
        self.assertEqual(self.name("GCP_trial", "GoldenCatPrincess"), "Golden Cat Princess")
        self.assertEqual(self.name("bgs-0_0_42", exe="bucket ghost school 0.4backup.exe"), "bucket ghost school")
        self.assertEqual(self.name("ABC", "Golden Cat Princess"), "ABC")

    def test_the_same_letters_better_written(self):
        self.assertEqual(self.name("honey-trap-classroom-8", "Honey Trap Classroom 8: Don't Look"),
                         "Honey Trap Classroom 8")
        self.assertEqual(self.name("Moeka_Exposures_Temptation", "Moeka Exposure's Temptation"),
                         "Moeka Exposure's Temptation")

    def test_release_words_after_the_title_go(self):
        self.assertEqual(self.name("ProjectAurora 2.0.0 steam", "Project Aurora"), "Project Aurora")
        self.assertEqual(self.name("Flower_in_the_Night_DemoStandard_v0.20", "FlowerInTheNight"), "Flower in the Night")
        self.assertEqual(self.name("Moeka Temptation EA1", "Moeka Temptation"), "Moeka Temptation")
        self.assertEqual(self.name("Moeka Temptation Steam Engine", "Moeka Temptation"), "Moeka Temptation Steam Engine")

    def test_a_whole_sentence_run_together_is_split_a_brand_is_not(self):
        self.assertEqual(self.name("GoingToAllNPCsVR"), "Going To All NPCs VR")
        for brand in ("HypnoWorker", "MesuGakiGal"):
            self.assertEqual(self.name(brand), brand)


if __name__ == "__main__":
    unittest.main()
