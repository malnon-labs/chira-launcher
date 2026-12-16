"""Diagnose skips a regex when the text lacks every literal it needs: that must never change what is found."""
import re
import unittest

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_diagnose as diagnose


class Needles(unittest.TestCase):

    def test_what_a_pattern_needs(self):
        needs = diagnose.needles
        self.assertEqual(needs(r"Crash!!!"), ("Crash!!!",))
        self.assertEqual(set(needs(r"c0000135|STATUS_DLL_NOT_FOUND")), {"c0000135", "STATUS_DLL_NOT_FOUND"})
        self.assertEqual(needs(r"Library (\S+) \(which is needed by [^)]*\) not found"), (" (which is needed by ",))
        self.assertEqual(set(needs(r"D3D12(Util|Viewport)\.cpp")), {"D3D12"})

    def test_patterns_that_promise_nothing_are_always_run(self):
        for rx in (r"\d+", r"a?b?", r"x*|foo", r"(?i)error", r"[ab]cd|\w+"):
            self.assertIsNone(diagnose.needles(rx), rx)

    def test_every_needle_set_is_really_required(self):
        """For each pattern and the error filter: text matched by the regex always holds one of its literals."""
        samples = [
            "err:module:import_dll Library MSVCP140.dll (which is needed by L\"Game.exe\") not found",
            "c0000135", "c06d007e", "STATUS_DLL_NOT_FOUND", "stack overflow", "c00000fd", "c0000409",
            "VK_ERROR_DEVICE_LOST", "vkd3d: Device lost", "vkd3d_x: device lost", "Lost device", "DXVK: Device lost",
            "Unhandled exception: page fault on read access to 0x00000000 ",
            "Unhandled page fault on read access to 00000000 ", "Unhandled exception: illegal instruction",
            "Unhandled exception: privileged instruction", "EasyAntiCheat", "EAC has failed", "BEService",
            "mscoree.dll not found", "Wine Mono is not installed", "Failed to open data.pak", "Pak file x corrupt",
            "BepInEx: Error", "Doorstop failed", "[OC] Config", "OpenComposite", "std::range_error",
            "wstring_convert::from_bytes", "out of memory", "Out of video memory", "E_OUTOFMEMORY",
            "Failed to allocate", "Cannot find x.png", "Failed to load a.rpgmvp", "Fatal error!",
            "LowLevelFatalError", "Assertion failed: x", "Error: x", "an ERROR", "x Exception y", "exception: z",
            "it failed", "Failed", "Crash", "crash", "not found", "err:x", "Unhandled page fault",
            "err:fsync:fsync_init Server is running with WINEFSYNC but this process is not", "Could not load wine-mono",
            "err:ntdll:RtlpWaitForCriticalSection section x wait timed out", "wine: could not load kernel32.dll",
            "Bad EXE format", "not a valid Win32 application", "SteamAPI_Init failed",
            "SteamAPI_RestartAppIfNecessary", "err:quartz", "Failed to create media source", "gstreamer is missing",
            "DXVK: Failed to create Vulkan instance", "No Vulkan devices", "D3D12CreateDevice failed",
            "DXGI_ERROR_UNSUPPORTED", "vkd3d: Failed to create device", "wglCreateContext failed",
            "Failed to create an OpenGL context", "OpenGL 3.3 not supported",
            "err:steam:run_process Failed to create process x: 2", "err:steam:run_process Failed to create process x: 193",
            "A D3D11-compatible GPU (Feature Level 11.0, Shader Model 5.0) is required",
            "DirectX 12 is not supported", "D3D device being lost", "D3D12Util.cpp", "Failed to mount a.pak",
            "The global shader cache file x is missing", "Failed to initialize graphics device", "Crash!!!",
            "Mono path[0]", "BEService",
        ]
        for rx, *_ in diagnose.PATTERNS:                  # a pattern without a sample is not checked at all
            self.assertTrue(any(re.search(rx, s) for s in samples), rx)
        checked = 0
        for rx in [p[0] for p in diagnose.PATTERNS] + [diagnose.ERROR_RX.pattern]:
            need = diagnose.needles(rx)
            for sample in samples:
                found = re.search(rx, sample)
                if found and need is not None:
                    checked += 1
                    self.assertTrue(any(n in found.group(0) for n in need), (rx, sample, need))
        self.assertGreater(checked, 40)

    def test_cleaned_lines(self):
        for line, clean in (
                ("12.345:0124:0128:err:x: bad value '\"123456\"' here", "err:x: bad value here"),
                ("0024:err:module:load C:\\g\\bin\\a.dll at 0x7f00aabbcc code c0000005",
                 "err:module:load a.dll at code c0000005")):
            self.assertEqual(diagnose.clean_line(line), clean)

    def test_nearly_every_known_pattern_can_be_skipped(self):
        blind = [p[0] for p in diagnose.PATTERNS if diagnose.needles(p[0]) is None]
        self.assertLessEqual(len(blind), 2, blind)


if __name__ == "__main__":
    unittest.main()
