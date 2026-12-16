"""Library ⋯ → Export library: every game by default, or only the reviewed ones with their reviews."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _env import HOME  # noqa: F401  (throwaway HOME first)
from PySide6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication([])
import chira_ui_library as ui  # noqa: E402


def game(name, **more):
    return {"name": name, "path": f"/games/{name}/{name}.exe", "engine": "Unity", **more}


class Fake(ui.QWidget):
    export_reviews_dialog = ui.LibraryMixin.export_library_dialog

    def __init__(self, games):
        super().__init__()
        self.profiles = {}
        self.library = mock.Mock(history_entries=lambda: games)

    def set_status(self, *a):
        pass


class ExportLibrary(unittest.TestCase):

    def export(self, games, only=False, fmt=None, profiles=None, typed=None, existing=None):
        """Answer the export window, then save. Returns the text, the name and file type offered, and the window."""
        folder = Path(tempfile.mkdtemp(prefix="chira-export-"))
        seen, offered = [], []
        if existing:
            (folder / existing).write_text("keep me", encoding="utf-8")

        def answer(dialog):
            seen.append((dialog.format.currentData(), dialog.which.count()))
            if fmt:
                dialog.format.setCurrentIndex(dialog.format.findData(fmt))
            if only:
                dialog.which.setCurrentIndex(1)
            return ui.QDialog.Accepted

        def save(parent, title, start, filters):
            offered.append((Path(start).name, filters))
            return str(folder / (typed or Path(start).name)), filters
        fake = Fake(games)
        fake.profiles = profiles if profiles is not None else {}
        with mock.patch.object(ui.ExportDialog, "exec", answer), \
                mock.patch.object(ui.QFileDialog, "getSaveFileName", save), mock.patch.object(ui, "write_json"):
            fake.export_reviews_dialog()
        name, filters = offered[0]
        self.folder = folder
        if typed:
            name = next(p.name for p in folder.iterdir() if p.name != existing)
        return (folder / name).read_text(encoding="utf-8"), name, filters, seen[0]

    def test_csv_is_offered_first_and_is_the_only_file_type_in_the_save_window(self):
        text, name, filters, (fmt, _) = self.export([game("Alpha"), game("Beta")])
        self.assertEqual(fmt, "csv")
        self.assertTrue(name.startswith("game-library-") and name.endswith(".csv"), name)
        self.assertNotIn(";;", filters)
        self.assertIn("Alpha", text)
        self.assertIn("Beta", text)

    def test_the_chosen_format_is_written_and_remembered(self):
        profiles = {}
        text, name, *_ = self.export([game("Alpha")], fmt="json", profiles=profiles)
        self.assertTrue(name.endswith(".json"), name)
        self.assertIn('"games"', text)
        self.assertEqual(self.export([game("Alpha")], profiles=profiles)[3][0], "json")

    def test_a_dot_in_the_typed_name_does_not_change_the_format(self):
        text, name, *_ = self.export([game("Alpha")], typed="games 16.12")
        self.assertEqual(name, "games 16.12.csv")
        self.assertTrue(text.startswith("name,"), text[:60])

    def test_adding_the_extension_never_replaces_a_file_the_save_window_did_not_ask_about(self):
        text, name, *_ = self.export([game("Alpha")], typed="games", existing="games.csv")
        self.assertEqual(name, "games (2).csv")
        self.assertEqual((self.folder / "games.csv").read_text(), "keep me")

    def test_without_any_review_only_all_games_can_be_chosen(self):
        self.assertEqual(self.export([game("Alpha")])[3][1], 1)

    def test_with_reviews_all_games_or_only_the_reviewed_ones(self):
        games = [game("Alpha", rating=4, notes="great"), game("Beta")]
        text, name, *_ = self.export(games)
        self.assertIn("great", text)
        self.assertIn("Beta", text)
        text, name, *_ = self.export(games, only=True)
        self.assertIn("great", text)
        self.assertNotIn("Beta", text)
        self.assertTrue(name.startswith("game-reviews-"), name)


if __name__ == "__main__":
    unittest.main()
