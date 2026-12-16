"""Removed games keep their history: rating, notes, play time (history.json)."""
import json
import unittest
from unittest import mock

from _env import HOME
import chira_library as lib

GAMES = HOME / "history-games"
PLAYED = {"play_count": 3, "play_seconds": 120, "first_played": 10.0, "last_played": 20.0,
          "play_days": {"2026-01-02": 120}, "rating": 4, "notes": "good", "status": "completed",
          "tags": ["farming"]}


def game(folder, exe="Run.exe"):
    path = GAMES / folder / exe
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ")
    return path


class History(unittest.TestCase):

    def setUp(self):
        for f in (lib.LIBRARY_FILE, lib.HISTORY_FILE):
            f.unlink(missing_ok=True)
            f.with_name(f.name + ".bak").unlink(missing_ok=True)
        for f in (lib.LIBRARY_FILE.parent / "backups").glob("*.json"):
            f.unlink()
        lib.UNREADABLE.clear()
        lib._backed_up.clear()
        self.library = lib.Library()

    def played(self, folder="Alpha Quest", exe="Run.exe"):
        path = game(folder, exe)
        entry = self.library.add(path)
        entry.update(json.loads(json.dumps(PLAYED)))
        self.library.save()
        return path

    def test_removed_game_stays_in_history_after_a_restart(self):
        path = self.played()
        self.library.remove(path)
        record = lib.Library().history[str(path)]
        self.assertEqual((record["play_seconds"], record["rating"], record["notes"]), (120, 4, "good"))
        self.assertTrue(record["removed"])

    def test_every_game_is_listed_once_removed_or_not(self):
        kept, gone = self.played("Kept"), self.played("Gone")
        self.library.remove(gone)
        listed = {e["path"]: bool(e.get("removed")) for e in self.library.history_entries()}
        self.assertEqual(listed, {str(kept): False, str(gone): True})

    def test_adding_the_game_again_brings_everything_back(self):
        path = self.played()
        self.library.remove(path)
        entry = self.library.add(path)
        for key, value in PLAYED.items():
            self.assertEqual(entry[key], value, key)
        self.assertNotIn(str(path), self.library.history)

    def test_a_custom_name_comes_back(self):
        path = self.played()
        self.library.get(path).update(name="My title", custom_name=True)
        self.library.remove(path)
        self.assertEqual(self.library.add(path)["name"], "My title")

    def test_a_moved_game_is_matched_by_folder_and_exe_and_keeps_its_cover(self):
        path = self.played("Alpha Quest")
        lib.atomic_write(lib.cover_path(path), b"cover")
        self.library.remove(path)
        path.unlink()
        moved = game("elsewhere/Alpha Quest")
        self.assertEqual(self.library.add(moved)["rating"], 4)
        self.assertEqual(lib.cover_path(moved).read_bytes(), b"cover")
        self.assertEqual(self.library.history, {})

    def test_a_folder_name_that_says_nothing_never_matches(self):
        path = self.played("one/Game", "Game.exe")
        self.library.remove(path)
        path.unlink()
        self.assertNotIn("rating", self.library.add(game("two/Game", "Game.exe")))
        self.assertIn(str(path), self.library.history)

    def test_a_second_copy_does_not_take_the_history(self):
        path = self.played("Alpha Quest")
        self.library.remove(path)                   # the files are still there
        self.assertNotIn("rating", self.library.add(game("copy/Alpha Quest")))

    def test_the_removed_batch_from_an_older_version_is_taken_over(self):
        path = str(game("Old"))
        lib.save_json(lib.LIBRARY_FILE, {"games": {}, "removed": [path],
                                         "undo": [{"path": path, "name": "Old", "rating": 5}]})
        self.assertEqual(lib.Library().history[path]["rating"], 5)

    def test_forget_drops_records_when_a_removal_is_undone(self):
        path = self.played()
        self.library.remove(path)
        self.library.forget_history([str(path)])
        self.assertEqual(lib.Library().history, {})

    def test_clearing_a_removed_game_deletes_its_record(self):
        path = self.played()
        self.library.remove(path)
        self.library.clear_history([str(path)])
        self.assertEqual(lib.Library().history, {})

    def test_clearing_a_library_game_resets_play_data_and_keeps_rating_and_notes(self):
        path = self.played()
        self.library.clear_history([str(path)])
        entry = lib.Library().get(path)
        self.assertEqual((entry["rating"], entry["notes"]), (4, "good"))
        for key in lib.PLAY_FIELDS:
            self.assertFalse(entry.get(key), key)

    def test_clear_everything_keeps_the_library(self):
        kept, gone = self.played("Kept"), self.played("Gone")
        self.library.remove(gone)
        self.library.clear_history()
        again = lib.Library()
        self.assertEqual((list(again.games), again.history), ([str(kept)], {}))

    def test_cleared_history_is_gone_from_the_backups_too(self):
        gone, kept = self.played("Secret Title"), self.played("Kept")
        self.library.remove(gone)
        lib._backed_up.clear()
        self.library.save()                          # a later run: the files are backed up again
        self.library.remove(kept)
        self.library.clear_history([str(gone)])
        files = [lib.LIBRARY_FILE, lib.HISTORY_FILE]
        files += [f.with_name(f.name + ".bak") for f in files]
        files += list((lib.LIBRARY_FILE.parent / "backups").glob("*.json"))
        for f in files:
            if f.is_file():
                data = json.loads(f.read_text())
                left = [data.get("games", {}).get(str(gone)),
                        *[e for e in data.get("undo", []) if e["path"] == str(gone)]]
                self.assertEqual([x for x in left if x], [], f.name)
        self.assertIn(str(kept), lib.Library().history)

    def test_undo_cannot_bring_back_what_was_cleared(self):
        path = self.played()
        self.library.undo = [self.library.get(path)]
        self.library.remove(path)
        self.library.clear_history([str(path)])
        self.assertEqual(lib.Library().undo, [])

    def test_a_game_restored_at_a_new_place_leaves_the_undo_batch(self):
        path = self.played("Alpha Quest")
        self.library.undo = [self.library.get(path)]
        self.library.remove(path)
        path.unlink()
        moves = []
        self.library.on_moved = lambda old, new: moves.append((old, new))
        moved = game("elsewhere/Alpha Quest")
        self.library.add(moved)
        self.assertEqual(self.library.undo, [])
        self.assertEqual(moves, [(str(path), str(moved))])          # settings and prefix follow

    def test_an_unplugged_drive_does_not_lose_its_history_to_a_copy(self):
        path = self.played("drive/games/Alpha Quest")
        self.library.remove(path)
        for f in (path,):
            f.unlink()
        path.parent.rmdir()
        path.parent.parent.rmdir()                          # the whole drive is gone
        self.assertNotIn("rating", self.library.add(game("local/Alpha Quest")))

    def test_a_cover_the_user_removed_stays_removed(self):
        path = self.played()
        self.library.get(path)["cover_user_set"] = True
        self.library.remove(path)
        self.assertTrue(self.library.add(path)["cover_user_set"])

    def test_a_game_with_nothing_to_remember_is_not_listed(self):
        path = game("Never Played")
        self.library.add(path)
        self.assertTrue(self.library.remove(path))
        self.assertEqual(self.library.history, {})

    def test_the_old_removed_batch_has_no_removal_date(self):
        path = str(game("Old"))
        lib.save_json(lib.LIBRARY_FILE, {"games": {}, "removed": [path],
                                         "undo": [{"path": path, "name": "Old", "rating": 5}]})
        self.assertEqual(lib.Library().history[path]["removed"], -1)

    def test_a_clear_that_cannot_be_written_says_so(self):
        path = self.played()
        with mock.patch.object(lib, "save_json", return_value=False):
            self.assertFalse(self.library.clear_history([str(path)]))

    def test_nothing_is_removed_when_the_history_cannot_be_written(self):
        path = self.played()
        with mock.patch.object(lib, "save_json", return_value=False):
            self.assertFalse(self.library.archive([self.library.get(path)]))
        self.assertEqual(self.library.history, {})


if __name__ == "__main__":
    unittest.main()
