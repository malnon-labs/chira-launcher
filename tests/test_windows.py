"""The Windows version. The plain logic is tested on every system, what calls Windows only there."""
import base64
import os
import re
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_diagnose as diag
import chira_gamepad as gamepad
import chira_launchcore as core
import chira_win as win
import chira_windiag as windiag
from chira_platform import WINDOWS

P = win.Proc


def fake_exe(path, dlls=(), bits=64):
    """A minimal PE file that imports dlls."""
    plus = bits == 64
    names, rows = b"", b""
    base = 0x1000
    table = 20 * (len(dlls) + 1)
    for dll in dlls:
        rows += struct.pack("<IIIII", 0, 0, 0, base + table + len(names), 0)
        names += dll.encode() + b"\0"
    data = rows + b"\0" * 20 + names
    optional = struct.pack("<H", 0x20B if plus else 0x10B).ljust(112 if plus else 96, b"\0")
    optional += b"\0" * 8 + struct.pack("<II", base if dlls else 0, table) + b"\0" * 112
    section = b".idata\0\0" + struct.pack("<IIII", len(data), base, len(data), 0x400) + b"\0" * 16
    head = b"MZ" + b"\0" * 58 + struct.pack("<I", 0x40) + b"PE\0\0"
    head += struct.pack("<HH12xHH", 0x8664 if plus else 0x14C, 1, len(optional), 0) + optional + section
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(head.ljust(0x400, b"\0") + data)
    return Path(path)


class RunningPrograms(unittest.TestCase):
    GAME = r"D:\Games\Moon"

    def test_programs_in_the_games_folder_are_the_game_whatever_the_letter_case(self):
        run = win.Running({1: P(0, "Moon.exe", r"d:\games\MOON\bin\Moon.exe", 5.0),
                           2: P(0, "Other.exe", r"D:\Games\Moonlight\Other.exe", 5.0), 3: P(0, "x.exe", "", 0.0)})
        self.assertEqual(run.get(self.GAME, set()), {1})
        self.assertEqual(run.get(r"D:\Games\Sun", set()), set())

    def test_a_game_lying_loose_in_downloads_does_not_own_its_subfolders(self):
        folder = PureWindowsPath(str(Path.home())) / "Downloads"
        with mock.patch.object(win.Path, "home", return_value=PureWindowsPath(r"C:\Users\Ann")):
            folder = PureWindowsPath(r"C:\Users\Ann\Downloads")
            run = win.Running({1: P(0, "game.exe", str(folder / "game.exe"), 1.0),
                               2: P(0, "tool.exe", str(folder / "tool" / "tool.exe"), 1.0)})
            self.assertEqual(run.get(folder), {1})
            self.assertEqual(win.Running({1: P(0, "a.exe", r"C:\Program Files\App\a.exe", 1.0)}).get("C:\\"), set())

    def test_a_game_lying_loose_in_a_games_folder_does_not_own_the_other_games(self):
        run = win.Running({1: P(0, "Puzzle.exe", r"D:\Games\Puzzle.exe", 1.0),
                           2: P(0, "Moon.exe", r"D:\Games\Moon\Moon.exe", 1.0)})
        with mock.patch.object(win, "games_folders", lambda: [r"d:\games"]):
            self.assertEqual(run.get(r"D:\Games"), {1})
            self.assertEqual(run.get(r"D:\Games\Moon"), {2})
        import chira_common                                      # and the setting is what is asked
        self.assertEqual(win.games_folders(), chira_common.P.games_dirs)

    def test_what_a_launch_started_counts_also_after_the_starter_ended(self):
        launches = win.Launches()
        launches.add(self.GAME, 10, 100.0)
        launches.update({10: P(1, "start.exe", r"D:\Games\Moon\start.exe", 100.0),
                         11: P(10, "real.exe", r"C:\Temp\x\real.exe", 101.0)})
        later = {11: P(10, "real.exe", r"C:\Temp\x\real.exe", 101.0), 12: P(11, "part.exe", r"C:\Temp\p.exe", 102.0)}
        launches.update(later)
        self.assertEqual(launches.running(self.GAME, later), {11, 12})
        launches.update({})
        self.assertEqual(launches.families, {})

    def test_a_browser_the_game_opened_and_reused_numbers_are_not_the_game(self):
        launches = win.Launches()
        launches.add(self.GAME, 10, 100.0)
        procs = {10: P(1, "Moon.exe", "", 100.0), 11: P(10, "chrome.exe", "", 101.0), 12: P(11, "chrome.exe", "", 102.0),
                 13: P(10, "older.exe", "", 50.0)}           # its parent's number was someone else's then
        launches.update(procs)
        self.assertEqual(launches.running(self.GAME, procs), {10})
        reused = {10: P(1, "svc.exe", "", 900.0)}
        launches.update(reused)
        self.assertEqual(launches.running(self.GAME, reused), set())


