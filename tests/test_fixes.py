"""Diagnose → This fixed it: the user's own fixes come back for similar errors."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _env  # noqa: F401
import chira_fixes as fixes

LINE = "err:module:import_dll Library mfplat.dll (which is needed by game.exe) not found"


def result(*events, errors=()):
    return {"findings": [], "events": [{"line": x} for x in events], "errors": [{"clean": x} for x in errors]}


class Fixes(unittest.TestCase):

    def setUp(self):
        patch = mock.patch.object(fixes, "FILE", Path(tempfile.mkdtemp()) / "fixes.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_similar_error_in_another_game_brings_the_fix_back(self):
        fixes.add("/a.exe", "Alpha", LINE, "PROTON_USE_WINED3D=1 %command%")
        self.assertEqual([r["game"] for r in fixes.matching(result(LINE.replace("game.exe", "beta.exe")))], ["Alpha"])
        self.assertEqual(fixes.matching(result("Unhandled exception: page fault on read access to 0x0")), [])

    def test_numbers_do_not_matter_but_short_lines_must_be_the_same(self):
        self.assertTrue(fixes.similar("Crash at line 12", "crash at line 977"))
        self.assertFalse(fixes.similar("Fatal: a.dll", "Fatal: b.dll"))

    def test_the_error_is_remembered_until_the_game_works(self):
        fixes.remember("/a.exe", result(LINE))
        fixes.remember("/a.exe", result(LINE), "X=1")
        fixes.remember("/a.exe", result(errors=["harmless line of a good run"]))
        self.assertEqual((fixes.last("/a.exe")["lines"], fixes.last("/a.exe")["fix"]), ([LINE], "X=1"))
        fixes.add("/a.exe", "Alpha", LINE, "X=1")
        self.assertEqual(fixes.last("/a.exe"), {})

    def test_a_fix_can_be_forgotten(self):
        fixes.add("/a.exe", "Alpha", LINE, "X=1")
        fixes.forget(fixes.matching(result(LINE))[0])
        self.assertEqual(fixes.matching(result(LINE)), [])


    def test_another_missing_file_or_place_is_another_error(self):
        for one, other in ((LINE, LINE.replace("mfplat", "xinput1_3")), (LINE, LINE.replace("mfplat", "vcruntime140")),
                           ("Unhandled page fault on read access to 0x0", "Unhandled page fault on write access to 0x0"),
                           ("NullReferenceException at PlayerController.Update ()", "NullReferenceException at EnemyController.Update ()")):
            self.assertFalse(fixes.similar(one, other), other)
        self.assertTrue(fixes.similar(LINE, LINE.replace("game.exe", "My Other Game.exe")))
        self.assertTrue(fixes.similar("Unhandled page fault at 0x7f10ab", "Unhandled page fault at 0x00dead12"))

    def test_a_good_run_with_a_harmless_hint_keeps_the_crash_and_its_fix(self):
        fixes.remember("/a.exe", result(LINE), "X=1")
        hint = {**result(), "findings": [{"line": "some harmless hint", "certainty": "possible"}]}
        fixes.remember("/a.exe", hint)
        self.assertEqual((fixes.last("/a.exe")["lines"], fixes.last("/a.exe")["fix"]), ([LINE], "X=1"))

    def test_a_damaged_file_is_no_error(self):
        for text in ('{"rules": 5}', '{"rules": [{"line": 5, "text": "x"}]}', '{"last": {"/a.exe": "x"}}',
                     '{"last": {"/a.exe": {"lines": 5}}}', '{"last": {"/a.exe": {"lines": [5], "fix": 3, "when": "x"}}}'):
            fixes.FILE.write_text(text, encoding="utf-8")
            self.assertEqual(fixes.matching(result(LINE)), [], text)
            fixes.remember("/a.exe", result(LINE))
            self.assertEqual(fixes.last("/a.exe")["lines"], [LINE], text)

if __name__ == "__main__":
    unittest.main()
