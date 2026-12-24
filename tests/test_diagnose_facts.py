"""What Diagnose gathers for Ask AI: the default ticks, and the facts of the last launch."""
import unittest
from unittest import mock

from _env import HOME
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_dialogs as d  # noqa: E402
import chira_diagnose as diag  # noqa: E402

LOG = "# 2026-12-23 18:29:28  'Game.exe'\n# prefix x\n# settings vr=session jp=False tool=False\n"


class DefaultTicks(unittest.TestCase):
    def ticks(self, ui):
        with mock.patch.object(d, "bridge"):
            w = d.DiagnoseDialog(None, HOME / "g.exe", HOME / "pfx", "Alpha", "Unity", HOME / "g.log", ui=ui)
        self.addCleanup(w.deleteLater)
        return {key: box.isChecked() for key, box in w.fact_boxes.items()}

    def test_everything_but_system_info_is_on(self):
        self.assertEqual(self.ticks({}), {"env": True, "system": False, "prefix": True})

    def test_a_choice_made_before_is_kept(self):
        self.assertEqual(self.ticks({"diag_facts": {"env": False, "system": True}}),
                         {"env": False, "system": True, "prefix": True})


class LaunchFacts(unittest.TestCase):
    def facts(self, text, windows):
        log = HOME / "facts.log"
        log.write_text(text, encoding="utf-8")
        with mock.patch.object(diag, "WINDOWS", windows), \
                mock.patch.object(diag.windiag, "code_page", return_value=1251):
            return "\n".join(diag.env_facts(HOME / "g.exe", log))

    def test_windows_tells_the_exit_code_and_the_code_page(self):
        facts = self.facts(LOG + "\n\n# exit code 0x00000000\n", True)
        self.assertIn("Exit code: 0x00000000", facts)
        self.assertIn("System code page: 1251 (932 = Japanese)", facts)
        self.assertNotIn("Exit code", self.facts(LOG, True))
        self.assertNotIn("code page", self.facts(LOG, False))

    def test_the_default_vr_value_is_not_taken_for_vr_being_on(self):
        for windows in (False, True):
            line = next(x for x in self.facts(LOG, windows).splitlines() if "vr=session" in x)
            self.assertIn("does not mean the game uses VR", line)
            self.assertNotIn("does not mean", self.facts(LOG.replace("vr=session", "vr=off"), windows))

    def test_a_recorded_launch_without_variables_is_not_called_old(self):
        self.assertNotIn("not recorded", self.facts(LOG, True))
        self.assertIn("not recorded", self.facts("", True))


if __name__ == "__main__":
    unittest.main()