class Launching(unittest.TestCase):

    def build(self, s, **more):
        return core.build_launch(Path("/g/Moon/Moon.exe"), s, "windows", {}, "/g/Moon", {"PATH": "x"}, steam_dir="",
                                 openvr_runtime=None, openxr_json=None, proton_log_dir="", **more)

    def test_the_exe_starts_directly_with_its_options(self):
        plan = self.build({"launch_options": "A=1 %command% -w", "vr_mode": "session"})
        self.assertEqual(plan["command"], [str(Path("/g/Moon/Moon.exe")), "-w"])
        self.assertEqual(plan["env"], {"PATH": "x", "A": "1"})
        self.assertEqual(plan["cwd"], str(Path("/g/Moon")))

    def test_vr_off_hides_the_headset(self):
        self.assertIn("XR_RUNTIME_JSON", self.build({"vr_mode": "off"})["env"])

    def test_japanese_locale_needs_locale_emulator(self):
        plan = self.build({"jp_locale": True})
        self.assertEqual(len(plan["command"]), 1)
        self.assertTrue(plan["notes"])
        self.assertEqual(plan["jp_skipped"], "Locale Emulator is not set up")
        with tempfile.TemporaryDirectory() as folder:
            le = str(Path(folder, "LEProc.exe"))
            Path(le).touch()
            plan = self.build({"jp_locale": True}, locale_emulator=le)      # unpacked, its installer never opened
            self.assertEqual(len(plan["command"]), 1)
            self.assertIn("LEInstaller.exe", plan["notes"][0])
            Path(folder, "LECommonLibrary.dll").touch()
            plan = self.build({"jp_locale": True, "launch_options": "%command% -w"}, locale_emulator=le)
            self.assertEqual(plan["command"], [le, str(Path("/g/Moon/Moon.exe")), "-w"])
            self.assertEqual(plan["notes"], [])
            self.assertEqual(plan["jp_skipped"], "")
            plan = self.build({"jp_locale": True, "launch_options": '%command% "two words"'}, locale_emulator=le)
            self.assertEqual(plan["command"][2:], ['"two words"'])           # LEProc drops the outer quotes
            with mock.patch.object(core, "architecture", return_value="x64"):
                plan = self.build({"jp_locale": True}, locale_emulator=le)
            self.assertEqual(len(plan["command"]), 1)
            self.assertIn("32-bit", plan["notes"][0])
            self.assertEqual(plan["jp_skipped"], "64-bit game")

    def test_the_games_folder_is_its_prefix(self):
        found = core.effective_prefix("shared", Path("/g/Moon/Moon.exe"), "", "windows", shared="/s", dedicated=None)
        self.assertEqual(found, (Path("/g/Moon"), False))

    def test_backslashes_and_spaces_survive_the_options_field(self):
        words = core.split_words(r'"C:\My Tools\new.exe" %command% -dir D:\saves\new', windows=True)
        self.assertEqual(words, [r"C:\My Tools\new.exe", "%command%", "-dir", r"D:\saves\new"])
        self.assertEqual(core.split_words(" ".join(core.quote_word(w, windows=True) for w in words), windows=True), words)
        with self.assertRaises(ValueError):
            core.split_words('"open', windows=True)

    def test_our_own_folder_is_not_on_a_games_path(self):
        env = {"PATH": r"C:\Chira\_internal\PySide6;C:\Windows", "QT_PLUGIN_PATH": r"c:\chira\_internal\PySide6\plugins"}
        self.assertEqual(win.clean_environ(env, r"C:\Chira\_internal"), {"PATH": r"C:\Windows"})


