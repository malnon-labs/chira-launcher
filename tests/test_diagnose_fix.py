"""Diagnose → Apply: a launch option quoted in a finding's advice goes into the game's launch options."""
import unittest
from unittest import mock

from _env import HOME, linux_only
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_dialogs as d  # noqa: E402
import chira_diagnose as diag  # noqa: E402
import chira_launchcore as core  # noqa: E402


class Fixes(unittest.TestCase):

    def test_quoted_launch_options_are_found_in_advice(self):
        self.assertEqual(diag.fixes("Try 'PROTON_USE_WINED3D=1 %command%' for old games, or 'winecfg'."),
                         ["PROTON_USE_WINED3D=1 %command%"])
        self.assertEqual(diag.fixes("e.g. '%command% -force-d3d11'"), ["%command% -force-d3d11"])
        self.assertEqual(diag.fixes("try 'WINE_CPU_TOPOLOGY=4:0' or 'PROTON_FORCE_LARGE_ADDRESS_AWARE=1'."),
                         ["WINE_CPU_TOPOLOGY=4:0", "PROTON_FORCE_LARGE_ADDRESS_AWARE=1"])
        self.assertEqual(diag.fixes("Install 'Visual C++' and the game's 'data' folder"), [])
        self.assertEqual(diag.fixes(""), [])

    def test_every_pattern_with_a_quoted_option_offers_it(self):
        offered = [f for _rx, _t, advice, _c in diag.PATTERNS if advice for f in diag.fixes(advice)]
        self.assertIn("PROTON_USE_WINED3D=1", " ".join(offered))

    @linux_only
    def test_merge_replaces_the_same_variable_and_adds_arguments_once(self):
        self.assertEqual(core.merge_options("", "PROTON_USE_WINED3D=1 %command%"), "PROTON_USE_WINED3D=1 %command%")
        self.assertEqual(core.merge_options("PROTON_LOG=1 %command% -windowed", "PROTON_USE_WINED3D=1"),
                         "PROTON_LOG=1 PROTON_USE_WINED3D=1 %command% -windowed")
        self.assertEqual(core.merge_options("PROTON_USE_WINED3D=0 %command%", "PROTON_USE_WINED3D=1 %command%"),
                         "PROTON_USE_WINED3D=1 %command%")
        self.assertEqual(core.merge_options("%command% -force-d3d11", "%command% -force-d3d11"),
                         "%command% -force-d3d11")
        self.assertEqual(core.merge_options("-windowed", "%command% -force-d3d11"), "-windowed -force-d3d11")
        self.assertEqual(core.merge_options("gamemoderun %command%", "A=1 %command% -x"),
                         "A=1 gamemoderun %command% -x")
        self.assertEqual(core.merge_options("X='a b' %command%", "Y=2"), "X='a b' Y=2 %command%")
        self.assertEqual(core.merge_options("", "mangohud %command%"), "mangohud %command%")      # a wrapper
        self.assertEqual(core.merge_options("A=1 %command% -x", "mangohud %command%"), "A=1 mangohud %command% -x")
        self.assertEqual(core.merge_options("%command% -w 1280", "%command% -h 1280"), "%command% -w 1280 -h 1280")
        with self.assertRaises(ValueError):
            core.merge_options("X='broken", "Y=2")


class Dialog(unittest.TestCase):

    def test_apply_and_undo_from_the_diagnose_window(self):
        result = {"findings": [{"title": "Old DirectX", "template": "Old DirectX", "args": [],
                                "advice": "Try 'PROTON_USE_WINED3D=1 %command%'.", "certainty": "possible",
                                "source": "Proton log", "line": "x"}],
                  "notes": [], "errors": [], "logs": [], "events": [], "loops": []}
        options = ["PROTON_LOG=1 %command%"]
        with mock.patch.object(d, "bridge"), mock.patch.object(d.ocsetup, "find", lambda: None):
            w = d.DiagnoseDialog(None, HOME / "g.exe", HOME / "pfx", "Alpha", "Unity", HOME / "g.log",
                                 ui={}, options=(lambda: options[0], lambda text: options.__setitem__(0, text)))
        self.addCleanup(w.deleteLater)
        w.show_result(result)
        self.assertIn("fix:0", w.summary.toHtml())
        w.summary.anchorClicked.emit(QUrl("fix:0"))
        self.assertEqual(options[0], "PROTON_LOG=1 PROTON_USE_WINED3D=1 %command%")
        self.assertFalse(w.fix_row.isHidden())
        w.undo_fix()
        self.assertEqual(options[0], "PROTON_LOG=1 %command%")
        self.assertTrue(w.fix_row.isHidden())


if __name__ == "__main__":
    unittest.main()
