"""Find duplicate games: the same game twice (another version, another shop's edition)."""
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_dupes as dupes


def game(path, name, **more):
    return {"path": path, "name": name, **more}


class Groups(unittest.TestCase):

    def test_versions_and_editions_of_one_game_are_grouped(self):
        games = [game("/g/a/Witch v0.9/Game.exe", "Witch's Garden v0.9"),
                 game("/g/b/Witch 1.0/Game.exe", "Witch's Garden Ver1.0 [English]"),
                 game("/g/c/Other/Other.exe", "Another Story"),
                 game("/g/d/x/RJ01234567 thing/Game.exe", "Some title"),
                 game("/g/e/RJ01234567/Game.exe", "完全に別の名前")]
        found = [sorted(e["path"] for e in g) for g in dupes.groups(games)]
        self.assertIn(["/g/a/Witch v0.9/Game.exe", "/g/b/Witch 1.0/Game.exe"], found)
        self.assertIn(["/g/d/x/RJ01234567 thing/Game.exe", "/g/e/RJ01234567/Game.exe"], found)
        self.assertEqual(len(found), 2)

    def test_other_names_count_and_short_generic_names_do_not(self):
        games = [game("/a/x.exe", "Hoshi no Tabi", name_original="星の旅"),
                 game("/b/y.exe", "星の旅 Deluxe Edition"),
                 game("/c/Game.exe", "Game"), game("/d/Game.exe", "Game")]
        found = [sorted(e["path"] for e in g) for g in dupes.groups(games)]
        self.assertEqual(found, [["/a/x.exe", "/b/y.exe"]])

    def test_sequels_and_parts_are_not_taken_for_versions(self):
        pairs = [("Kingdom Tale 1.5", "Kingdom Tale 2.5"), ("Final Quest X", "Quest X"),
                 ("Witch (Part 2)", "Witch"), ("Rance 01", "Rance 03"), ("Saga II", "Saga III")]
        for one, two in pairs:
            self.assertEqual(dupes.groups([game("/a/x.exe", one), game("/b/y.exe", two)]), [], (one, two))

    def test_a_code_far_up_the_folders_does_not_group_a_bundle(self):
        games = [game("/g/RJ01234567 bundle/One/One.exe", "One Story"),
                 game("/g/RJ01234567 bundle/sub/Two/Two.exe", "Two Story")]
        self.assertEqual(dupes.groups(games), [])

    def test_a_group_the_user_said_differs_is_not_shown_again(self):
        games = [game("/a/x.exe", "Same Name"), game("/b/y.exe", "Same Name")]
        key = dupes.group_key(games)
        self.assertEqual(dupes.groups(games, dismissed=[key]), [])
        games.append(game("/c/z.exe", "Same Name"))                 # a third copy: asked again
        self.assertEqual(len(dupes.groups(games, dismissed=[key])), 1)

    def test_version_is_read_from_the_name_or_folder(self):
        self.assertEqual(dupes.version(game("/g/Witch v1.02/Game.exe", "Witch")), "1.02")
        self.assertEqual(dupes.version(game("/g/Witch/Game.exe", "Witch Ver.0.9b")), "0.9b")
        self.assertEqual(dupes.version(game("/g/Witch/Game.exe", "Witch")), "")

    def test_version_from_folders_inside_the_games_folder_only(self):
        from unittest import mock
        import chira_library as lib
        root = Path("/mnt/Backup 2024.11/Games")
        with mock.patch.object(type(lib.P), "games_dirs", new_callable=mock.PropertyMock, return_value=[root]):
            for path, wanted in (("Witch v1.02/Game.exe", "1.02"), ("Witch v1.02/www/Game.exe", "1.02"),
                                 ("nov7/Witch 1.02/Game.exe", "1.02"), ("nov7/Witch 1.02/www/Game.exe", "1.02"),
                                 ("2024.11/Witch/Game.exe", ""), ("Witch/Game.exe", ""), ("Game.exe", "")):
                exe = root / path
                self.assertEqual(dupes.version(dict(game(str(exe), "Witch"), group=lib.group_of(exe))), wanted, path)

    def test_dismissed_copies_stay_dismissed_when_one_goes(self):
        three = [game(f"/g/{n}/Game.exe", "Witch Garden") for n in "abc"]
        skip = [dupes.group_key(three)]
        self.assertEqual(dupes.groups(three[:2], skip), [])
        self.assertEqual(len(dupes.groups(three + [game("/g/d/Game.exe", "Witch Garden")], skip)), 1)


class Merge(unittest.TestCase):

    def test_what_the_removed_copy_had_moves_to_the_kept_one(self):
        keep = game("/k.exe", "K", rating=3, notes="good", play_seconds=100, play_count=2, first_played=50,
                    last_played=60, play_days={"2026-01-01": 100}, tags=["rpg"])
        gone = game("/g.exe", "G", rating=5, notes="great ending", play_seconds=40, play_count=1, first_played=10,
                    last_played=90, play_days={"2026-01-01": 10, "2026-01-02": 30}, tags=["rpg", "jp"],
                    status="finished")
        dupes.merge_into(keep, gone)
        self.assertEqual(keep["play_seconds"], 140)
        self.assertEqual(keep["play_count"], 3)
        self.assertEqual((keep["first_played"], keep["last_played"]), (10, 90))
        self.assertEqual(keep["play_days"], {"2026-01-01": 110, "2026-01-02": 30})
        self.assertEqual(keep["rating"], 3)                             # the kept copy's own rating wins
        self.assertIn("good", keep["notes"])
        self.assertIn("great ending", keep["notes"])
        self.assertEqual(keep["tags"], ["rpg", "jp"])
        self.assertEqual(keep["status"], "finished")
        for field in ("play_seconds", "play_days", "rating", "notes", "tags", "status"):
            self.assertNotIn(field, gone)                               # not counted twice in History

    def test_an_empty_kept_copy_takes_the_rating(self):
        keep, gone = game("/k.exe", "K"), game("/g.exe", "G", rating=4, notes="n")
        dupes.merge_into(keep, gone)
        self.assertEqual((keep["rating"], keep["notes"]), (4, "n"))


if __name__ == "__main__":
    unittest.main()