class ExeNeeds(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.system = self.root / "sys"
        fake_exe(self.system / "kernel32.dll")

    def test_missing_dlls_are_found_also_one_step_down(self):
        exe = fake_exe(self.root / "g" / "Game.exe", ["KERNEL32.dll", "engine.dll", "api-ms-win-crt-heap-l1-1-0.dll"])
        fake_exe(self.root / "g" / "engine.dll", ["kernel32.dll", "MSVCP140.dll"])
        with mock.patch.dict(os.environ, PATH=""):
            self.assertEqual(win.missing_dlls(exe, [self.system]), ([("MSVCP140.dll", "engine.dll")], []))

    def test_side_by_side_runtimes_are_not_called_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = fake_exe(Path(tmp) / "g.exe", ["MSVCR90.dll", "MSVCP80.dll", "mfc90u.dll", "MSVCR70.dll"])
            with mock.patch.dict(os.environ, PATH=""):
                self.assertEqual(win.missing_dlls(exe, [])[0], [("MSVCR70.dll", "g.exe")])

    def test_a_dll_of_the_other_bitness_is_named(self):
        exe = fake_exe(self.root / "g" / "Game.exe", ["engine.dll"], bits=32)
        fake_exe(self.root / "g" / "engine.dll", bits=64)
        with mock.patch.dict(os.environ, PATH=""):
            self.assertEqual(win.missing_dlls(exe, [self.system]), ([], ["engine.dll"]))

    def test_a_file_that_is_no_program_says_nothing(self):
        (self.root / "a.exe").write_bytes(b"MZ" + b"\0" * 5000)
        self.assertEqual(win.missing_dlls(self.root / "a.exe", [self.system]), ([], []))


EVENT = ("<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='Application "
         "Error'/><EventID>1000</EventID><TimeCreated SystemTime='2026-12-22T09:24:14.3294514Z'/></System><EventData>"
         "<Data Name='AppName'>Game.exe</Data><Data Name='AppVersion'>1</Data><Data Name='AppTimeStamp'>6</Data>"
         "<Data Name='ModuleName'>nvwgf2umx.dll</Data><Data Name='ModuleVersion'>1</Data><Data Name='ModuleTimeStamp'>"
         "e</Data><Data Name='ExceptionCode'>c0000005</Data><Data Name='FaultingOffset'>0</Data><Data Name='ProcessId'>"
         "0x1</Data><Data Name='ProcessCreationTime'>0</Data><Data Name='AppPath'>D:\\Games\\Moon\\Game.exe</Data>"
         "</EventData></Event>")
WHEN = 1797931454             # 2026-12-22 09:24:14 UTC


class Diagnose(unittest.TestCase):

    def find(self, log="", events="", since=None, exe=PureWindowsPath(r"D:\Games\Moon\Game.exe")):
        with mock.patch.object(windiag, "Path", lambda p: p), mock.patch.object(win, "missing_dlls", return_value=([], [])):
            return windiag.findings(exe, log, since, events)

    def test_the_exit_code_is_explained(self):
        found = self.find("# exit code 0xC000007B\n")
        self.assertIn("c000007b", found[0]["title"])
        self.assertEqual(self.find("# exit code 0x00000000\n"), [])
        self.assertEqual(self.find(""), [])
        self.assertTrue(self.find("# env A=1\r\n\r\n# exit code 0xC0000139\r\n"))          # Windows line ends

    def test_a_crash_in_the_event_log(self):
        self.assertEqual(windiag.parse_events(EVENT)[0]["time"], WHEN)
        found = self.find(events=EVENT, since=WHEN - 60)
        self.assertEqual((found[0]["args"], found[0]["advice"]), (["nvwgf2umx.dll", "c0000005"], windiag.GPU))
        self.assertEqual(self.find(events=EVENT, since=WHEN + 60), [])                      # an older launch
        self.assertEqual(self.find(events=EVENT, exe=PureWindowsPath(r"E:\Other\Game.exe")), [])
        unnamed = EVENT.replace("Data Name='", "Data x='")                                  # older Windows
        self.assertEqual(windiag.parse_events(unnamed), windiag.parse_events(EVENT))

    def test_no_linux_advice_on_windows(self):
        for _rx, title, advice, _ in diag.PATTERNS:
            if title:
                use, text = windiag.rule_advice(title, advice)
                if use:
                    self.assertNotRegex(f"{title} {text}", r"[Pp]roton|[Ww]inetricks|Linux|DXVK")

    def test_the_logs_own_header_is_no_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe, log = Path(tmp) / "g" / "Crasher.exe", Path(tmp) / "logs" / "Crasher.log"
            exe.parent.mkdir()
            log.parent.mkdir()
            exe.write_bytes(b"MZ")
            log.write_text("# 2026-12-22 18:48:39  Crasher.exe\n# prefix Crasher\n\nFatal error: disk full\n"
                           "\n# exit code 0xC0000139\n", encoding="utf-8")
            with mock.patch.object(windiag, "read_events", return_value=""):
                result = diag.analyze(exe, exe.parent, game_log=log, windows=True)
        self.assertEqual([e["line"] for e in result["events"]], ["Fatal error: disk full"])
        self.assertFalse([e for e in result["errors"] if "Crasher" in str(e)])
        self.assertIn("c0000139", result["findings"][0]["title"])

    def test_what_a_game_prints_with_a_hash_is_still_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "logs" / "g.log"
            log.parent.mkdir()
            log.write_text("# 2026-12-22 18:48:39  g.exe\n# prefix Crash\n\n# A fatal error has been detected by the "
                           "Java Runtime Environment:\n#  SIGSEGV (0xb) at pc=0x1, pid=2\n", encoding="utf-8")
            result = diag.analyze(Path(tmp) / "g" / "g.exe", Path(tmp) / "p", game_log=log, windows=False)
        self.assertEqual(len(result["events"]), 1)
        self.assertRegex(result["events"][0]["line"], "SIGSEGV|fatal error")

    def test_only_the_games_own_logs_in_appdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, exe = Path(tmp) / "AppData", Path(tmp) / "Games" / "Moon Quest" / "Game.exe"
            paths = [data / p for p in (
                "Local/EpicGamesLauncher/Saved/Logs/EpicGamesLauncher.log", "Local/MoonQuest/Saved/Logs/MoonQuest.log",
                "LocalLow/Studio/Moon Quest/Player.log", "LocalLow/Studio/Sun/Player.log",
                "LocalLow/Other/Real Title/Player.log", "Roaming/Godot/app_userdata/Moon Quest/logs/godot.log",
                "Local/Game/x.log")]
            self.assertEqual(diag.own_logs(paths, data, exe), [paths[1], paths[2], paths[5]])
            info = exe.parent / "Game_Data" / "app.info"
            info.parent.mkdir(parents=True)
            info.write_text("Other\nReal Title", encoding="utf-8")
            self.assertIn(paths[4], diag.own_logs(paths, data, exe))
            shipping = Path(tmp) / "Games" / "x" / "Star" / "Binaries" / "Win64" / "Star-Win64-Shipping.exe"
            star = data / "Local/Star/Saved/Logs/Star.log"
            self.assertEqual(diag.own_logs([star, paths[0]], data, shipping), [star])

    def test_npms_cmd_file_is_not_used_for_ask_ai(self):
        import chira_opencode as oc
        with mock.patch.object(oc, "EXE_NAME", "opencode.exe"), mock.patch.object(oc.shutil, "which") as which:
            which.return_value = None
            oc.find()
        which.assert_called_once_with("opencode.exe")

    def test_launch_options_keep_no_folders(self):
        self.assertEqual(diag.names_only('"C:\\Users\\Ann Smith\\hook.exe" %command% -w', True), '"hook.exe" %command% -w')
        self.assertEqual(diag.names_only("/home/ann/tools/hook %command%", False), "hook %command%")

    def test_scan_without_grep_gives_the_same_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "a.log"
            log.write_bytes(b"one\r\nFatal error: x\r\nthree\nCrash!!!\n")
            self.assertEqual(diag._scan_events(log, 10), [(2, 5, "Fatal error: x"), (4, 27, "Crash!!!")])


class XInput(unittest.TestCase):

    def test_buttons_stick_and_repeat(self):
        state = gamepad.PadState()
        press = lambda before, now, x=0, y=0, t=0.0: gamepad.xinput_presses(state, before, now, x, y, t)  # noqa: E731
        self.assertEqual(press(0, 0x1000), ["a"])
        self.assertEqual(press(0x1000, 0x1000), [])
        self.assertEqual(press(0x1000, 0x4000), ["x"])
        self.assertEqual(press(0x4000, 0, y=32767), ["up"])
        self.assertEqual(press(0, 0, y=-32768), ["down"])
        self.assertEqual(state.tick(1.0), ["down"])


# save/save01.rpgsave
SEVEN_ZIP = ("N3q8ryccAASZCEfLZgAAAAAAAAAhAAAAAAAAAL7yL70BAAB4AAAAgTMHrg/N703sA5kb8+dGFeULDogrjM7dUkCe+BsYBO7C4QK/Uoms5gcs"
             "nvWETpKFn0LZDcygv2+MX/3YZxNGphuZRsDHD0vtWk5T29YUdFhkYk8QxqDMoFvDGpgAAAAXBgUBCWEABwsBAAEjAwEBBV0AEAAADICG"
             "CgE/Gkm2AAA=")
# セーブ/save01.rpgsave
JAPANESE_7Z = ("N3q8ryccAAQBPg3XbwAAAAAAAAAhAAAAAAAAAOP7T8MBAAB4AAAAgTMHrg/N703sA5kb8+dGFeULDogrjM7dUkCe+BsYBO7C4QK/UlB3h9z8"
             "LfhHPwm8KG513AMF0p3TEH+XT5WxqL5drht/t1gJr6QwwiDggdVhgsvNs3/5qv8GdvG5uIzH8cPHMtAAAAAXBgUBCWoABwsBAAEjAwEB"
             "BV0AEAAADICGCgHfszC9AAA=")


@unittest.skipUnless(WINDOWS, "calls Windows")
class OnWindows(unittest.TestCase):

    def test_start_see_and_stop_a_program(self):
        folder = Path(sys.executable).parent
        with tempfile.TemporaryDirectory() as tmp:
            proc = win.start([sys.executable, "-c", "import time; time.sleep(60)"], tmp, cwd=tmp)
            self.addCleanup(lambda: proc.poll() is None and proc.kill())
            time.sleep(1)
            run = win.running()
            mine = run.get(tmp, set())
            self.assertIn(proc.pid, mine)
            self.assertAlmostEqual(run.procs[proc.pid].created, time.time(), delta=20)
            self.assertIn(proc.pid, run.get(folder, set()) | mine)
            self.assertEqual(win.terminate(mine), set())
            proc.wait(10)
            until = time.monotonic() + 5         # its child (a venv's python starts one) ends a moment later on a busy PC
            while win.running().get(tmp, set()) and time.monotonic() < until:
                time.sleep(0.05)
            self.assertEqual(win.running().get(tmp, set()), set())

    def test_a_log_still_in_use_can_make_room_for_the_next(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, procs = Path(tmp) / "a.log", []
            for i in range(3):                       # the third finds both a.log and a.prev.log in use
                try:
                    if log.is_file():
                        log.replace(log.with_suffix(".prev.log"))
                except PermissionError:
                    self.assertEqual(i, 2)
                with win.open_log(log) as handle:
                    handle.write(f"run {i}\n")
                    handle.flush()
                    procs.append(win.start([sys.executable, "-c", "import time; time.sleep(60)"], tmp, stdout=handle))
            text = log.read_text(encoding="utf-8")
            for proc in procs:
                proc.kill()
                proc.wait(10)
            self.assertEqual(text, "run 2\n")

    def test_exit_code_of_a_program_that_cannot_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = win.start([sys.executable, "-c", "import os; os._exit(-1073741515)"], tmp)
            self.assertEqual(proc.wait(30) & 0xFFFFFFFF, 0xC0000135)

    def test_file_windows_give_backslashes(self):
        import chira_common as common
        with mock.patch.object(common._FileDialog, "getExistingDirectory", return_value="C:/Games/x"), \
                mock.patch.object(common._FileDialog, "getOpenFileName", return_value=("", "")):
            self.assertEqual(common.QFileDialog.getExistingDirectory(), "C:\\Games\\x")
            self.assertEqual(common.QFileDialog.getOpenFileName(), ("", ""))

    def test_looking_at_all_programs_is_quick(self):
        start = time.perf_counter()
        self.assertGreater(len(win.processes()), 20)
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_windows_own_programs_miss_nothing(self):
        for name in ("notepad.exe", "cmd.exe"):
            exe = win.system_folders(64)[0] / name
            self.assertEqual(win.missing_dlls(exe), ([], []), name)

    def test_event_log_and_system_facts_can_be_read(self):
        self.assertIsInstance(windiag.parse_events(windiag.read_events()), list)
        facts = "\n".join(windiag.system_facts())
        self.assertRegex(facts, r"RAM: [1-9]\d* GB")
        self.assertIn("GPU: ", facts)

    def test_merge_keeps_a_quoted_value_whole(self):
        self.assertEqual(core.merge_options('"X=a b" %command%', "Y=2 %command% -w"), 'X="a b" Y=2 %command% -w')

    def test_private_window_of_the_default_browser(self):
        import chira_common as common
        for exe, switch in (("firefox.exe", "--private-window"), ("chrome.exe", "--incognito"),
                            ("msedge.exe", "--inprivate"), ("browser.exe", "--incognito")):
            with mock.patch.object(win, "browser_exe", return_value=Path("C:/b") / exe), \
                    mock.patch.object(common.subprocess, "Popen") as popen, mock.patch.object(common, "track"), \
                    mock.patch.object(common, "PRIVATE_BROWSER", [True]):
                common.open_private("https://example.invalid/")
                self.assertEqual(popen.call_args[0][0], [str(Path("C:/b") / exe), switch, "https://example.invalid/"])

    def test_default_browser_and_documents(self):
        exe = win.browser_exe()
        self.assertTrue(exe is None or exe.is_file())
        self.assertTrue(win.documents().is_absolute())

    def unpack_with_tar(self, data, folder):
        import chira_saveinstall as si
        (folder / "s.7z").write_bytes(base64.b64decode(data))
        with mock.patch.object(win, "seven_zip", return_value=None), \
                mock.patch.object(si.shutil, "which", return_value=None):
            out = si.unpack(folder / "s.7z", folder / "out")
        return [p.name for p in out.rglob("*.rpgsave")]

    def test_7z_through_windows_own_tar(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.unpack_with_tar(SEVEN_ZIP, Path(tmp)), ["save01.rpgsave"])

    def test_tar_checks_the_unpacked_size_first(self):
        import chira_saveinstall as si
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(si, "MAX_UNPACKED", 0):
            with self.assertRaises(ValueError):
                self.unpack_with_tar(SEVEN_ZIP, Path(tmp))
            self.assertFalse(list(Path(tmp).rglob("*.rpgsave")))

    def test_names_windows_own_tar_cannot_read_ask_for_7zip(self):
        """tar.exe drops names outside the system's code page."""
        with tempfile.TemporaryDirectory() as tmp:
            try:
                self.assertEqual(self.unpack_with_tar(JAPANESE_7Z, Path(tmp)), ["save01.rpgsave"])
            except ValueError as error:
                self.assertIn("7-Zip", str(error))

    @unittest.skipUnless(win.seven_zip(), "needs 7-Zip")
    def test_japanese_names_through_7zip(self):
        import chira_saveinstall as si
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "s.7z").write_bytes(base64.b64decode(JAPANESE_7Z))
            out = si.unpack(Path(tmp) / "s.7z", Path(tmp) / "out")
            self.assertEqual([p.parent.name for p in out.rglob("*.rpgsave")], ["セーブ"])



class StopAsks(unittest.TestCase):
    """Stop asks first only when something other than the game would be closed too."""

    def asks(self, *names):
        from types import SimpleNamespace
        import chira_launch as launch
        game = Path("/games/Moon/Moon.exe")
        pids = dict(enumerate(names, 1))
        window = SimpleNamespace(game=game, prefix_users=lambda folder: [], check_running=lambda: None)
        with mock.patch.object(launch, "running_prefixes", lambda: {game.parent: set(pids)}), \
                mock.patch.object(launch, "process_name", pids.get), \
                mock.patch.object(type(launch.P), "locale_emulator", Path("/tools/LE/LEProc.exe")), \
                mock.patch.object(launch, "ask", side_effect=InterruptedError) as ask:
            try:
                launch.LaunchMixin.stop_windows_game(window)
            except (InterruptedError, AttributeError):      # asked, or went on to stop (nothing is there to stop)
                pass
        return ask.called

    def test_not_for_the_game_alone_or_with_its_locale_emulator(self):
        self.assertFalse(self.asks("Moon.exe"))
        self.assertFalse(self.asks("Moon.exe", "LEProc.exe"))

    def test_for_another_program_in_its_folder(self):
        self.assertTrue(self.asks("Moon.exe", "Editor.exe"))
        self.assertTrue(self.asks("Moon.exe", "LEProc.exe", "Editor.exe"))


class RunningMarker(unittest.TestCase):

    def test_the_installer_looks_for_chiras_mutex_in_every_login_session(self):
        root = Path(__file__).resolve().parent.parent
        made = re.findall(r'CreateMutexW\(None, False, r?"([^"]+)"\)', (root / "launcher.py").read_text(encoding="utf-8"))
        asked = re.findall(r"CheckForMutexes\('([^']+)'\)",
                           (root / "packaging/windows/chira.iss").read_text(encoding="utf-8"))
        self.assertEqual(made, ["Global\\ChiraLauncherRunning"])      # without Global: this login only
        self.assertEqual(set(asked), set(made))


if __name__ == "__main__":
    unittest.main()
