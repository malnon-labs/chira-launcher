"""Diagnose's advice names the right package for a missing DLL and the right flag for the game's engine."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_diagnose as diag
import chira_windiag as windiag

EVENT = {"time": 0, "program": "Game.exe", "path": "", "module": "nvwgf2umx.dll", "code": "c0000005"}


def advice(line, engine="", windows=False, events=()):
    """What Diagnose advises for a game whose log holds this line."""
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "logs" / "Game.log"
        log.parent.mkdir()
        log.write_text(f"# 2026-12-22 18:48:39  Game.exe\n# prefix x\n\n{line}\n", encoding="utf-8")
        with mock.patch.object(windiag, "read_events", return_value=""), \
                mock.patch.object(windiag, "parse_events", return_value=list(events)), \
                mock.patch.object(windiag.win, "missing_dlls", return_value=([], [])), \
                mock.patch.object(diag, "launch_time", return_value=0):
            found = diag.analyze(Path(tmp) / "g" / "Game.exe", Path(tmp) / "p", engine, log, windows=windows)["findings"]
    return " ".join(f["advice"] for f in found)


class MissingDll(unittest.TestCase):

    def missing(self, dll):
        return advice(f'0024:err:module:import_dll Library {dll} (which is needed by L"C:\\Game.exe") not found')

    def test_mfc42_is_from_visual_c_6(self):
        for dll in ("MFC42.DLL", "MFC42u.dll"):
            text = self.missing(dll)
            self.assertIn("winetricks mfc42", text)
            self.assertNotIn("vcrun2022", text)

    def test_msvcp60_is_from_visual_c_6_too(self):
        text = self.missing("MSVCP60.dll")
        self.assertIn("winetricks vcrun6.", text)
        self.assertNotIn("vcrun2022", text)
        self.assertNotEqual(windiag.dll_advice("MSVCP60.dll"), windiag.VC)       # part of Windows
        self.assertEqual(windiag.dll_advice("msvcp140.dll"), windiag.VC)

    def test_newer_mfc_keeps_its_visual_c_hint(self):
        for dll in ("mfc100.dll", "mfc140u.dll", "MSVCP140.dll"):
            self.assertIn("vcrun2022", self.missing(dll))

    def test_on_windows_microsofts_page_does_not_have_mfc42(self):
        self.assertNotEqual(windiag.dll_advice("MFC42u.dll"), windiag.VC)
        self.assertEqual(windiag.dll_advice("mfc140u.dll"), windiag.VC)
        crash = advice("x", windows=True, events=[{**EVENT, "module": "mfc42.dll"}])
        self.assertNotIn("Visual C++", crash)


class Direct3D11(unittest.TestCase):
    CASES = [(line, windows) for line in ("VK_ERROR_DEVICE_LOST", "D3D12CreateDevice failed") for windows in (False, True)]

    def texts(self, engine):
        texts = [advice(line, engine, windows) for line, windows in self.CASES]
        return texts + [advice("x", engine, True, [EVENT])]              # a crash in the driver's own file

    def test_unity_gets_unitys_flag(self):
        for text in self.texts("Unity IL2CPP · BepInEx"):
            self.assertIn("'-force-d3d11'", text)
            self.assertNotIn("'-dx11'", text)

    def test_unreal_gets_unreals_flag(self):
        for text in self.texts("Unreal Engine"):
            self.assertIn("'-dx11'", text)
            self.assertNotIn("-force-d3d11", text)

    def test_any_other_engine_is_told_which_flag_is_whose(self):
        for engine in ("", "Unknown engine", "Godot"):
            for text in self.texts(engine):
                self.assertIn("Unity: '-force-d3d11', Unreal: '-dx11'", text)

    def test_an_unreal_message_tells_the_engine_by_itself(self):
        for windows in (False, True):
            text = advice("Unreal Engine is exiting due to D3D device being lost", "", windows)
            self.assertIn("'-dx11'", text)
            self.assertNotIn("Unity", text)


if __name__ == "__main__":
    unittest.main()
