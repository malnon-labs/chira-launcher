"""The real Launcher window, offscreen, in a throwaway HOME with fake games and a fake Proton."""
import importlib.util
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from _env import HOME, ROOT, linux_only

# --- fake world: two games, one Proton, an old profile -------------------------------------------
GAMES = HOME / "Games" / "nov1"
GAME_A = GAMES / "Alpha" / "Alpha.exe"
GAME_B = GAMES / "Beta" / "Beta.exe"
for exe in (GAME_A, GAME_B):
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ" + b"\0" * 4000)
PROTON = HOME / ".local" / "share" / "Steam" / "compatibilitytools.d" / "GE-Proton11-11-x86_64"
(PROTON / "files" / "bin").mkdir(parents=True, exist_ok=True)
(PROTON / "proton").write_text("#!/bin/sh\n")
(PROTON / "proton").chmod(0o755)
(PROTON / "version").write_text("1 GE-Proton11-11\n")
from chira_settings import CONFIG_DIR as CONFIG  # noqa: E402
CONFIG.mkdir(parents=True, exist_ok=True)
PROFILES = CONFIG / "profiles-v2.json"


def write_profiles():
    PROFILES.write_text(json.dumps({
        "games": {str(GAME_A): {"runtime": "GE-Proton11-7-x86_64", "prefix": "shared", "launch_options": "",
                                "vr_mode": "off"},
                  str(GAME_B): {"runtime": "GE-Proton11-11-x86_64", "prefix": "auto", "launch_options": ""}},
        "ui": {"nsfw_sources": False, "last_game": str(GAME_A)}, "defaults": {}}))
    (CONFIG / "recent.json").write_text(json.dumps([str(GAME_A), str(GAME_B)]))
    (CONFIG / "library.json").unlink(missing_ok=True)
    (CONFIG / "history.json").unlink(missing_ok=True)


write_profiles()

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])
spec = importlib.util.spec_from_file_location("launcher_v2", ROOT / "launcher.py")
v2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)
v2.set_bridge(v2.Bridge())
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)     # answer every question "Yes"
v2.ask.answer = True                                                      # (chira_dialogs.ask: the same)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)


def fresh():
    v2.lib._backed_up.clear()
    v2.Launcher.startup_tasks = lambda self: None          # its delayed first-start steps would run in the middle of a later test
    w = v2.Launcher()
    w.auto_covers = lambda *a, **k: None            # no network
    return w



def close_leftover_windows():
    """Windows of earlier tests: every change of colours restyles them too, minutes when hundreds are left."""
    from PySide6.QtCore import QEvent
    old = [w for w in QApplication.topLevelWidgets() if w.parent() is None]
    for w in old:
        w.hide()
    app.processEvents()                      # what they still have waiting (delayed redraws) while they exist
    for w in old:
        w.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def png_bytes_for_test():
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QImage
    image, buffer = QImage(4, 4, QImage.Format_RGB32), QBuffer()
    image.fill(0xff3366)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())

class LauncherFlows(unittest.TestCase):

    def setUp(self):
        write_profiles()
        self.w = fresh()
        self.load_index = v2.savepaths.load_index
        v2.savepaths.load_index = lambda *a, **k: None      # no 18 MB manifest download in tests
        # The save window starts a worker thread by itself; the tests run its steps by hand, and two at
        # once race for the same fields (that failed about every second run).
        patch = mock.patch.object(v2.SaveInstallDialog, "start", lambda *a: None)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        v2.savepaths.load_index = self.load_index
        self.w.close()
        self.w.deleteLater()

    def test_startup_migrations(self):
        profiles = json.loads(PROFILES.read_text())
        self.assertEqual(profiles["games"][str(GAME_A)]["vr_mode"], "session")    # old "off" kept its meaning
        self.assertIn(str(GAME_A), self.w.library.games)
        self.assertIn(str(GAME_B), self.w.library.games)

    @linux_only
    def test_missing_runtime_not_saved_silently(self):
        self.assertEqual(self.w.game, GAME_A)
        self.assertEqual(self.w.runtime_missing[1], "GE-Proton11-7-x86_64")
        self.assertEqual(self.w.runtime_combo.currentData(), "GE-Proton11-11-x86_64")
        self.w.save_profile()
        saved = json.loads(PROFILES.read_text())["games"][str(GAME_A)]["runtime"]
        self.assertEqual(saved, "GE-Proton11-7-x86_64")

    def test_removed_game_stays_removed(self):
        entry = self.w.library.get(GAME_B)
        self.w.remove_entries([entry], ask=False)
        self.w.close()
        self.w = fresh()                                   # restart
        self.assertNotIn(str(GAME_B), self.w.library.games)
        self.w.undo_action.setEnabled(False)

    def test_paste_image_does_not_crash(self):
        from PySide6.QtGui import QImage, QColor
        import chira_dialogs
        image = QImage(40, 30, QImage.Format_RGB32)
        image.fill(QColor("red"))
        for _ in range(20):                                # the old temporary-QByteArray buffer aborted here
            data = chira_dialogs.png_bytes(image)
            self.assertTrue(data.startswith(b"\x89PNG"))
        self.assertEqual(chira_dialogs.png_bytes(QImage()), b"")

    def test_delete_files_never_takes_a_folder_outside_the_games_folders(self):
        v2.P.data["games_dirs"] = [str(HOME / "Games")]
        self.addCleanup(v2.P.data.__setitem__, "games_dirs", [])
        for name in ("Downloads", "Desktop", "usb-stick", "Elsewhere/SomeGame"):
            exe = HOME / name / "Loose.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"MZ")
            with self.subTest(name):
                folder, reason = self.w.deletable_folder({"path": str(exe), "name": "Loose", "group": ""})
                self.assertIsNone(folder)
                self.assertIn("by hand", reason)

    def test_delete_files_refuses_user_folders_and_drive_roots_inside_a_games_folder(self):
        import chira_ui_library
        v2.P.data["games_dirs"] = [str(HOME)]            # even with the whole home as a games folder
        self.addCleanup(v2.P.data.__setitem__, "games_dirs", [])
        exe = HOME / "Downloads" / "Loose.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"MZ")
        entry = {"path": str(exe), "name": "Loose", "group": ""}
        self.assertIsNone(self.w.deletable_folder(entry)[0])
        stick = HOME / "stick"
        (stick / "x").mkdir(parents=True, exist_ok=True)
        (stick / "Loose.exe").write_bytes(b"MZ")
        real = chira_ui_library.os.path.ismount
        chira_ui_library.os.path.ismount = lambda p: Path(p) == stick.resolve() or real(p)
        self.addCleanup(setattr, chira_ui_library.os.path, "ismount", real)
        self.assertIsNone(self.w.deletable_folder({"path": str(stick / "Loose.exe"), "name": "L", "group": ""})[0])

    def test_delete_files_never_takes_a_folder_that_holds_other_games(self):
        """A loose exe in a category or dated folder: the folder is not that game's, also when the other
        games in it are not in the library."""
        import shutil
        top, second = HOME / "G1", HOME / "G2"
        v2.P.data["games_dirs"] = [str(top), str(second)]
        self.addCleanup(v2.P.data.__setitem__, "games_dirs", [])
        self.addCleanup(shutil.rmtree, top, True)
        self.addCleanup(shutil.rmtree, second, True)

        def exe(path, data=b"MZ"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return path

        def check(path):
            return self.w.deletable_folder({"path": str(path), "name": "x", "group": v2.lib.group_of(path)})[0]
        loose = exe(top / "RPG" / "loose.exe")
        exe(top / "RPG" / "OtherGame" / "Game.exe")
        self.assertIsNone(check(loose))
        for folder in (top / "nov7", second / "nov7"):          # a dated folder, also with nothing else in it
            self.assertIsNone(check(exe(folder / "loose.exe")), folder)
        # a loose exe of a known engine (any .NET program) next to a game nothing is known about
        from test_engines import pe
        loose = exe(top / "Mixed" / "loose.exe", pe(cli=True))
        exe(top / "Mixed" / "Unknown Game" / "Game.exe")
        self.assertIsNone(check(loose))
        # a Ren'Py or Unity game keeps programs in its own subfolders and is still one game
        renpy = exe(top / "Novel" / "Novel.exe")
        exe(top / "Novel" / "lib" / "py3-windows-x86_64" / "python.exe")
        (top / "Novel" / "renpy").mkdir()
        self.assertEqual(check(renpy), (top / "Novel").resolve())
        unity = exe(top / "Unity" / "Unity.exe")
        exe(top / "Unity" / "Unity_Data" / "StreamingAssets" / "ffmpeg.exe")
        self.assertEqual(check(unity), (top / "Unity").resolve())
        # two games two folders down: the folder above them is neither game's
        for pack in (top / "RPG2" / "Series", top / "nov8" / "Pack"):
            a = exe(pack / "GameA" / "a.exe")
            exe(pack / "GameB" / "b.exe")
            self.assertIsNone(check(a), pack)
        # a neighbour buried deeper, and an Unreal neighbour without a program at its top
        for n, buried in enumerate(("Title/v1/Windows/Game/g.exe", "Other/Other/Binaries/Win64/Other-Win64-Shipping.exe")):
            loose = exe(top / f"Deep{n}" / "loose.exe")
            exe(top / f"Deep{n}" / buried)
            self.assertIsNone(check(loose), buried)
        # a neighbour that keeps its program in its own bin folder
        a = exe(top / "RPG3" / "Pack" / "GameA" / "a.exe")
        exe(top / "RPG3" / "Pack" / "GameB" / "bin" / "b.exe")
        self.assertIsNone(check(a))
        # an Unreal game inside a wrapper folder is one game
        proj = exe(top / "nov10" / "U3" / "WindowsNoEditor" / "Proj.exe")
        (proj.parent / "Engine").mkdir()
        exe(proj.parent / "Proj" / "Binaries" / "Win64" / "Proj-Win64-Shipping.exe")
        self.assertEqual(check(proj), (top / "nov10" / "U3").resolve())
        # one game whose exe sits further down, in a dated folder
        deep = exe(top / "nov9" / "Solo" / "Windows" / "Solo.exe")
        self.assertEqual(check(deep), (top / "nov9" / "Solo").resolve())
        # a game with its own programs in subfolders is still one game
        unreal = exe(top / "Shooter" / "Shooter.exe")
        exe(top / "Shooter" / "Engine" / "Binaries" / "Win64" / "CrashReportClient.exe")
        exe(top / "Shooter" / "Shooter" / "Binaries" / "Win64" / "Shooter-Win64-Shipping.exe")
        self.assertEqual(check(unreal), (top / "Shooter").resolve())
        plain = exe(top / "Plain" / "Plain.exe")
        exe(top / "Plain" / "redist" / "vcredist.exe")
        self.assertEqual(check(plain), (top / "Plain").resolve())

    def test_delete_files_of_an_unreadable_game_does_not_crash(self):
        """Python 3.12: is_dir() raises under a folder without permission."""
        v2.P.data["games_dirs"] = [str(HOME / "Games")]
        self.addCleanup(v2.P.data.__setitem__, "games_dirs", [])
        real = Path.is_dir

        def is_dir(path):
            if path.name == "Beta":
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)
        with mock.patch.object(Path, "is_dir", is_dir):
            self.w.deletable_folder(self.w.library.get(GAME_B))
            self.w.fill_folder_dates([{"path": str(GAME_B), "name": "B", "group": "nov1"}])

    def test_delete_files_only_takes_the_game_folder(self):
        import chira_ui_library
        v2.P.data["games_dirs"] = [str(HOME / "Games")]
        self.addCleanup(v2.P.data.__setitem__, "games_dirs", [])
        entry_b = self.w.library.get(GAME_B)
        self.assertEqual(self.w.deletable_folder(entry_b)[0], GAME_B.parent.resolve())
        loose = {"path": str(GAMES / "Loose.exe"), "name": "Loose", "group": "nov1"}
        (GAMES / "Loose.exe").write_bytes(b"MZ")
        try:
            folder, reason = self.w.deletable_folder(loose)    # its folder also holds Alpha and Beta
            self.assertIsNone(folder)
            self.assertTrue(reason)
        finally:
            (GAMES / "Loose.exe").unlink()
        trashed = []
        real = chira_ui_library.QFile

        class FakeFile:
            @staticmethod
            def moveToTrash(path):
                trashed.append(path)
                return True
        chira_ui_library.QFile = FakeFile
        try:
            self.w.remove_entries([entry_b], ask=False)
            self.w.delete_game_files([entry_b])
        finally:
            chira_ui_library.QFile = real
        self.assertEqual(trashed, [str(GAME_B.parent.resolve())])

    @linux_only
    def test_only_web_addresses_reach_the_browser(self):
        """Links come from web sites: one like "--utility-cmd-prefix=…" would be read as a browser switch."""
        import chira_common
        from unittest import mock
        with mock.patch.object(chira_common.subprocess, "Popen") as popen, \
                mock.patch.object(chira_common.subprocess, "run") as run, \
                mock.patch.object(chira_common, "open_path") as plain, \
                mock.patch.object(chira_common.shutil, "which", lambda name: "/usr/bin/" + name), \
                mock.patch.object(chira_common, "track"):
            run.return_value.stdout = "chromium-browser.desktop\n"
            for private in (True, False):
                with mock.patch.object(chira_common, "PRIVATE_BROWSER", [private]):
                    for bad in ("--utility-cmd-prefix=touch", "-x", "file:///etc/passwd", "/etc/passwd", "", None):
                        chira_common.open_private(bad)
            popen.assert_not_called()
            plain.assert_not_called()
            with mock.patch.object(chira_common, "PRIVATE_BROWSER", [True]):
                chira_common.open_private("HTTPS://example.org/a b")
            self.assertEqual(popen.call_args[0][0][1:], ["--incognito", "HTTPS://example.org/a b"])

    def test_one_game_without_permission_does_not_stop_the_others(self):
        """Python 3.12: Path.is_file() raises for an exe in a folder that lost its x bit."""
        from unittest import mock
        real = Path.is_file

        def is_file(path):
            if path == GAME_B:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)
        found = []
        self.w.run_busy = lambda text, work, done: (found.append(work()), done(found[-1]))
        with mock.patch.object(Path, "is_file", is_file):
            self.w.close()
            self.w = fresh()                                    # starts, and lists the library
            self.w.run_busy = lambda text, work, done: (found.append(work()), done(found[-1]))
            self.w.redetect_engines()
        self.assertIn(str(GAME_A), found[-1])

    def test_a_damaged_settings_file_does_not_stop_the_start(self):
        for broken in ({"ui": None}, {"ui": []}, {"ui": {"theme": []}}, {"ui": {"theme": None}},
                       {"ui": {"theme": {"bg_blur": "8", "font_size": None}}}, {"defaults": []}):
            with self.subTest(broken):
                self.w.close()
                PROFILES.write_text(json.dumps({"games": {}, **broken}))
                self.w = fresh()
                self.assertIsInstance(self.w.profiles["defaults"], dict)
                self.assertEqual(self.w.theme_cfg["bg_blur"], v2.THEME_DEFAULTS["bg_blur"])
                self.w.grab()                               # a wrong type used to raise in paintEvent

    @linux_only
    def test_ai_folder_is_private_without_a_runtime_dir(self):
        """/tmp/chira-<uid> could be made first by another user of the machine, with their own opencode.json."""
        import os
        import stat
        import chira_common
        from unittest import mock
        with mock.patch.dict(os.environ), mock.patch.object(chira_common, "_ai_tmp", []):
            os.environ.pop("XDG_RUNTIME_DIR", None)
            folder = chira_common.prepare_ai_dir()
            info = folder.stat()
            self.assertEqual(stat.S_IMODE(info.st_mode), 0o700)
            self.assertEqual(info.st_uid, os.getuid())
            self.assertNotIn(f"chira-{os.getuid()}", folder.parts)
            self.assertNotIn(HOME, folder.parents)
            self.assertEqual(chira_common.prepare_ai_dir(), folder)           # one per run
            self.assertEqual(chira_common.ai_env()["PWD"], str(folder))
            os.environ["XDG_RUNTIME_DIR"] = str(folder)
            self.assertEqual(chira_common.ai_dir(), folder / "chira-ai")

    def test_screenshot_viewers_are_freed_when_closed(self):
        from PySide6.QtCore import QEvent
        import chira_dialogs
        with mock.patch.object(chira_dialogs.ScreenshotViewer, "exec", lambda viewer: viewer.accept()):
            for _ in range(3):
                self.w.show_screenshot("nothing.png")
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertEqual(self.w.findChildren(chira_dialogs.ScreenshotViewer), [])

    def test_preset_themes_are_readable(self):
        """Every preset: text 7:1 on window and panel, accent 3:1 on window and panel, selection text 4.5:1."""
        def lum(h):
            c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

        def ratio(a, b):
            x, y = sorted((lum(a), lum(b)), reverse=True)
            return (x + 0.05) / (y + 0.05)

        self.assertEqual(v2.theme.preset_theme("system")["colors_enabled"], False)
        self.assertEqual(v2.theme.preset_theme("nope")["colors_enabled"], False)
        for p in v2.theme.THEME_PRESETS[1:]:
            c = p["colors"]
            with self.subTest(p["id"]):
                for bg in ("window", "panel"):
                    self.assertGreaterEqual(ratio(c["text"], c[bg]), 7, "text on " + bg)
                    self.assertGreaterEqual(ratio(c["accent"], c[bg]), 3, "accent on " + bg)
                self.assertGreaterEqual(ratio(v2.theme._readable_on(c["accent"]), c["accent"]), 4.5)

    def test_preset_applies_minor_colours(self):
        self.w.apply_theme({**self.w.theme_cfg, **v2.theme.preset_theme("midnight")})
        t = v2.theme.tokens()
        self.assertEqual(t["surface_window"].lower(),
                         v2.theme.preset_theme("midnight")["color_window"].lower())
        preset = v2.theme.preset_theme("midnight")
        self.assertEqual(t["surface_card"].lower(), preset["color_panel"].lower())
        self.assertEqual(t["border_subtle"].lower(), preset["color_border"].lower())
        self.assertEqual(t["accent"].lower(), "#7db8f0")
        self.assertEqual(v2.QApplication.palette().highlight().color().name(), "#7db8f0")
        self.w.apply_theme({**self.w.theme_cfg, **v2.theme.preset_theme("system")})
        self.assertEqual(v2.theme.OVERRIDES, {})

    def test_wizard_look_page(self):
        wiz = v2.SetupWizard(self.w, {})
        self.assertEqual(wiz.look_id(), "cherry")                # first run: Cherry is preselected
        self.assertEqual(wiz.values()["look"], "cherry")
        self.assertEqual(v2.theme.OVERRIDES.get("window", "").lower(),
                         v2.theme.preset_theme("cherry")["color_window"].lower())     # live preview
        wiz.reject()
        self.assertEqual(v2.theme.OVERRIDES, {})                  # closed: the old look is back
        wiz.deleteLater()

    def test_library_follows_the_game_dropdown(self):
        self.w.select_game(GAME_A)
        combo = self.w.game_combo
        combo.setCurrentIndex(combo.findData(str(GAME_B)))      # what a wheel turn on the dropdown does
        self.assertEqual(self.w.game, GAME_B)
        current = self.w.library_list.currentItem()
        self.assertEqual(current.data(v2.Qt.UserRole), str(GAME_B))
        self.assertEqual([i.data(v2.Qt.UserRole) for i in self.w.library_list.selectedItems()], [str(GAME_B)])

    def test_notes_do_not_bring_back_a_removed_game(self):
        self.w.select_game(GAME_B)
        self.w.notes_edit.setPlainText("my notes")           # not saved yet (700 ms timer)
        self.w.remove_entries([self.w.library.get(GAME_B)], ask=False)
        self.w.select_game(GAME_A)
        self.assertNotIn(str(GAME_B), self.w.library.games)

    def test_removing_current_game_moves_selection(self):
        self.w.select_game(GAME_B)
        self.w.remove_entries([self.w.library.get(GAME_B)], ask=False)
        self.assertNotEqual(self.w.game, GAME_B)

    def history_names(self):
        page = self.w.history_page
        page.refresh()
        return {e["path"]: bool(e.get("removed")) for e in page.model.entries}

    def test_history_tab_keeps_removed_games(self):
        self.w.library.get(GAME_A).update(play_count=1, play_seconds=60, last_played=5.0)
        self.w.library.get(GAME_B).update(play_count=2, play_seconds=120, last_played=9.0, rating=4)
        self.w.remove_entries([self.w.library.get(GAME_B)], ask=False)
        self.assertEqual(self.history_names(), {str(GAME_A): False, str(GAME_B): True})
        self.assertIn("2 games", self.w.history_page.total.text())

    def test_typed_notes_go_to_history_with_the_removed_game(self):
        self.w.select_game(GAME_B)
        self.w.notes_edit.setPlainText("finished the second route")     # not saved yet (700 ms timer)
        self.w.remove_entries([self.w.library.get(GAME_B)], ask=False)
        self.assertEqual(self.w.library.history[str(GAME_B)]["notes"], "finished the second route")

    def test_remove_from_history_selected_rows(self):
        self.w.library.get(GAME_A).update(play_count=1, play_seconds=60, last_played=5.0, rating=2)
        self.w.remove_entries([self.w.library.get(GAME_B)], ask=False)
        page = self.w.history_page
        page.refresh()
        self.assertFalse(page.remove_button.isEnabled())
        page.table.selectAll()
        page.remove_selected()
        self.assertEqual(self.history_names(), {})
        self.assertEqual(self.w.library.history, {})
        self.assertEqual(self.w.library.get(GAME_A)["rating"], 2)             # still in the library
        self.assertNotIn("play_seconds", self.w.library.get(GAME_A))

    def test_history_can_be_kept_when_asked_to_clear(self):
        self.w.library.get(GAME_A).update(play_count=1, play_seconds=60)
        v2.ask.answer = False
        self.addCleanup(setattr, v2.ask, "answer", True)
        self.w.history_page.refresh()
        self.w.history_page.clear_all()
        self.assertEqual(self.w.library.get(GAME_A)["play_seconds"], 60)

    def test_double_click_in_history_opens_a_library_game(self):
        self.w.library.get(GAME_B).update(play_count=1, play_seconds=60)
        page = self.w.history_page
        page.refresh()
        page.table.doubleClicked.emit(page.proxy.index(0, 0))
        self.assertEqual(self.w.game, GAME_B)

    def test_history_keeps_the_selection_when_the_library_refreshes(self):
        self.w.library.get(GAME_A).update(play_count=1, play_seconds=60)
        self.w.library.get(GAME_B).update(play_count=1, play_seconds=30)
        page = self.w.history_page
        page.refresh()
        page.table.selectRow(1)
        chosen = page.selected_paths()
        self.w.library.get(GAME_A)["play_seconds"] = 90            # a game running meanwhile
        page.refresh()
        self.assertEqual(page.selected_paths(), chosen)

    def test_play_report_opens_on_the_current_week(self):
        report = self.w.history_page.report
        report.anchor = v2.datetime(2020, 1, 1)
        self.w.play_report()
        self.assertEqual(report.anchor.date(), v2.datetime.now().date())

    def test_play_report_menu_opens_the_history_tab(self):
        self.w.play_report()
        self.assertIs(self.w.tabs.currentWidget(), self.w.history_page)
        self.assertEqual(self.w.history_page.stack.currentIndex(), 1)

    def shown(self, query):
        self.w.search_edit.setText(query)
        items = [self.w.library_list.item(i) for i in range(self.w.library_list.count())]
        return {i.data(v2.Qt.UserRole) for i in items if i.data(v2.Qt.UserRole)}

    def test_search_knows_other_names_and_forgives_typos(self):
        self.w.library.get(GAME_B).update(name_original="ほしぞらきっさ", keywords=["cosy"])
        for query in ("ほしぞら", "hoshizora", "cosy", "betta"):
            self.assertEqual(self.shown(query), {str(GAME_B)}, query)

    def ai_words_run(self, answer):
        """ai_words() with a faked helper that answers at once. Returns what it was asked."""
        import chira_ui_library as ui
        asked = []

        def helper(opencode, model, titles):
            asked.append(titles)
            return answer(titles)

        class Now:
            """The helper thread and the next batch's timer, both at once: processing Qt events here would
            also run the start-up timers of earlier test windows (the modal setup wizard)."""
            def run(self, work, done):
                try:
                    done(work())
                except Exception as error:
                    done(error)

            @staticmethod
            def singleShot(_ms, call):
                call()
        with mock.patch.object(ui.ocsetup, "find", return_value="opencode"), \
                mock.patch.object(ui, "ai_search_words", helper), mock.patch.object(ui, "bridge", lambda: Now()), \
                mock.patch.object(ui, "QTimer", Now):
            self.w.ai_words()
        return asked

    def test_ai_search_words_are_off_until_switched_on(self):
        self.assertFalse(self.w.ai_words_cb.isChecked())
        self.assertEqual(self.ai_words_run(lambda titles: {}), [])

    def test_ai_search_words_are_saved_once(self):
        self.w.profiles.setdefault("ui", {})["ai_words"] = True
        asked = self.ai_words_run(lambda titles: {"1": ["cosy"], "2": []})
        self.assertEqual([t["titles"] for t in asked[0]], [["Alpha"], ["Beta"]])
        self.assertEqual(len(asked), 1)                      # nothing left to ask about
        self.assertEqual(self.w.library.get(GAME_A)["keywords"], ["cosy"])
        self.assertEqual(self.w.library.get(GAME_B)["keywords"], [])
        self.assertEqual(self.ai_words_run(lambda titles: {}), [])

    def test_an_answer_with_none_of_the_games_marks_nothing(self):
        self.w.profiles.setdefault("ui", {})["ai_words"] = True
        self.assertEqual(len(self.ai_words_run(lambda titles: {})), 1)      # and no endless asking
        self.assertNotIn("keywords", self.w.library.get(GAME_A))

    def test_a_renamed_game_gets_new_search_words(self):
        self.w.profiles.setdefault("ui", {})["ai_words"] = True
        both = lambda titles: {str(t["id"]): ["old"] for t in titles}
        self.ai_words_run(both)
        self.w.library.get(GAME_A)["name"] = "Alpha Centauri"
        asked = self.ai_words_run(lambda titles: {"1": ["space"]})
        self.assertEqual([t["titles"] for t in asked[0]], [["Alpha Centauri"]])
        self.assertEqual(self.w.library.get(GAME_A)["keywords"], ["space"])

    def test_search_words_wait_for_the_name_lookup(self):
        self.w.profiles.setdefault("ui", {})["ai_words"] = True
        self.w.cover_job = True
        self.addCleanup(setattr, self.w, "cover_job", False)
        self.assertEqual(self.ai_words_run(lambda titles: {}), [])

    def test_search_words_still_run_after_a_failed_name_translation(self):
        import chira_ui_library as ui
        later = []
        self.w.library.get(GAME_A).update(site_name="Arufa", site_name_romaji=True)

        class Now:
            def run(self, work, done):
                done(RuntimeError("free limit"))

            @staticmethod
            def singleShot(_ms, call):
                later.append(call.__name__)
        with mock.patch.object(ui.ocsetup, "find", return_value="opencode"), \
                mock.patch.object(ui, "bridge", lambda: Now()), mock.patch.object(ui, "QTimer", Now):
            self.w.ai_names()
        self.assertIn("ai_words", later)

    def test_a_hidden_game_does_not_switch_typo_tolerance_off(self):
        self.w.library.get(GAME_A).update(hidden=True, keywords=["betta"])
        self.assertEqual(self.shown("betta"), {str(GAME_B)})

    def test_a_failed_ai_run_is_tried_again_later(self):
        self.w.profiles.setdefault("ui", {})["ai_words"] = True

        def fail(titles):
            raise RuntimeError("Free usage limit reached")
        self.assertEqual(len(self.ai_words_run(fail)), 1)
        self.assertNotIn("keywords", self.w.library.get(GAME_A))
        self.assertFalse(self.w.ai_names_busy)

    def test_covers_are_decoded_only_for_what_is_painted(self):
        for i in range(300):
            self.w.library.add(GAMES / f"Many{i:03}" / "x.exe", save=False)
        self.w.tabs.setCurrentWidget(self.w.library_page)
        for view in ("list", "cards"):
            next(b for b in self.w.view_group.buttons() if b.property("view") == view).setChecked(True)
            self.w.icons.clear()
            self.w.refresh_library()
            self.assertEqual(len(self.w.icons), 0, view)
            self.w.library_list.grab()
            self.assertTrue(0 < len(self.w.icons) < 80, (view, len(self.w.icons)))

    def test_painting_a_cover_again_does_not_read_the_disk(self):
        entry = self.w.library.get(GAME_A)
        v2.lib.atomic_write(v2.lib.cover_path(entry["path"]), png_bytes_for_test())
        self.addCleanup(v2.lib.cover_path(entry["path"]).unlink, missing_ok=True)
        self.w.tabs.setCurrentWidget(self.w.library_page)
        self.w.refresh_library()
        self.w.library_list.grab()
        with mock.patch.object(self.w.library, "cover", side_effect=AssertionError("disk read while painting")):
            self.w.library_list.grab()

    def test_undo_restores_everything(self):
        entry = self.w.library.get(GAME_B)
        entry.update(rating=4, notes="n", play_seconds=100)
        self.w.remove_entries([entry], ask=False)
        self.w.undo_remove()
        back = self.w.library.get(GAME_B)
        self.assertEqual((back["rating"], back["notes"], back["play_seconds"]), (4, "n", 100))
        self.assertEqual(self.w.library.history, {})
        self.assertNotIn(str(GAME_B), self.w.library.removed)

    def test_undo_after_restart(self):
        entry = self.w.library.get(GAME_B)
        entry["rating"] = 3
        self.w.remove_entries([entry], ask=False)
        self.w.close()
        self.w = fresh()
        self.assertTrue(self.w.undo_action.isEnabled())
        self.w.undo_remove()
        self.assertEqual(self.w.library.get(GAME_B)["rating"], 3)
        self.assertFalse(self.w.undo_action.isEnabled())

    @linux_only
    def test_relink_keeps_prefix_and_settings(self):
        self.w.select_game(GAME_B)
        old_prefix = v2.dedicated_prefix(GAME_B)
        old_prefix.mkdir(parents=True, exist_ok=True)
        moved = HOME / "Games" / "FAVS" / "Beta" / "Beta.exe"
        moved.parent.mkdir(parents=True, exist_ok=True)
        moved.write_bytes(GAME_B.read_bytes())
        entry = self.w.library.get(GAME_B)
        entry["rating"] = 5
        self.assertTrue(self.w.relink_entry(entry, moved))
        self.w.select_game(moved)
        self.assertEqual(self.w.library.get(moved)["rating"], 5)
        self.assertEqual(self.w.effective_prefix(moved)[0], old_prefix)
        self.assertEqual(self.w.runtime_combo.currentData(), "GE-Proton11-11-x86_64")

    @linux_only
    def test_relink_replaces_a_leftover_profile_at_the_new_place(self):
        old_prefix = v2.dedicated_prefix(GAME_B)
        old_prefix.mkdir(parents=True, exist_ok=True)
        moved = HOME / "Games" / "FAVS2" / "Beta" / "Beta.exe"
        moved.parent.mkdir(parents=True, exist_ok=True)
        moved.write_bytes(GAME_B.read_bytes())
        self.w.profiles["games"][str(moved)] = {**self.w.profiles["games"][str(GAME_B)], "launch_options": "STALE=1"}
        self.assertTrue(self.w.relink_entry(self.w.library.get(GAME_B), moved))
        self.assertEqual(self.w.profiles["games"][str(moved)]["launch_options"], "")
        self.w.select_game(moved)
        self.assertEqual(self.w.effective_prefix(moved)[0], old_prefix)

    def test_new_translation_language_restarts_the_running_fetch(self):
        self.w.cover_job, self.w.cover_restart = True, False
        self.w.cover_cancel = mock.Mock(**{"is_set.return_value": False})
        self.addCleanup(setattr, self.w, "cover_job", False)
        self.addCleanup(setattr, v2.covers, "LANGUAGE", v2.covers.LANGUAGE)
        self.w.translate_combo.setCurrentIndex(self.w.translate_combo.findData("de"))
        self.assertTrue(self.w.cover_cancel.set.called)
        self.assertTrue(self.w.cover_restart)

    def test_stop_is_not_undone_by_a_language_change(self):
        import threading
        self.w.cover_job, self.w.cover_restart, self.w.cover_cancel = True, False, threading.Event()
        self.addCleanup(setattr, self.w, "cover_job", False)
        self.addCleanup(setattr, v2.covers, "LANGUAGE", v2.covers.LANGUAGE)
        self.w.translate_combo.setCurrentIndex(self.w.translate_combo.findData("de"))
        self.w.stop_covers()                                  # pressed while the fetch is winding down
        self.assertFalse(self.w.cover_restart)
        self.w.translate_combo.setCurrentIndex(self.w.translate_combo.findData("fr"))
        self.assertFalse(self.w.cover_restart)

    def test_moved_game_found_by_scan_name(self):
        self.assertTrue(self.w.same_game("/x/FAVS/Beta/Beta.exe", str(GAME_B)))
        self.assertFalse(self.w.same_game("/x/FAVS/Other/Beta.exe", str(GAME_B)))

    @linux_only
    def test_prefix_guard_refuses_older_runtime_when_answer_no(self):
        prefix = HOME / "pfx-test"
        prefix.mkdir(exist_ok=True)
        (prefix / "version").write_text("GE-Proton11-12")       # newer than the installed 11-11
        try:
            v2.ask.answer = False
            self.assertFalse(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))
            v2.ask.answer = True
            self.assertTrue(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))
            v2.ask.answer = False
            self.assertTrue(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))   # asked once per session
        finally:
            v2.ask.answer = True

    def test_click_only_selects_double_click_opens_page(self):
        self.w.select_game(GAME_A)
        self.w.refresh_library()
        self.w.tabs.setCurrentWidget(self.w.library_page)
        view = self.w.library_list
        item = next(view.item(i) for i in range(view.count()) if view.item(i).data(v2.Qt.UserRole) == str(GAME_B))
        self.w.library_clicked(item)
        self.assertIs(self.w.tabs.currentWidget(), self.w.library_page)
        self.assertEqual(self.w.game, GAME_B)
        self.w.library_double_clicked(item)
        self.assertIs(self.w.tabs.currentWidget(), self.w.game_page)
        self.w.back_to_library()

    def test_launch_with_tool_starts_tool_then_game(self):
        calls = []
        w = self.w
        w.profiles["ui"]["tools"] = [{"name": "MTool", "path": str(GAME_A), "args": "", "prefix": "game", "delay": 0}]
        w.run_tool = lambda i, cfg=None: calls.append(("tool", i)) or True
        w.launch_game = lambda: calls.append(("game", str(w.game)))
        real = v2.QTimer.singleShot
        v2.QTimer.singleShot = staticmethod(lambda ms, fn: fn())     # no event loop: it would start the wizard
        try:
            w.launch_with_tool(0, GAME_B)
        finally:
            v2.QTimer.singleShot = real
        self.assertEqual(calls, [("tool", 0), ("game", str(GAME_B))])

    def test_save_install_dialog_installs_and_undoes(self):
        import tempfile, zipfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "g" / "Game.exe"
        (tmp / "g" / "www" / "save").mkdir(parents=True)
        game.write_bytes(b"MZ")
        z = tmp / "s.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("file1.rpgsave", "x")
        dialog = v2.SaveInstallDialog(self.w, {"name": "G", "path": str(game)}, ("file", str(z)))
        dialog.prepared(dialog.prepare("file", str(z)))      # synchronously: an event loop would start the wizard
        self.assertEqual(len(dialog.files), 1)
        self.assertTrue(dialog.go.isEnabled())
        dialog.do_install()
        self.assertTrue((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
        dialog.do_undo()
        self.assertFalse((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
        dialog.close()

    def test_save_for_a_game_never_launched_waits_for_the_prefix(self):
        """A Unity game with no prefix yet: its LocalLow folder is listed, but installing waits for the first launch."""
        import tempfile, zipfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "g" / "Viking.exe"
        (tmp / "g" / "Viking_Data").mkdir(parents=True)
        (tmp / "g" / "Viking_Data" / "app.info").write_text("IronGate\nViking\n")
        game.write_bytes(b"MZ")
        z = tmp / "s.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("Viking/characters_local/me.fch", "x")
        appdata = tmp / "prefix" / "pfx" / "drive_c" / "users" / "steamuser" / "AppData"     # not made yet
        dialog = v2.SaveInstallDialog(self.w, {"name": "Viking", "path": str(game)}, ("file", str(z)), appdata)
        dialog.prepared(dialog.prepare("file", str(z)))
        self.assertEqual(Path(dialog.target.currentData()), appdata / "LocalLow" / "IronGate" / "Viking")
        self.assertFalse(dialog.go.isEnabled())
        self.assertIn("first launch", dialog.status.text())
        self.assertNotIn("engine keeps saves", dialog.target.itemText(0))
        (appdata.parent).mkdir(parents=True)                 # the first launch made the prefix
        dialog.show_plan()
        self.assertTrue(dialog.go.isEnabled())
        dialog.do_install()
        self.assertTrue((appdata / "LocalLow/IronGate/Viking/characters_local/me.fch").is_file())
        dialog.close()

    def test_get_this_save_installs_by_itself_when_not_asking(self):
        import tempfile, zipfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "g" / "Game.exe"
        (tmp / "g" / "www" / "save").mkdir(parents=True)
        game.write_bytes(b"MZ")
        z = tmp / "save1.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("file1.rpgsave", "x")
        ui = {"save_install_ask": False}
        entry = {"name": "G", "path": str(game), "engine": "RPG Maker MV · x64"}
        dialog = v2.SaveInstallDialog(self.w, entry, ("file", str(z)), auto=True, ui=ui)
        dialog.prepared(dialog.prepare("file", str(z)))
        self.assertTrue((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
        self.assertIn("Installed 1 save file", dialog.status.text())
        self.assertTrue(dialog.undo_button.isEnabled())
        self.assertTrue(dialog.go.isHidden())                       # nothing left to install
        dialog.do_undo()
        self.assertFalse(dialog.go.isHidden())                      # now there is
        self.assertTrue(dialog.go.isEnabled())
        self.assertFalse((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
        dialog.close()

    def test_get_saves_for_all_games_installs_some_and_lists_the_rest(self):
        import tempfile, zipfile
        import chira_savebulk as bulk
        tmp = Path(tempfile.mkdtemp())
        jobs = []
        for name in ("Good", "Lost"):
            game = tmp / name / "Game.exe"
            (tmp / name / "www" / "save").mkdir(parents=True)
            game.write_bytes(b"MZ")
            jobs.append(({"name": name, "path": str(game), "engine": "RPG Maker MV"}, None))
        hit = {"hits": [{"site": "x", "title": "t", "url": "https://x.invalid/s", "date": ""}], "errors": [],
               "queries": []}

        def search(entry, query, progress):
            return hit if entry["name"] == "Good" else {"hits": [], "errors": [], "queries": []}

        def download(url, work, progress):
            z = Path(work) / "s.zip"
            with zipfile.ZipFile(z, "w") as f:
                f.writestr("file1.rpgsave", "x")
            return z
        opened = []
        steps = {"search": search, "download": download,
                 "locate": lambda e, a, p: [(Path(e["path"]).parent / "www" / "save", "x", True)]}
        job = bulk.Job(jobs)
        dialog = v2.SaveBulkDialog(self.w, job, opened.append, lambda skip: job)
        self.assertTrue(dialog.start_button.isVisibleTo(dialog))          # nothing started yet
        job.running = True
        bulk.run(jobs, tmp / "backups", tmp / "work", job._report, pause=0, **steps)
        job._done()
        self.assertTrue((tmp / "Good" / "www" / "save" / "file1.rpgsave").exists())
        self.assertIn("1 installed", dialog.status.text())
        self.assertIn("1 need you", dialog.status.text())
        self.assertTrue(dialog.list.item(1).text().startswith("⚠"))
        self.assertEqual(dialog.start_button.text(), "Run again")
        self.assertEqual((dialog.start_button.property("role"), dialog.next_button.property("role")), ("secondary", "primary"))
        dialog.go_through()
        self.assertEqual([e["name"] for e in opened], ["Lost"])
        dialog.show()
        dialog.close()                                         # closing the window leaves the job alone
        self.assertEqual(job.listeners, [])
        job.notify()                                           # and nothing is left to repaint
        dialog = v2.SaveBulkDialog(self.w, job, opened.append, lambda skip: job)    # opened again: same state
        dialog.show()
        self.assertTrue(dialog.list.item(0).text().startswith("✓"))
        dialog.undo_all()
        self.assertFalse((tmp / "Good" / "www" / "save" / "file1.rpgsave").exists())
        dialog.close()

    def test_the_saves_run_goes_on_in_the_background_with_a_chip_to_get_back(self):
        import time
        import chira_savebulk as bulk
        self.w.add_to_library(GAME_A)
        self.w.save_job = None
        self.assertTrue(self.w.saves_chip.isHidden())
        def fake_run(jobs, backup_root, work_root, report, **kw):          # no search, no network, no crawl
            for n, _ in enumerate(jobs):
                report(n, bulk.Result(bulk.NEEDS_YOU, "no save found on the sites searched"))
        import queue
        posted = queue.Queue()          # what the worker hands to the GUI thread; no event loop here, since other
        #                                 windows of earlier tests would run their pending first-run setup in it
        with mock.patch.object(bulk, "save_job"), mock.patch.object(bulk, "run", fake_run), \
                mock.patch.object(v2.bridge(), "post", posted.put):
            job = self.w.begin_save_job()
            self.assertFalse(self.w.saves_chip.isHidden())
            while not job.finished:
                posted.get(timeout=10)()
        self.assertTrue(job.finished)
        self.assertIn("Saves", self.w.saves_chip.text())
        self.w.get_all_saves()                           # the chip: the window shows the finished run
        dialog = self.w.save_dialog
        self.assertEqual(dialog.job, job)
        self.assertIn("need you", dialog.status.text())
        dialog.close()
        self.assertIn(self.w.update_saves_chip, job.listeners)
        self.assertEqual(len(job.listeners), 2)          # the chip and keeping each result; the window is gone
        self.w.save_job = None

    def test_duplicate_games_are_shown_and_one_copy_can_go(self):
        a, b = self.w.library.get(GAME_A), self.w.library.get(GAME_B)
        a.update(name="Witch Garden v0.9", play_seconds=60, rating=4)
        b.update(name="Witch Garden v1.0", play_seconds=30)
        dialog = v2.DuplicatesDialog(self.w)
        self.assertEqual(dialog.tree.topLevelItemCount(), 1)
        group = dialog.tree.topLevelItem(0)
        self.assertEqual(group.childCount(), 2)
        self.assertIn("1.0", group.child(1).text(1))
        dialog.tree.setCurrentItem(group.child(0))                  # A (v0.9) goes, B is kept
        dialog.remove_selected(ask=False)                          # (the Remove question is answered yes)
        self.assertNotIn(str(GAME_A), self.w.library.games)
        self.assertEqual((b["play_seconds"], b["rating"]), (90, 4))
        self.assertEqual(dialog.groups, [])
        dialog.close()
        self.w.undo_remove()                                         # both copies back as they were
        a = self.w.library.get(GAME_A)
        self.assertEqual((a["play_seconds"], a["rating"]), (60, 4))
        self.assertEqual((b["play_seconds"], b.get("rating")), (30, None))

    def test_merged_notes_survive_when_the_kept_copy_is_shown(self):
        self.w.select_game(GAME_B)                                   # B is shown and will be kept
        a, b = self.w.library.get(GAME_A), self.w.library.get(GAME_B)
        a.update(name="Witch Garden v0.9", notes="from A")
        b.update(name="Witch Garden v1.0", play_seconds=90)
        dialog = v2.DuplicatesDialog(self.w)
        dialog.tree.setCurrentItem(dialog.tree.topLevelItem(0).child(0))
        dialog.remove_selected(ask=False)
        dialog.close()
        self.w.save_notes()                                          # what switching game or closing does
        self.assertIn("from A", self.w.library.get(GAME_B)["notes"])
        self.assertIn("from A", self.w.notes_edit.toPlainText())
        self.w.undo_remove()

    def two_copies(self):
        a, b = self.w.library.get(GAME_A), self.w.library.get(GAME_B)
        a.update(name="Witch Garden v0.9", play_seconds=60, rating=4)
        b.update(name="Witch Garden v1.0", play_seconds=30)
        self.w.refresh_library()
        self.w.select_game(GAME_A)
        self.w.update_hero()
        return a, b

    def copies_menu(self, entry):
        self.menu = v2.QMenu()                       # kept: its actions go with it
        self.w.fill_copies_menu(self.menu, entry)
        return self.menu

    def test_copies_show_in_the_library_and_on_the_page(self):
        self.assertTrue(self.w.hero_copies.isHidden())
        a, b = self.two_copies()
        self.assertFalse(self.w.hero_copies.isHidden())
        self.assertIn("0.9", self.w.hero_copies.text())
        self.assertIn("2 copies", self.w.hero_copies.text())
        item = next(self.w.library_list.item(i) for i in range(self.w.library_list.count())
                    if self.w.library_list.item(i).data(v2.Qt.UserRole) == a["path"])
        for cards in (True, False):
            self.w.fill_library_item(item, a, cards, "name", v2.QSize(100, 100))
            shown = item.text() if not cards else str(item.data(__import__("chira_ui_library").CARD_ROLE)["badges"])
            self.assertIn("2 copies", shown)

    def test_the_copies_menu_switches_to_the_other_copy(self):
        a, b = self.two_copies()
        actions = self.copies_menu(a).actions()
        self.assertEqual([x.isChecked() for x in actions[:2]], [True, False])
        self.assertIn("1.0", actions[1].text())
        actions[1].trigger()
        self.assertEqual(str(self.w.game), b["path"])

    def test_removing_the_copy_shown_goes_on_with_the_other(self):
        a, b = self.two_copies()
        with mock.patch.object(self.w, "pick_keep", side_effect=lambda gone, others: others[0]):
            self.assertTrue(self.w.remove_copy(a, [b], ask=False))
        self.assertEqual(str(self.w.game), b["path"])
        self.assertEqual((b["play_seconds"], b["rating"]), (90, 4))
        self.assertTrue(self.w.hero_copies.isHidden())
        self.w.undo_remove()
        self.assertEqual(self.w.library.get(GAME_A)["play_seconds"], 60)

    def test_removing_the_copy_shown_never_lands_on_another_game(self):
        zed = GAMES / "Zed" / "Zed.exe"
        zed.parent.mkdir(exist_ok=True)
        zed.write_bytes(b"MZ" + b"\0" * 4000)
        self.addCleanup(lambda: (zed.unlink(), zed.parent.rmdir()))
        a, b = self.two_copies()
        self.w.library.games[str(zed)] = {"path": str(zed), "name": "Zed", "group": "nov1", "last_played": time.time()}
        self.w.fill_game_combo_keep()
        self.assertTrue(self.w.remove_copy(a, [b], ask=False))
        self.assertEqual(str(self.w.game), b["path"])

    def test_play_time_counted_while_the_question_is_open_stays(self):
        a, b = self.two_copies()
        real = self.w.remove_entries

        def counted(entries, ask=True, before=None):
            b["play_seconds"] += 500                  # the tracker runs on behind the question
            if agree:
                real(entries, ask=False, before=before)
        with mock.patch.object(self.w, "remove_entries", counted):
            agree = False
            self.assertFalse(self.w.remove_copy(a, [b]))
            self.assertEqual((a["play_seconds"], b["play_seconds"]), (60, 530))
            agree = True
            self.assertTrue(self.w.remove_copy(a, [b]))
        self.assertEqual(b["play_seconds"], 1090)
        self.w.undo_remove()
        self.assertEqual((self.w.library.get(GAME_A)["play_seconds"], b["play_seconds"]), (60, 1030))

    def test_a_failed_history_write_puts_both_copies_back(self):
        a, b = self.two_copies()
        with mock.patch.object(self.w.library, "archive", return_value=False):
            self.assertFalse(self.w.remove_copy(a, [b], ask=False))
        self.assertEqual((a["play_seconds"], a["rating"], b["play_seconds"], b.get("rating")), (60, 4, 30, None))

    def test_the_copy_picked_is_the_one_that_keeps_the_data(self):
        gone, one, two = ({"path": f"/g/X/{n}.exe", "name": "X"} for n in ("gone", "a", "b"))
        import chira_ui_library
        with mock.patch.object(chira_ui_library.QInputDialog, "getItem",
                               lambda parent, title, text, items, *rest: (items[1], True)):
            self.assertIs(self.w.pick_keep(gone, [one, two]), two)

    def test_the_copies_menu_does_not_pile_up(self):
        a, _b = self.two_copies()
        menu = self.copies_menu(a)
        for _ in range(4):
            self.w.fill_copies_menu(menu, a)
        app.sendPostedEvents(None, v2.QEvent.DeferredDelete if hasattr(v2, "QEvent") else 52)
        self.assertEqual(len(menu.findChildren(v2.QMenu)), 1)

    def test_the_saves_of_the_removed_copy_are_copied_first(self):
        a, b = self.two_copies()
        folders = [Path(e["path"]).parent / "www" for e in (a, b)]
        import shutil
        for folder in folders:
            (folder / "data").mkdir(parents=True)
            self.addCleanup(shutil.rmtree, folder)
        (folders[0] / "save").mkdir()
        (folders[0] / "save" / "file1.rpgsave").write_text("mine")
        self.assertTrue(self.w.carry_saves(a, b))
        self.assertEqual((folders[1] / "save" / "file1.rpgsave").read_text(), "mine")
        self.assertTrue((folders[0] / "save" / "file1.rpgsave").exists())

    def two_saves(self, gone_age, keep_age):
        """Two copies with a different file1.rpgsave each, that many seconds old. Returns (a, b, a's save, b's save)."""
        import shutil
        a, b = self.two_copies()
        files = []
        for entry, text, age in ((a, "mine", gone_age), (b, "theirs", keep_age)):
            www = Path(entry["path"]).parent / "www"
            (www / "data").mkdir(parents=True)
            self.addCleanup(shutil.rmtree, www)
            (www / "save").mkdir()
            files.append(www / "save" / "file1.rpgsave")
            files[-1].write_text(text)
            os.utime(files[-1], (time.time() - age,) * 2)
        return a, b, *files

    def default_answer(self, a, b):
        v2.ask.answer = None
        self.addCleanup(setattr, v2.ask, "answer", True)
        seen = []

        def press(box):
            seen.append((box.defaultButton().text(), box.text()))
            box.defaultButton().click()
        with mock.patch.object(v2.QMessageBox, "exec", press):
            self.assertTrue(self.w.carry_saves(a, b))
        return seen[0]

    def test_enter_never_replaces_newer_saves_with_older_ones(self):
        a, b, _mine, theirs = self.two_saves(5000, 10)
        button, _text = self.default_answer(a, b)
        self.assertEqual(button, "Don't copy")
        self.assertEqual(theirs.read_text(), "theirs")

    def test_enter_copies_the_saves_when_they_are_the_newer_ones(self):
        a, b, _mine, theirs = self.two_saves(10, 5000)
        button, text = self.default_answer(a, b)
        self.assertEqual((button, theirs.read_text()), ("Copy the saves", "mine"))
        self.assertIn("differ", text)                          # it has them, only other ones

    def remove_with_saves(self, a, b):
        with mock.patch.object(self.w, "remove_entries", lambda entries, ask, before: (
                before(), self.w.library.games.pop(entries[0]["path"]))):
            self.assertTrue(self.w.remove_copy(a, [b], ask=True))
        self.w.library.undo = json.loads(json.dumps(self.w.library.undo))        # as after a restart

    def test_undo_remove_brings_the_replaced_saves_back(self):
        a, b, _mine, theirs = self.two_saves(10, 5000)
        self.remove_with_saves(a, b)
        self.assertEqual(theirs.read_text(), "mine")
        self.assertIn("save-backups", self.w.status.text())
        self.w.undo_remove()
        self.assertEqual(theirs.read_text(), "theirs")

    def test_undo_remove_leaves_saves_the_game_wrote_since(self):
        a, b, _mine, theirs = self.two_saves(10, 5000)
        self.remove_with_saves(a, b)
        theirs.write_text("played on")
        self.w.undo_remove()
        self.assertEqual(theirs.read_text(), "played on")
        self.assertIn("stay there", self.w.status.text())

    def test_undo_remove_keeps_the_copied_saves_when_the_other_files_are_gone(self):
        a, b, _mine, theirs = self.two_saves(10, 5000)
        self.remove_with_saves(a, b)
        with mock.patch("chira_ui_library.os.path.isfile", return_value=False):
            self.w.undo_remove()
        self.assertEqual(theirs.read_text(), "mine")

    def test_undo_remove_keeps_the_copied_saves_when_the_old_ones_are_gone(self):
        a, b, mine, theirs = self.two_saves(10, 5000)
        for change in (mine.unlink, lambda: mine.write_text("other")):
            self.remove_with_saves(a, b)
            change()
            self.w.undo_remove()
            self.assertEqual(theirs.read_text(), "mine")
            self.assertIn("stay there", self.w.status.text())
            a, b = self.w.library.get(GAME_A), self.w.library.get(GAME_B)
            mine.write_text("mine")
            theirs.write_text("theirs")

    def test_folders_that_could_not_be_saved_are_not_called_saved(self):
        import launcher
        with mock.patch.object(launcher.FoldersDialog, "exec", return_value=v2.QDialog.Accepted), \
                mock.patch.object(launcher.FoldersDialog, "values", return_value={}), \
                mock.patch.object(launcher.P, "save", return_value=False), \
                mock.patch.object(self.w, "storage_warning") as told:
            self.w.set_status("before")
            self.w.edit_folders()
        told.assert_called_once()
        self.assertNotIn("Folders & tools saved", self.w.status.text())

    def test_the_duplicates_window_is_freed(self):
        with mock.patch.object(v2.DuplicatesDialog, "exec", lambda dialog: 0):
            self.w.find_duplicates()
        app.sendPostedEvents(None, 52)
        self.assertEqual(self.w.findChildren(v2.DuplicatesDialog), [])

    def test_text_from_websites_is_never_a_picture(self):
        import chira_common
        import chira_dialogs
        tip = chira_common.plain_tip('a <img src="//host/x.png">\nb')
        self.assertNotIn("<img", tip)
        self.assertIn("<br>", tip)
        self.assertEqual(chira_common.plain_tip("a & b\nc"), "a & b\nc")
        view = chira_dialogs.AnswerView()
        self.addCleanup(view.deleteLater)
        view.setMarkdown("[a](file:///etc/x) [b](https://x.org) ![c](//host/share/a.png)")
        self.assertNotIn("file:", view.toHtml())
        self.assertNotIn("//host", view.toHtml())
        self.assertIn("https://x.org", view.toHtml())
        picture = HOME / "red.png"
        red = v2.QPixmap(60, 60)
        red.fill(v2.QColor("#ff0000"))
        red.save(str(picture))

        def shows_red(widget):
            widget.resize(300, 200)
            image = widget.grab().toImage()
            return any(image.pixelColor(x, y).name() == "#ff0000" for x in range(0, 300, 4) for y in range(0, 200, 4))
        plain = v2.QTextBrowser()
        self.addCleanup(plain.deleteLater)
        link, name = picture.as_uri(), picture.as_posix()       # a plain name is no address on Windows
        plain.setHtml(f'<img src="{link}">')
        self.assertTrue(shows_red(plain))                       # the check can see a picture that does load
        for text in (f"![x][1]\n\n[1]: {name}", f"![x][1]\n\n[1]: {link}", f"![a [b] c]({link})", f'<img src="{link}">'):
            view.setMarkdown(text)
            self.assertFalse(shows_red(view), text)
        view.setHtml(f'<img src="{name}"><img src="{link}">')
        self.assertFalse(shows_red(view))
        dialog = chira_dialogs.SaveInstallDialog(self.w, self.w.library.get(GAME_A), ("file", str(HOME / "none.zip")))
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.status.textFormat(), v2.Qt.PlainText)

    @linux_only
    def test_stop_leaves_a_game_started_again_alone(self):
        import chira_launch
        key, killed, commands, later = "/pfx", [], [], []
        now = {"pids": {10, 11}}                    # 10 the game, 11 its wineserver
        self.w.launched[str(GAME_A)] = {"key": key, "prefix": Path(key), "sid": 1, "t": time.time() - 60}
        names = {10: "Alpha.exe", 11: "", 20: "Alpha.exe"}
        with mock.patch.object(chira_launch, "running_prefixes", lambda: {key: set(now["pids"])}), \
                mock.patch.object(chira_launch, "is_wine_process", return_value=True), \
                mock.patch.object(chira_launch, "prefix_wineserver", return_value="/bin/sh"), \
                mock.patch.object(self.w, "exe_name", lambda pid: names[pid]), \
                mock.patch.object(self.w, "check_running"), \
                mock.patch.object(chira_launch.subprocess, "Popen", lambda cmd, **k: commands.append(cmd)), \
                mock.patch.object(chira_launch, "track", lambda proc: proc), \
                mock.patch.object(chira_launch.os, "kill", lambda pid, sig: killed.append(pid)), \
                mock.patch.object(chira_launch.QTimer, "singleShot", lambda ms, f: later.append(f)):
            self.w.select_game(GAME_A)
            later.clear()
            self.w.stop_game()
            now["pids"] = {10, 11, 20}              # the old one hangs, the game was started again
            self.w.launched[str(GAME_A)] = {"key": key, "prefix": Path(key), "sid": 2, "t": time.time() + 1}
            while later:
                later.pop(0)()
        self.assertEqual(set(killed), {10})
        self.assertFalse([c for c in commands if "-k15" in c])

    def test_a_launchers_closed_window_does_not_end_the_games_time(self):
        entry = self.w.library.get(GAME_A)
        now = self.play({78}, 20, time.time())                      # the launcher's window…
        self.play({5}, 400, now, pids={77, 79})                     # …its process ended, the game shows none here
        self.assertGreater(entry["play_seconds"], 400)

    def test_games_steam_refused_are_fetched_again(self):
        entry = self.w.library.get(GAME_A)
        entry.update(cover_tried=time.time(), site_name_tried=time.time())
        with mock.patch.object(self.w, "auto_covers") as fetch:
            self.w.steam_again({entry["path"]: False, "/gone.exe": True})
        fetch.assert_called_once_with([entry], force=False)
        self.assertNotIn("cover_tried", entry)

    def test_only_an_unchanged_guess_is_replaced_by_the_exact_cover(self):
        entry = self.w.library.get(GAME_A)
        import chira_library as lib
        path, picture = entry["path"], lib.cover_path(entry["path"])
        self.addCleanup(picture.unlink, missing_ok=True)
        self.addCleanup(setattr, self.w, "cover_better", {})
        for guess, picked, kept in (("u1", False, b"new"), ("u2", False, b"old"), ("u1", True, b"old")):
            lib.atomic_write(picture, b"old")
            entry.pop("cover_user_set", None)
            entry["cover_guess"] = {"url": guess, "title": "x", "source": "Web (Bing)"}
            if picked:
                entry["cover_user_set"] = True
            self.w.cover_better = {path: "u1"}
            self.w.cover_about = set()
            self.w.cover_stats = {"total": 1, "done": 0, "covers": 0, "tagged": 0, "wanted_covers": 1, "wanted_tags": 0}
            self.w.cover_pending = {path: (entry, True, False, False)}
            self.w.cover_one_done(path, (b"new", None, None, None, None, None))
            self.assertEqual(picture.read_bytes(), kept, (guess, picked))

    def test_closing_the_saves_question_removes_nothing(self):
        import chira_ui_library as ul
        a, b = self.two_copies()
        with mock.patch.object(ul.savecarry, "plan", return_value=[(Path(a["path"]), Path(b["path"]), False)]), \
                mock.patch.object(self.w, "ask_saves", return_value=None), \
                mock.patch.object(ul.saveinstall, "install") as install:
            self.assertFalse(self.w.carry_saves(a, b))
        install.assert_not_called()

    def test_esc_on_the_saves_question_is_not_dont_copy(self):
        v2.ask.answer = None
        self.addCleanup(setattr, v2.ask, "answer", True)
        for button, expected in ((v2.QMessageBox.RejectRole, None), (v2.QMessageBox.DestructiveRole, False),
                                 (v2.QMessageBox.AcceptRole, True)):
            def press(box):
                next(x for x in box.buttons() if box.buttonRole(x) == button).click()
            with mock.patch.object(v2.QMessageBox, "exec", press):
                self.assertIs(self.w.ask_saves("?"), expected)

    def test_a_failed_removal_takes_the_copied_saves_back(self):
        import chira_ui_library as ul
        a, b = self.two_copies()

        def carried(*_):
            self.w.saves_copied = "/backup"
            return True
        with mock.patch.object(self.w, "carry_saves", carried), mock.patch.object(ul.saveinstall, "undo") as undo, \
                mock.patch.object(self.w, "remove_entries", lambda entries, ask, before: before()):
            self.assertFalse(self.w.remove_copy(a, [b]))
        undo.assert_called_once_with("/backup")

    def test_on_windows_other_programs_windows_do_not_count_as_the_games(self):
        import chira_launch
        import chira_win

        class Now(chira_win.Running):
            def __init__(self):
                self.procs = {77: None, 5: None}

            def get(self, folder, default=None):
                return {77} if str(folder) == str(Path(GAME_A).parent) else set()
        self.w.running, self.w.windowless = Now(), {}
        self.addCleanup(setattr, self.w, "running", {})
        path = str(GAME_A)
        with mock.patch.object(chira_launch, "WINDOWS", True):
            for shown in ({77, 5}, {5}):
                with mock.patch.object(chira_launch.windows, "window_pids", return_value=shown):
                    self.w.look_for_windows({path: 77})
        self.assertEqual(self.w.windowless[path]["tally"], {})

    def test_a_copy_whose_saves_cannot_be_copied_stays(self):
        a, b = self.two_copies()
        before = json.dumps([a, b], sort_keys=True)
        with mock.patch.object(self.w, "carry_saves", return_value=False), \
                mock.patch.object(self.w, "remove_entries",
                                  lambda entries, ask, before: before() is False or self.fail("went on")):
            self.assertFalse(self.w.remove_copy(a, [b], ask=True))
        self.assertEqual(json.dumps([a, b], sort_keys=True), before)

    def play(self, shown, seconds, start, pids=(77, 78)):
        """Tracker ticks of 2 s with Alpha running as pid 77 and these window pids. Returns the clock after them."""
        import chira_launch
        cmd = {77: str(GAME_A).lower().replace("\\", "/")}         # as wine_cmdlines gives it, also on Windows
        for tick in range(seconds // 2):
            start += 2
            with mock.patch.object(chira_launch, "wine_cmdlines", return_value=cmd), \
                    mock.patch.object(chira_launch.windows, "window_pids", return_value=shown), \
                    mock.patch.object(chira_launch.time, "time", return_value=start):
                self.w.running = {Path(GAME_A).parent: set(pids)}       # Windows asks by the game's folder
                self.w.play_launch = None
                self.w.track_play()
        return start

    def test_play_time_ends_when_the_window_closed(self):
        entry = self.w.library.get(GAME_A)
        now = self.play({78, 5}, 62, time.time())
        self.assertEqual(entry["play_seconds"], 60)
        now = self.play({5}, 100, now)
        self.assertEqual(entry["play_seconds"], 160)                 # not sure yet
        self.assertTrue(self.w.stray_chip.isHidden())
        now = self.play({5}, 200, now)
        self.assertAlmostEqual(entry["play_seconds"], 60, delta=3)
        self.assertAlmostEqual(sum(entry["play_days"].values()), 60, delta=3)
        self.assertFalse(self.w.stray_chip.isHidden())
        now = self.play({78}, 20, now)                               # the window is back
        self.assertAlmostEqual(entry["play_seconds"], 80, delta=5)
        self.assertTrue(self.w.stray_chip.isHidden())

    def test_a_game_never_seen_with_a_window_keeps_counting(self):
        entry = self.w.library.get(GAME_A)
        now = self.play({5}, 402, time.time())                       # Wayland, VR
        self.assertEqual(entry["play_seconds"], 400)
        self.play(None, 200, now)                                    # no way to tell
        self.assertEqual(entry["play_seconds"], 600)

    def test_not_the_same_game_from_the_menu(self):
        a, b = self.two_copies()
        self.copies_menu(a).actions()[-1].trigger()
        self.assertEqual(self.w.copies_of(a), [])
        self.assertTrue(self.w.hero_copies.isHidden())

    def test_not_the_same_game_is_remembered(self):
        self.w.library.get(GAME_A)["name"] = self.w.library.get(GAME_B)["name"] = "Same Name"
        dialog = v2.DuplicatesDialog(self.w)
        dialog.tree.setCurrentItem(dialog.tree.topLevelItem(0))
        dialog.dismiss_selected()
        self.assertEqual(dialog.groups, [])
        dialog.close()
        self.assertEqual(v2.DuplicatesDialog(self.w).groups, [])

    @linux_only
    def test_old_proton_versions_can_be_deleted(self):
        old = PROTON.parent / "GE-Proton9-1"
        (old / "files").mkdir(parents=True, exist_ok=True)
        (old / "proton").write_text("#!/bin/sh\n")
        (old / "proton").chmod(0o755)
        self.w.refresh_protons()
        self.assertIn("GE-Proton9-1", self.w.protons)
        dialog = v2.ProtonVersionsDialog(self.w, self.w.profiles)
        names = [dialog.list.item(i).data(v2.Qt.UserRole) for i in range(dialog.list.count())]
        self.assertEqual([Path(n).name for n in names], ["GE-Proton11-11-x86_64", "GE-Proton9-1"])
        self.assertIn("used by 1 game", dialog.list.item(0).text())          # Beta runs on 11-11
        dialog.sized({names[1]: 3 * 10**9})
        self.assertIn("3.0 GB", dialog.list.item(1).text())
        busy = v2.ProtonVersionsDialog(self.w, self.w.profiles, running={"GE-Proton9-1"})
        busy.list.item(1).setCheckState(v2.Qt.Checked)
        busy.delete_checked()                                    # a running game uses it: refused
        self.assertTrue(old.exists())
        self.assertIn("close it first", busy.state.text())
        busy.close()
        dialog.list.item(1).setCheckState(v2.Qt.Checked)
        dialog.delete_checked()
        self.assertFalse(old.exists())
        self.assertTrue(PROTON.exists())
        self.assertEqual(dialog.list.count(), 1)
        self.assertTrue(dialog.changed)
        dialog.close()

    def test_whats_new_shows_once_after_an_update(self):
        import chira_update
        shown = []
        path = v2.DATA_DIR / "whats-new.json"
        chira_update.remember_new({"version": v2.APP_VERSION, "notes": "Shiny", "date": "", "page": ""}, path)
        with mock.patch.object(v2.WhatsNewDialog, "exec", lambda d: shown.append(d.notes.toPlainText())):
            self.w.show_whats_new()
            self.w.show_whats_new()
        self.assertEqual(shown, ["Shiny"])

    def test_get_all_saves_lives_in_settings_not_the_library_menu(self):
        from PySide6.QtWidgets import QToolButton
        more = [b for b in self.w.findChildren(QToolButton) if b.toolTip() == "More library actions"][0]
        self.assertNotIn("Get saves for all games…", [a.text() for a in more.menu().actions()])
        rows = [r for r in self.w.findChildren(v2.ActionRow) if "Get saves for all games" in r.text()]
        self.assertEqual(len(rows), 1)

    def test_right_click_a_folder_gets_the_saves_of_that_folder_only(self):
        import chira_savebulk as bulk
        self.w.library.games[str(GAME_B)]["group"] = "aaa"
        self.w.save_job = None
        self.w.sort_combo.setCurrentIndex(self.w.sort_combo.findData("folder"))
        self.w.refresh_library()
        view = self.w.library_list
        header = next(view.item(i) for i in range(view.count()) if view.item(i).text().startswith("aaa"))
        self.assertEqual(self.w.header_group(header), "aaa")
        menu = self.w.folder_menu("aaa")
        act = next(a for a in menu.actions() if a.text() == "Get saves for this folder…")
        with mock.patch.object(bulk, "save_job"):
            act.trigger()
        dialog = self.w.save_dialog
        self.assertEqual([e["path"] for e, _ in dialog.job.jobs], [str(GAME_B)])
        self.assertIn("aaa", dialog.windowTitle())
        started = []
        with mock.patch.object(bulk.Job, "start", lambda job, *a, **k: started.append(job)):
            dialog.start()                                   # Start keeps to the folder
        self.assertEqual([e["path"] for e, _ in started[0].jobs], [str(GAME_B)])
        self.assertEqual(started[0].scope, "aaa")
        dialog.close()
        self.w.save_job = None

    def test_the_chip_comes_back_after_a_restart_and_closing_stops_a_run(self):
        import chira_savebulk as bulk
        entry = self.w.library.get(GAME_A)
        job = bulk.Job([(entry, None)], scope="nov1")
        job.results, job.finished = [bulk.Result(bulk.NEEDS_YOU, "x")], True
        bulk.save_job(job, self.w.SAVE_JOB_FILE)
        self.w.save_job = None
        self.w.load_last_save_job()                       # what startup does
        self.assertEqual(self.w.save_job.scope, "nov1")
        self.assertIn("need you", self.w.saves_chip.text())
        self.assertFalse(self.w.saves_chip.isHidden())
        running = bulk.Job([(entry, None)])
        running.running = True
        self.w.save_job = running
        self.w.close()
        self.assertTrue(running.cancelled)
        self.w.save_job = None
        self.w.SAVE_JOB_FILE.unlink(missing_ok=True)

    @linux_only
    def test_a_library_game_is_looked_up_in_its_own_prefix(self):
        a, b = self.w.game_appdata({"path": str(GAME_A)}), self.w.game_appdata({"path": str(GAME_B)})
        self.assertIn("steamuser/AppData", str(a))
        self.assertNotEqual(a, b)                      # shared prefix vs the game's own

    def test_a_save_dialog_closed_mid_download_leaves_no_files(self):
        import tempfile, zipfile
        import chira_dialogs
        from unittest import mock
        tmp = Path(tempfile.mkdtemp())
        (tmp / "g").mkdir()
        z = tmp / "s.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("file1.rpgsave", "x")
        with mock.patch.object(chira_dialogs.SaveInstallDialog, "start", lambda *a: None):
            dialog = chira_dialogs.SaveInstallDialog(self.w, {"name": "G", "path": str(tmp / "g" / "G.exe")},
                                                     ("url", "https://example.invalid/s.zip"))

        def download(url, work, progress):
            dialog.reject()                              # closed while the worker is still busy
            work.mkdir(parents=True, exist_ok=True)
            (work / "s.zip").write_bytes(z.read_bytes())
            return work / "s.zip"
        with mock.patch.object(chira_dialogs.sv, "download", download):
            dialog.prepare("url", "https://example.invalid/s.zip")
        self.assertFalse(dialog.workdir.exists())

    def test_a_download_renamed_while_watched_is_not_an_error(self):
        import tempfile
        import chira_dialogs
        dialog = chira_dialogs.SaveInstallDialog(self.w, {"name": "G", "path": tempfile.mkdtemp() + "/G.exe"},
                                                 ("url", "https://example.invalid/s.zip"))
        dialog.watch_started = chira_dialogs.time.monotonic()

        class Gone:                                     # there when looked for, gone when measured
            def exists(self):
                return True

            def stat(self):
                raise FileNotFoundError(2, "renamed")
        with mock.patch.object(chira_dialogs.sv, "new_archives", lambda *a: [Gone()]):
            dialog.check_downloads()
        dialog.close()

    def test_get_this_save_stops_for_saves_of_another_engine(self):
        import tempfile, zipfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "g" / "Game.exe"
        (tmp / "g" / "www" / "save").mkdir(parents=True)
        game.write_bytes(b"MZ")
        z = tmp / "save1.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("file1.rpgsave", "x")
        entry = {"name": "G", "path": str(game), "engine": "Unity Mono · x64"}
        dialog = v2.SaveInstallDialog(self.w, entry, ("file", str(z)), auto=True, ui={"save_install_ask": False})
        dialog.prepared(dialog.prepare("file", str(z)))
        self.assertFalse((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
        self.assertIn("this game is Unity", dialog.status.text())
        self.assertFalse(dialog.go.isHidden())
        self.assertFalse(dialog.target_row.isHidden())
        dialog.close()

    def test_get_this_save_waits_for_the_browser_download(self):
        """A site that needs the browser: the page is opened, Downloads is watched, the new archive is used."""
        import tempfile, zipfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "g" / "Game.exe"
        (tmp / "g" / "www" / "save").mkdir(parents=True)
        game.write_bytes(b"MZ")
        dl = tmp / "Downloads"
        dl.mkdir()
        (dl / "something-else.zip").write_bytes(b"PK")
        opened = []
        import chira_dialogs
        real_open, real_bridge = chira_dialogs.open_private, chira_dialogs.SaveInstallDialog.start
        chira_dialogs.open_private = opened.append
        chira_dialogs.SaveInstallDialog.start = lambda self, kind, value: None      # no worker in the test
        try:
            ui = {"save_install_ask": False}
            dialog = chira_dialogs.SaveInstallDialog(self.w, {"name": "G", "path": str(game)},
                                                     ("url", "https://example.invalid/post/1"), auto=True,
                                                     ui=ui, downloads=dl)
            dialog.prepared(chira_dialogs.sv.NeedsBrowser("That file host needs the browser."))
            self.assertEqual(opened, ["https://example.invalid/post/1"])
            self.assertTrue(dialog.watch_timer.isActive())
            dialog.check_downloads()                                  # nothing new yet
            with zipfile.ZipFile(dl / "save1.zip", "w") as f:        # the browser finished
                f.writestr("file1.rpgsave", "x")
            taken = []
            dialog.take_file = taken.append
            dialog.check_downloads()                                  # seen once: its size may still grow
            self.assertEqual(taken, [])
            dialog.check_downloads()                                  # same size a second later: done
            self.assertEqual(taken, [dl / "save1.zip"])
            dialog.prepared(dialog.prepare("file", str(dl / "save1.zip")))
            self.assertTrue((tmp / "g" / "www" / "save" / "file1.rpgsave").exists())
            dialog.close()
        finally:
            chira_dialogs.open_private = real_open
            chira_dialogs.SaveInstallDialog.start = real_bridge

    def test_overview_shows_the_found_description_and_screenshots(self):
        w = self.w
        import chira_covers as covers
        import chira_library as lib
        from PySide6.QtCore import QBuffer, QByteArray
        from PySide6.QtGui import QImage
        img = QImage(320, 180, QImage.Format_RGB32)
        img.fill(0x336699)
        raw = QByteArray()
        buf = QBuffer(raw)
        buf.open(QBuffer.WriteOnly)
        img.save(buf, "PNG")
        png = bytes(raw)
        real = (covers.confident, covers.about, covers.download)
        covers.confident = lambda *a, **k: [{"source": "Steam", "id": "1", "title": "Alpha"}]
        covers.about = lambda found, path="": {"source": "Steam", "title": "Alpha", "link": "https://example.invalid",
                                                "text": "A game about alphas.", "shots": ["u1", "u2"]}
        covers.download = lambda url: png
        import chira_ui_gamepage as gp
        real_bridge = gp.bridge

        class Now:                       # the lookup runs right away (no event loop: no first-run wizard)
            @staticmethod
            def run(work, callback):
                callback(work())
        gp.bridge = lambda: Now
        try:
            w.select_game(GAME_A)
            entry = w.library.get(GAME_A) or w.library.add(GAME_A)
            entry.pop("about", None)
            entry.pop("about_tried", None)
            w.overview_busy.clear()              # selecting the game started a lookup that waits for the loop
            w.update_about(force=True)
            self.assertEqual(w.overview_text.text(), "A game about alphas.")
            self.assertEqual(w.overview_strip.count(), 2)
            self.assertEqual(len(lib.about_shots(GAME_A, w.library.get(GAME_A))), 2)
            self.assertIn("Steam", w.overview_source.text())
            tabs = [w.page_tabs.tabText(i) for i in range(w.page_tabs.count())]
            self.assertEqual(tabs[0], "Overview")
            self.assertIn("Saves && tools", tabs)
        finally:
            covers.confident, covers.about, covers.download = real
            gp.bridge = real_bridge

    def test_screenshot_viewer_steps_with_the_arrow_keys(self):
        from PySide6.QtGui import QImage, QShortcut
        import chira_dialogs
        shots = []
        for i in range(3):
            img = QImage(64, 36, QImage.Format_RGB32)
            img.fill(0x112233 * (i + 1))
            path = HOME / f"shot{i}.png"
            img.save(str(path))
            shots.append(str(path))
        v = chira_dialogs.ScreenshotViewer(self.w, shots, 0)
        keys = {sc.key().toString(): sc for sc in v.findChildren(QShortcut)}   # window-wide, not on a button
        keys["Right"].activated.emit()
        self.assertEqual(v.index, 1)
        keys["Left"].activated.emit()
        keys["Left"].activated.emit()
        self.assertEqual(v.index, 2)            # wraps around
        v.deleteLater()

    def test_questions_name_their_answers_and_risky_ones_start_on_no(self):
        import chira_dialogs
        box = QMessageBox()
        yes = chira_dialogs.yes_no_buttons(box, "Remove", "Keep", danger=True)
        no = box.escapeButton()
        self.assertEqual((yes.text(), no.text()), ("Remove", "Keep"))
        self.assertEqual(yes.property("role"), "danger")
        self.assertIs(box.defaultButton(), no)                         # Enter on a risky question: no
        box2 = QMessageBox()
        ok = chira_dialogs.yes_no_buttons(box2, "Install")
        self.assertIs(box2.defaultButton(), ok)
        self.assertEqual(ok.property("role"), "primary")
        self.assertEqual(box2.escapeButton().text(), "Cancel")
        box.deleteLater()
        box2.deleteLater()

    def test_a_chosen_description_page_is_used_and_kept(self):
        w = self.w
        import chira_covers as covers
        import chira_ui_gamepage as gp
        page = {"source": "Steam", "id": "892970", "link": "https://store.steampowered.com/app/892970/",
                "title": "Valheim"}

        class Picker:
            def __init__(self, *a):
                self.page, self.automatic = dict(page), False

            def exec(self):
                return v2.QDialog.Accepted

            def deleteLater(self):
                pass

        class Now:
            @staticmethod
            def run(work, callback):
                callback(work())
        read = []
        real = (gp.AboutPagePicker, gp.bridge, covers.about_from, covers.confident, covers.page_cover)
        gp.AboutPagePicker, gp.bridge = Picker, (lambda: Now)
        covers.page_cover = lambda c: None                  # no picture: the cover stays
        covers.about_from = lambda c, rj=None: (read.append(c["id"]), {
            "source": "Steam", "title": "Valheim", "link": c["link"], "text": "Vikings.", "shots": []})[1]
        covers.confident = lambda *a, **k: self.fail("a chosen page must not be searched for")
        try:
            w.select_game(GAME_A)
            entry = w.library.get(GAME_A) or w.library.add(GAME_A)
            w.overview_busy.clear()
            w.choose_about_page()
            self.assertEqual(entry["about_page"]["id"], "892970")
            self.assertEqual(read, ["892970"])
            self.assertEqual(w.overview_text.text(), "Vikings.")
            self.assertIn("chosen page", w.overview_source.text())
            w.overview_busy.clear()
            w.update_about(force=True)                     # ⟳ reads the chosen page again
            self.assertEqual(read, ["892970", "892970"])
        finally:
            gp.AboutPagePicker, gp.bridge, covers.about_from, covers.confident, covers.page_cover = real

    def test_find_cover_keeps_the_cover_page_and_a_description_choice(self):
        w = self.w
        import chira_ui_library as uil
        page = {"source": "Ryuugames", "id": 7, "link": "https://www.ryuugames.com/x/", "title": "X"}

        class Picker:
            result_bytes, result_title, result_page, about_choice = b"img", "X", dict(page), dict(page)

            def __init__(self, *a):
                pass

            def exec(self):
                return v2.QDialog.Accepted

            def new_name(self):
                return None

            def deleteLater(self):
                pass
        real, saved, looked = uil.CoverPicker, [], []
        uil.CoverPicker = Picker
        real_save, real_update = w.save_cover, w.update_about
        w.save_cover = lambda e, d: saved.append(d)
        w.update_about = lambda force=False: looked.append(force)
        try:
            entry = w.library.get(GAME_A) or w.library.add(GAME_A)
            w.find_cover(entry)
            self.assertEqual(saved, [b"img"])
            self.assertEqual(entry["cover_page"]["link"], page["link"])
            self.assertEqual(entry["about_page"]["id"], 7)
            self.assertEqual(looked[0], True)              # looked up again at once
        finally:
            uil.CoverPicker, w.save_cover, w.update_about = real, real_save, real_update

    def test_a_picked_cover_brings_its_page_as_the_description_unless_switched_off(self):
        w = self.w
        import chira_ui_library as uil
        page = {"source": "Steam", "id": "1", "link": "https://store.steampowered.com/app/1/", "title": "X"}

        class Picker:
            result_bytes, result_title, result_page, about_choice = b"img", "X", dict(page), None

            def __init__(self, *a):
                pass

            def exec(self):
                return v2.QDialog.Accepted

            def new_name(self):
                return None

            def deleteLater(self):
                pass
        real, real_save, real_update = uil.CoverPicker, w.save_cover, w.update_about
        uil.CoverPicker = Picker
        w.save_cover = lambda e, d: None
        w.update_about = lambda force=False: None
        try:
            entry = w.library.get(GAME_A) or w.library.add(GAME_A)
            entry.pop("about_page", None)
            w.find_cover(entry)
            self.assertEqual(entry["about_page"]["id"], "1")               # on by default
            entry.pop("about_page")
            w.about_cover_cb.setChecked(False)
            w.find_cover(entry)
            self.assertNotIn("about_page", entry)
        finally:
            w.about_cover_cb.setChecked(True)
            uil.CoverPicker, w.save_cover, w.update_about = real, real_save, real_update

    def test_a_chosen_description_page_brings_its_cover(self):
        w = self.w
        import chira_covers as cv
        page = {"source": "DLsite", "id": "RJ01", "link": "https://www.dlsite.com/x/RJ01.html", "title": "RJ01"}
        entry = w.library.get(GAME_A) or w.library.add(GAME_A)
        entry["about_page"] = dict(page)
        saved = []
        import chira_ui_gamepage as gp

        class Now:
            @staticmethod
            def run(work, callback):
                callback(work())
        real = cv.page_cover, cv.download, w.save_cover, w.update_hero, gp.bridge
        gp.bridge = lambda: Now
        cv.page_cover = lambda c: "https://img/x.jpg"
        cv.download = lambda url: png_bytes_for_test()
        w.save_cover = lambda e, d: saved.append(d)
        w.update_hero = lambda: None
        try:
            w.cover_from_page(entry, page, dict(page))
            self.assertEqual(len(saved), 1)
            self.assertEqual(entry["cover_page"]["id"], "RJ01")
            entry["about_page"] = {"source": "Steam", "id": "2"}         # another page chosen meanwhile
            w.cover_from_page(entry, page, dict(page))
            self.assertEqual(len(saved), 1)
        finally:
            cv.page_cover, cv.download, w.save_cover, w.update_hero, gp.bridge = real

    def test_settings_pages_and_switch_rows(self):
        pages = self.w.settings_pages
        self.assertEqual([pages.index.item(i).text() for i in range(pages.index.count())],
                         ["Look", "Games", "Library & web", "Tool buttons", "Help"])
        pages.index.setCurrentRow(2)
        self.assertEqual(pages.stack.currentIndex(), 2)
        before = self.w.private_cb.isChecked()
        row = self.w.private_cb.parent()
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent
        click = QMouseEvent(QMouseEvent.MouseButtonRelease, QPointF(5, 5), QPointF(5, 5), v2.Qt.LeftButton,
                            v2.Qt.NoButton, v2.Qt.NoModifier)
        row.mouseReleaseEvent(click)                          # a click anywhere on the row flips the switch
        self.assertEqual(self.w.private_cb.isChecked(), not before)
        saved = json.loads(PROFILES.read_text())["ui"]["private_browser"]
        self.assertEqual(saved, not before)

    def test_cover_says_a_vr_simulator_game_plays_without_a_headset(self):
        w = self.w
        w.select_game(GAME_A)
        entry = w.library.get(GAME_A)
        entry["engine"] = "Unity IL2CPP · x64"
        w.update_hero()
        self.assertTrue(w.hero_vr.isHidden())
        entry["engine"] = "Unity IL2CPP · x64 · " + v2.engines.VR_SIMULATOR
        w.vr_combo.setCurrentIndex(w.vr_combo.findData("off"))
        w.update_hero()
        self.assertFalse(w.hero_vr.isHidden())
        self.assertEqual(w.hero_vr.text(), "Plays without a VR headset")
        w.vr_combo.setCurrentIndex(w.vr_combo.findData("session"))       # refresh_indicators updates it
        self.assertIn("set VR to Off", w.hero_vr.text())

    def test_run_a_setup_exe_in_the_prefix(self):
        """Install into prefix → Run a setup .exe: the chosen file runs as a tool in the game's prefix."""
        import tempfile
        setup = Path(tempfile.mkdtemp()) / "setup.exe"
        setup.write_bytes(b"MZ")
        w = self.w
        w.select_game(GAME_B)
        seen = {}
        w.prefix_wine_env = lambda *a, **k: ({}, w.current_prefix(), "GE")
        w.launch = lambda exe, label, **kw: seen.update(exe=exe, **kw)
        real_pick = v2.QFileDialog.getOpenFileName
        v2.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(setup), ""))
        try:
            w.install_setup_exe()
        finally:
            v2.QFileDialog.getOpenFileName = real_pick
        self.assertEqual(seen["exe"], setup)
        self.assertTrue(seen["is_tool"])
        self.assertEqual(seen["prefix"], w.current_prefix())

    @linux_only
    def test_launch_through_mtool_starts_the_patched_exe_with_dll_overrides(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "Game.exe"; game.write_bytes(b"MZ")
        (tmp / "MTool_Game.exe").write_bytes(b"MZ")
        w = self.w
        w.select_game(game)
        seen = {}

        def fake_launch(exe, label, **kw):
            seen.update(exe=exe, settings=kw.get("settings"), label=label)
            w.watch = {"exe": exe, "key": "k", "t": 0, "seen": False}
            w.play_launch = {"path": str(exe), "key": "k", "t": 0}
            return True
        w.launch = fake_launch
        cfg = {"name": "MTool", "game_exe": "MTool_Game.exe", "dll_overrides": "winmm=n,b;version=n,b"}
        w.launch_through(cfg, game)
        self.assertEqual(seen["exe"], tmp / "MTool_Game.exe")
        self.assertIn("WINEDLLOVERRIDES='winmm=n,b;version=n,b'", seen["settings"]["launch_options"])
        self.assertEqual(w.watch["exe"], game)                      # tracking stays with the library game
        self.assertEqual(w.play_launch["path"], str(game))
        (tmp / "MTool_Game.exe").unlink()          # NW.js / RPG Maker game: no patched exe, the normal one + overrides
        seen.clear()
        w.launch_through(cfg, game)
        self.assertEqual(seen["exe"], game)
        self.assertIn("WINEDLLOVERRIDES=", seen["settings"]["launch_options"])

    def test_unpatched_game_only_starts_the_tool_and_explains(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        game = tmp / "Game.exe"; game.write_bytes(b"MZ")
        w = self.w
        w.profiles["ui"]["tools"] = [{"name": "MTool", "path": "/t/MTool.exe", "args": "", "prefix": "game",
                                      "delay": 0, "game_exe": "", "dll_overrides": "", "prefix_dir": "",
                                      "patched_file": ""}]      # an old saved button: defaults apply at launch
        calls, shown = [], []
        w.run_tool = lambda i, cfg=None: calls.append(("tool", cfg["args"])) or True
        w.launch_game = lambda: calls.append(("game",))
        w.launch_through = lambda cfg, g: calls.append(("through",))
        real = v2.QMessageBox.information
        v2.QMessageBox.information = staticmethod(lambda *a, **k: shown.append(a[1]))
        try:
            w.launch_with_tool(0, game)
            self.assertEqual(calls, [("tool", "{tooldir}")])        # tool only, and with MTool's own arguments
            self.assertEqual(len(shown), 1)
            self.assertIn("patched", shown[0])
            self.assertIn(str(game).replace("/", "\\"), v2.QApplication.clipboard().text())
            (tmp / "injectPath").write_text("x")                    # patched: both start
            calls.clear()
            real_timer = v2.QTimer.singleShot
            v2.QTimer.singleShot = staticmethod(lambda ms, fn: fn())
            try:
                w.launch_with_tool(0, game)
            finally:
                v2.QTimer.singleShot = real_timer
            self.assertEqual(calls, [("tool", "{tooldir}"), ("through",)])
        finally:
            v2.QMessageBox.information = real

    def test_unpatched_mtool_game_is_registered_then_only_mtool_starts(self):
        import json, tempfile
        tmp = Path(tempfile.mkdtemp())
        tool = tmp / "Tool"
        (tool / "gameLib").mkdir(parents=True); (tool / "loaders").mkdir()
        (tool / "loaders" / "mzHook.dll").write_bytes(b"MZ")
        (tool / "MTool.exe").write_bytes(b"MZ")
        game = tmp / "g" / "Game.exe"; game.parent.mkdir(); game.write_bytes(b"MZ")
        w = self.w
        w.profiles["ui"]["tools"] = [{"name": "MTool", "path": str(tool / "MTool.exe"), "args": "", "prefix": "game",
                                      "delay": 0, "game_exe": "", "dll_overrides": "", "prefix_dir": "",
                                      "patched_file": ""}]
        calls, shown = [], []
        w.run_tool = lambda i, cfg=None: calls.append("tool") or True
        w.launch_through = lambda cfg, g: calls.append("game")
        w.tool_running = lambda cfg: False
        real_detect, real_arch = v2.engines.detect, v2.engines.architecture
        v2.engines.detect = lambda exe: {"engine": "RPG Maker MZ", "known": True, "notes": []}
        v2.engines.architecture = lambda exe: "x64"
        real_info = v2.QMessageBox.information
        v2.QMessageBox.information = staticmethod(lambda *a, **k: shown.append(a[1]))
        try:
            w.launch_with_tool(0, game)
            files = list((tool / "gameLib").glob("*.gljson"))
            self.assertEqual(len(files), 1)
            self.assertEqual(json.loads(files[0].read_text())["constArgs"]["dllPath"], "loaders\\mzHook.dll")
            self.assertEqual(calls, ["tool"])                       # MTool alone: it starts the game itself
            self.assertEqual(shown, ["MTool is ready"])
            w.tool_running = lambda cfg: True                       # MTool open: nothing is written, user is told
            calls.clear(); shown.clear()
            w.launch_with_tool(0, game)
            self.assertEqual((calls, shown), ([], ["Close MTool first"]))
        finally:
            v2.engines.detect, v2.engines.architecture = real_detect, real_arch
            v2.QMessageBox.information = real_info

    def test_a_tool_with_a_fixed_prefix_runs_the_game_there_too(self):
        w = self.w
        cfg = {"prefix": "custom", "prefix_dir": "/some/mtool-pfx"}
        self.assertEqual(w.tool_prefix(cfg), Path("/some/mtool-pfx"))
        self.assertIsNone(w.tool_prefix({"prefix": "game"}))
        self.assertEqual(w.tool_prefix({"prefix": "shared"}), v2.P.shared_prefix)

    def test_click_opens_game_page_and_arrows_step(self):
        self.w.select_game(GAME_A)
        self.w.select_game(GAME_B)
        self.w.refresh_library()
        self.w.tabs.setCurrentWidget(self.w.library_page)
        view = self.w.library_list
        item = next(view.item(i) for i in range(view.count()) if view.item(i).data(v2.Qt.UserRole) == str(GAME_A))
        self.w.library_double_clicked(item)
        self.assertIs(self.w.tabs.currentWidget(), self.w.game_page)
        self.assertEqual(self.w.game, GAME_A)
        self.assertEqual(self.w.page_tabs.currentIndex(), 0)            # Overview
        self.assertEqual(self.w.hero_title.text(), self.w.library.get(GAME_A)["name"])
        order = self.w.page_order()
        self.assertEqual(self.w.page_pos.text(), f"{order.index(str(GAME_A)) + 1} of {len(order)}")
        self.w.page_step(1)
        self.assertNotEqual(self.w.game, GAME_A)
        self.w.page_step(-1)
        self.assertEqual(self.w.game, GAME_A)
        self.w.back_to_library()
        self.assertIs(self.w.tabs.currentWidget(), self.w.library_page)

    def test_page_opens_on_launch_settings_after_a_failed_launch(self):
        self.w.failed_launches = {str(GAME_B)}
        self.w.open_game_page(str(GAME_B))
        self.assertEqual(self.w.page_tabs.currentIndex(), 1)
        self.w.open_game_page(str(GAME_A))
        self.assertEqual(self.w.page_tabs.currentIndex(), 0)

    def test_diagnose_warning_follows_the_failed_game(self):
        self.w.select_game(str(GAME_B))
        self.w.diag_flagged = {str(GAME_B)}         # what a launch that closed early leaves behind
        self.w.diag_follow_game()
        self.assertEqual(self.w.diag_button.property("role"), "attention")
        self.w.set_status("Beta closed 5 s after launch · click Diagnose to see why", "bad")
        self.w.select_game(str(GAME_A))
        self.assertEqual(self.w.diag_button.property("role"), "secondary")
        self.assertNotIn("Beta closed", self.w.status.text())
        self.w.select_game(str(GAME_B))
        self.assertEqual(self.w.diag_button.property("role"), "attention")
        self.w.diag_flagged.discard(str(GAME_B))   # what opening Diagnose does
        self.w.select_game(str(GAME_A))
        self.w.select_game(str(GAME_B))
        self.assertEqual(self.w.diag_button.property("role"), "secondary")

    def test_diagnose_knows_whether_a_game_runs(self):
        self.w.select_game(str(GAME_A))
        dialog = mock.Mock(result=None)
        with mock.patch.object(sys.modules[type(self.w).diagnose.__module__], "DiagnoseDialog",
                               return_value=dialog) as made, mock.patch.object(self.w, "play_now", {}):
            self.w.diagnose()
            running = made.call_args.kwargs["game_running"]
            self.assertFalse(running())
            self.w.play_now[str(GAME_B)] = time.time()           # any game, also one seen after the window opened
            self.assertTrue(running())

    def test_the_ai_is_told_what_the_default_vr_mode_means(self):
        self.w.select_game(str(GAME_A))
        with mock.patch.object(sys.modules[type(self.w).diagnose.__module__], "DiagnoseDialog",
                               return_value=mock.Mock(result=None)) as made:
            for mode, said in (("session", True), ("off", False)):
                self.w.vr_combo.setCurrentIndex(self.w.vr_combo.findData(mode))
                self.w.diagnose()
                context = made.call_args.args[6]
                self.assertIn(f"VR mode: {mode}", context)
                self.assertEqual("does not mean the game uses VR" in context, said)

    @unittest.skipUnless(v2.WINDOWS, "Windows only")
    def test_a_program_that_fails_at_once_is_reported(self):
        log = HOME / "ended.log"
        self.w.watch = {"exe": GAME_B, "key": "nobody", "t": time.time(), "seen": False}
        self.w.windows_program_ended(GAME_B, log, 0)              # handed over to another program: no failure
        self.w.watch_launch()
        self.assertIsNotNone(self.w.watch)
        self.w.windows_program_ended(GAME_B, log, 0xC0000135 - 2**32)
        self.w.watch_launch()
        self.assertIn("closed 0 s after launch", self.w.status.text())
        self.assertIn("# exit code 0xC0000135", log.read_text(encoding="utf-8"))

    def test_finished_children_are_reaped(self):
        import subprocess
        proc = v2.track(subprocess.Popen([sys.executable, "-c", ""]))
        proc.wait()
        v2.reap_children()
        self.assertNotIn(proc, v2.CHILDREN)

    def test_wheel_does_not_change_dropdowns_or_tabs(self):
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtCore import Qt

        def wheel(widget, dy=-120):                     # one notch (down by default)
            ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                             Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(widget, ev)

        self.w.show()
        self.w.tabs.setCurrentWidget(self.w.game_page)
        tabs = self.w.page_tabs
        tabs.setCurrentIndex(1)                         # Launch settings: the Runtime dropdown is visible
        combo = self.w.vr_combo if v2.WINDOWS else self.w.runtime_combo      # no Runtime dropdown on Windows
        self.assertTrue(combo.isVisible())
        self.assertGreater(combo.count(), 1)
        before = combo.currentIndex()
        wheel(combo, -120 if before < combo.count() - 1 else 120)     # toward an end that has room
        self.assertEqual(combo.currentIndex(), before)
        wheel(tabs.tabBar())
        self.assertEqual(tabs.currentIndex(), 1)

    def test_search_count_empty_state_and_esc(self):
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtCore import QEvent, Qt
        self.w.refresh_library()
        self.w.search_edit.setText("zzzz-no-such-game")
        self.assertTrue(self.w.empty_box.isVisibleTo(self.w.library_list.viewport()))
        self.assertIn("zzzz-no-such-game", self.w.empty_title.text())
        total = len(self.w.library.games)
        self.assertEqual(self.w.search_count.text(), f"0/{total}")
        esc = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        QApplication.sendEvent(self.w.search_edit, esc)
        self.assertEqual(self.w.search_edit.text(), "")
        self.assertFalse(self.w.empty_box.isVisibleTo(self.w.library_list.viewport()))

    def test_game_follows_dropdown_when_none_was_set(self):
        self.w.game = None                                   # e.g. first start: library filled by the wizard
        self.w.fill_game_combo()
        self.assertIsNotNone(self.w.game)
        self.assertEqual(str(self.w.game), self.w.game_combo.currentData())

    def test_keyboard_in_library_picks_the_game(self):
        self.w.select_game(GAME_A)
        view = self.w.library_list
        view.hasFocus = lambda: True
        item = next(view.item(i) for i in range(view.count()) if view.item(i).data(v2.Qt.UserRole) == str(GAME_B))
        view.setCurrentItem(item)
        self.assertEqual(self.w.game, GAME_B)

    def test_folder_order_and_sub_sort(self):
        self.w.library.games[str(GAME_B)]["group"] = "aaa"
        self.w.sort_combo.setCurrentIndex(self.w.sort_combo.findData("folder"))
        view = self.w.library_list

        def headers():
            return [view.item(i).text().split("   (")[0] for i in range(view.count())
                    if not view.item(i).data(v2.Qt.UserRole)]
        self.w.profiles.setdefault("ui", {})["folder_order"] = ["nov1", "aaa"]
        self.w.refresh_library()
        self.assertEqual(headers(), ["nov1", "aaa"])
        self.w.profiles["ui"]["folder_order"] = ["aaa", "nov1"]
        self.w.refresh_library()
        self.assertEqual(headers(), ["aaa", "nov1"])
        self.w.sub_combo.setCurrentIndex(self.w.sub_combo.findData("name"))       # every sub-sort runs
        for i in range(self.w.sub_combo.count()):
            self.w.sub_combo.setCurrentIndex(i)
        self.assertEqual(self.w.profiles["ui"]["sub_sort"], self.w.sub_combo.currentData())

    def test_close_saves_pending_notes(self):
        self.w.select_game(GAME_A)
        self.w.notes_edit.setPlainText("typed just before closing")
        self.w.close()
        data = json.loads((CONFIG / "library.json").read_text())
        self.assertEqual(data["games"][str(GAME_A)]["notes"], "typed just before closing")


class WindowBugs(unittest.TestCase):

    def setUp(self):
        write_profiles()
        self.w = fresh()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_enter_in_a_search_box_presses_no_button(self):
        import chira_dialogs as dialogs
        dialog = dialogs.SearchDialog(self.w)
        box = v2.QVBoxLayout(dialog)
        field, button, searches = v2.QLineEdit(), v2.QPushButton("Close"), []
        box.addWidget(field)
        box.addWidget(button)
        button.clicked.connect(dialog.accept)
        field.returnPressed.connect(lambda: searches.append(1))
        dialog.show()
        field.setFocus()
        QTest.keyClick(field, Qt.Key_Return)
        self.assertEqual((searches, dialog.result(), dialog.isVisible()), ([1], 0, True))
        dialog.close()
        for name in ("CoverPicker", "DiagnoseDialog", "SaveFinder", "AboutPagePicker"):
            self.assertTrue(issubclass(getattr(dialogs, name), dialogs.SearchDialog), name)

    def test_copying_from_a_label_leaves_out_the_break_points(self):
        import chira_dialogs as dialogs
        label = v2.WrapLabel("/a/b_c.d")
        QTest.keyClick(label, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(v2.QApplication.clipboard().text(), "/a/b_c.d")
        QTest.keyClick(label, Qt.Key_A)
        label.deleteLater()
        dialog = dialogs.SearchDialog(self.w)
        box = v2.QVBoxLayout(dialog)
        model, button = dialogs.QComboBox(), v2.QPushButton("Close")
        model.setEditable(True)
        box.addWidget(model)
        box.addWidget(button)
        button.clicked.connect(dialog.accept)
        dialog.show()
        model.setFocus()
        QTest.keyClick(model, Qt.Key_Return)
        self.assertTrue(dialog.isVisible())
        dialog.close()

    def test_a_new_cover_reaches_the_window_background(self):
        with mock.patch.object(self.w, "update_game_cover") as background:
            self.w.save_cover(self.w.library.get(GAME_A), png_bytes_for_test())
        self.addCleanup(v2.lib.cover_path(self.w.library.get(GAME_A)["path"]).unlink, missing_ok=True)
        background.assert_called()

    def test_status_text_reads_back_as_set_so_green_can_fade(self):
        text = "Ready · 3 Proton versions/found"
        with mock.patch.object(v2.QTimer, "singleShot", lambda ms, call: call()):
            self.w.set_status(text, "ok")
        self.assertEqual((self.w.status.text(), self.w.status.property("kind")), (text, "info"))

    def test_a_tag_fetch_that_finds_nothing_keeps_the_old_tags(self):
        import chira_dialogs as dialogs
        entry = self.w.library.get(GAME_A)
        entry["site_tags"] = {"Steam": ["RPG"]}

        class Now:
            def run(self, work, done):
                done({})
        with mock.patch.object(dialogs, "bridge", lambda: Now()):
            dialog = dialogs.TagDialog(self.w, [entry], [])
            dialog.fetch()
        self.assertEqual(entry["site_tags"], {"Steam": ["RPG"]})
        self.assertIn("kept", dialog.info.text())
        dialog.deleteLater()

    def test_setup_again_keeps_the_prefix_choice_and_the_look(self):
        saved, find = dict(v2.P.data), v2.ocsetup.find
        v2.P.data["setup_done"] = True
        v2.ocsetup.find = lambda: None
        self.w.scan_and_add = lambda dirs: None
        self.w.setup_ai = lambda: None

        def finish(dialog):
            dialog.scan.setChecked(False)
            keep = next(r for r, preset in dialog.looks.items() if preset is None)
            next(r for r, preset in dialog.looks.items() if preset).setChecked(True)
            keep.setChecked(True)
            self.assertEqual(self.w.theme_cfg, dialog.original_theme)
            dialog.accept()
            return dialog.result()
        try:
            for chosen in ("auto", str(HOME / "my-prefix")):
                self.w.profiles.setdefault("defaults", {})["prefix"] = chosen
                with mock.patch.object(v2.SetupWizard, "exec", finish):
                    self.w.run_setup()
                self.assertEqual(self.w.profiles["defaults"]["prefix"], chosen)
        finally:
            v2.ocsetup.find, v2.P.data = find, saved
            v2.P.save()

    def test_games_added_while_a_fetch_ends_are_fetched_next(self):
        entry = self.w.library.get(GAME_A)
        self.w.cover_later = [entry["path"]]
        asked = []
        self.w.auto_covers = lambda entries=None, **k: asked.append([e["path"] for e in entries])
        self.w.cover_job, self.w.cover_accepting = True, False
        self.w.cover_cancel, self.w.cover_lock = __import__("threading").Event(), __import__("threading").Lock()
        self.w.cover_queue, self.w.cover_pending = [], {}
        self.w.cover_stats = {"wanted_covers": 0, "covers": 0, "wanted_tags": 0, "tagged": 0,
                              "done": 0, "total": 0}
        self.w.cover_restart = False
        with mock.patch.object(__import__("chira_ui_library").QTimer, "singleShot", lambda ms, call: call()):
            self.w.cover_all_done()
        self.assertEqual(asked, [[entry["path"]]])


class LaunchButton(unittest.TestCase):
    """launch() with subprocess.Popen replaced: checks the command and environment it would start."""

    def setUp(self):
        write_profiles()
        self.w = fresh()
        self.calls = []
        test = self

        class FakePopen:
            pid = 999999

            def __init__(self, cmd, **kw):
                test.calls.append((cmd, kw))

            def poll(self):
                return None

        self.real = v2.subprocess.Popen
        import chira_launch
        self.mod = chira_launch
        chira_launch.subprocess.Popen = FakePopen

    def tearDown(self):
        self.mod.subprocess.Popen = self.real
        self.w.close()

    @linux_only
    def test_launch_game_env(self):
        (GAME_B.parent / "winhttp.dll").write_bytes(b"")
        (GAME_B.parent / "doorstop_config.ini").write_text("")
        self.w.select_game(GAME_B)
        self.assertEqual(self.w.vr_combo.currentData(), "session")    # existing profile: migrated
        self.w.vr_combo.setCurrentIndex(self.w.vr_combo.findData("off"))
        self.w.options_edit.setText('WINEDLLOVERRIDES="iyuv_32=d" %command%')
        self.w.launch_game()
        cmd, kw = self.calls[-1]
        self.assertEqual(cmd[1:], ["run", str(GAME_B)])
        env = kw["env"]
        self.assertEqual(env["WINEDLLOVERRIDES"], "iyuv_32=d;winhttp=n,b")
        self.assertTrue(env["XR_RUNTIME_JSON"].startswith("/nonexistent"))    # VR Off blocks the session VR
        prof = json.loads(PROFILES.read_text())["games"][str(GAME_B)]
        self.assertEqual(prof["auto_prefix"], str(v2.dedicated_prefix(GAME_B)))   # fixed once used
        self.assertEqual(env["STEAM_COMPAT_DATA_PATH"], prof["auto_prefix"])

    @linux_only
    def test_tool_exe_gets_windows_path(self):
        tool = HOME / "tools" / "Luna Translator" / "Luna.exe"
        tool.parent.mkdir(parents=True, exist_ok=True)
        tool.write_bytes(b"MZ")
        self.w.select_game(GAME_B)
        self.w.tools()[:] = [v2.core.clean_tool({"path": str(tool), "args": '--attach "{game}"'})]
        self.w.update_tools()
        self.assertEqual(self.w.tools_button.text(), "Luna")
        self.w.tools_button.click()                      # one tool: the button runs it
        cmd, kw = self.calls[-1]
        self.assertEqual(cmd[-2:], ["--attach", "Z:" + str(GAME_B).replace("/", "\\")])
        self.assertEqual(kw["cwd"], str(tool.parent))
        self.assertEqual(kw["env"]["STEAM_COMPAT_DATA_PATH"], str(v2.dedicated_prefix(GAME_B)))

    @linux_only
    def test_tool_in_shared_prefix_and_menu(self):
        mtool = HOME / "tools" / "MTool" / "MTool.exe"
        mtool.parent.mkdir(parents=True, exist_ok=True)
        mtool.write_bytes(b"MZ")
        self.w.select_game(GAME_B)
        self.w.tools()[:] = [v2.core.clean_tool({"path": str(HOME / "tools" / "x.exe")}),
                             v2.core.clean_tool({"name": "MTool", "path": str(mtool), "prefix": "shared"})]
        self.w.update_tools()
        self.assertEqual(self.w.tools_button.text(), "Tools")
        actions = self.w.tools_button.menu().actions()
        self.assertEqual([a.text() for a in actions], ["x", "MTool"])
        actions[1].trigger()
        cmd, kw = self.calls[-1]
        self.assertEqual(kw["env"]["STEAM_COMPAT_DATA_PATH"], str(v2.P.shared_prefix))
        self.assertEqual(kw["cwd"], str(mtool.parent))



class JapaneseLocale(unittest.TestCase):
    """Windows: a ticked Japanese locale that Locale Emulator can't give is asked about, not left out quietly."""

    def launch(self, answer, skipped="Locale Emulator is not set up"):
        write_profiles()
        w = fresh()
        self.addCleanup(w.close)
        exe = HOME / "jp" / "g.exe"
        exe.parent.mkdir(exist_ok=True)
        exe.write_bytes(b"MZ")
        plan = {"command": ["true"], "env": {}, "cwd": str(HOME), "runtime_label": "x", "error": None,
                "notes": ["why"], "jp_skipped": skipped}
        module = sys.modules["chira_launch"]
        started = mock.Mock(pid=1)
        w.game = exe
        w.jp_cb.setChecked(True)
        with mock.patch.object(module.core, "build_launch", return_value=plan), \
                mock.patch.object(module, "ask_locale", return_value=answer) as asked, \
                mock.patch.object(module, "track"), mock.patch.object(w, "prefix_guard", return_value=True), \
                mock.patch.object(module.win, "start", return_value=started) as start, \
                mock.patch.object(module.subprocess, "Popen", return_value=started) as popen, \
                mock.patch.object(w, "check_running"), mock.patch.object(w, "jp_locale_ok", return_value=True):
            w.launch(exe, "Launched")
        return asked, start.called or popen.called, module.log_file(exe)

    def test_no_leaves_the_game_alone(self):
        asked, started, _log = self.launch(None)
        self.assertIn("why", asked.call_args[0][1])
        self.assertFalse(started)

    def test_yes_starts_it_and_the_log_says_it_was_skipped(self):
        asked, started, log = self.launch("start")
        self.assertTrue(asked.called and started)
        self.assertIn("jp=skipped (Locale Emulator is not set up)", log.read_text(encoding="utf-8"))

    def test_after_the_download_the_game_starts(self):
        w = fresh()
        self.addCleanup(w.close)
        saved = dict(v2.P.data)
        self.addCleanup(lambda: setattr(v2.P, "data", saved))
        started = []
        with mock.patch.object(v2.P, "save"):
            w.locale_emulator_ready(RuntimeError("no network"), lambda: started.append(1))
            self.assertIn("no network", w.status.text())
            self.assertEqual(started, [])
            w.locale_emulator_ready(GAME_A, lambda: started.append(1))
        self.assertEqual((started, v2.P.data["locale_emulator"]), ([1], str(GAME_A)))

    def test_nothing_is_asked_when_it_works_or_can_never_work(self):
        for reason in ("", "64-bit game"):
            asked, started, _log = self.launch(None, reason)
            self.assertFalse(asked.called)
            self.assertTrue(started)


class ToolButtonSettings(unittest.TestCase):

    def setUp(self):
        write_profiles()
        self.w = fresh()

    def tearDown(self):
        v2.ToolDialog.exec = v2.QDialog.exec
        self.w.close()
        self.w.deleteLater()

    def add(self, path, name="", prefix="game"):
        def fake_exec(d):
            d.path.edit.setText(path)
            d.name.setText(name)
            d.where.setCurrentIndex(d.where.findData(prefix))
            return v2.QDialog.Accepted
        v2.ToolDialog.exec = fake_exec
        self.w.tool_actions["add"].click()

    def test_add_move_remove(self):
        self.assertFalse(self.w.tools_button.isVisibleTo(self.w))      # no tools: no button
        self.add("/t/MTool.exe", prefix="shared")
        self.assertEqual(self.w.tools_button.text(), "MTool")
        self.add("/t/Luna.exe", name="Luna")
        self.assertEqual(self.w.tools_button.text(), "Tools")
        self.assertEqual(self.w.tools_list.currentRow(), 1)
        self.w.tool_actions["up"].click()
        saved = json.loads(PROFILES.read_text())["ui"]["tools"]
        self.assertEqual([t["name"] for t in saved], ["Luna", "MTool"])
        self.assertEqual(saved[1]["prefix"], "shared")
        self.w.tools_list.setCurrentRow(0)
        self.w.tool_actions["remove"].click()          # ask() answers yes in these tests
        self.assertEqual([t["name"] for t in self.w.tools()], ["MTool"])
        self.assertEqual(self.w.tools_button.menu(), None)

    def test_dialog_needs_a_program(self):
        d = v2.ToolDialog(self.w)
        self.assertFalse(d.ok.isEnabled())
        d.path.edit.setText("/t/run.sh")
        self.assertTrue(d.ok.isEnabled())
        self.assertFalse(d.where.isEnabled())          # a Linux program has no prefix
        self.assertEqual(d.values()["name"], "run")
        d.deleteLater()

class SetupWizardFlows(unittest.TestCase):
    """The first-run wizard driven through its own buttons; exec() is replaced so nothing blocks."""

    def setUp(self):
        close_leftover_windows()
        write_profiles()
        self.saved = dict(v2.P.data)
        v2.P.data["setup_done"] = False
        self.real_find = v2.ocsetup.find
        v2.ocsetup.find = lambda: None              # as if opencode is not installed (PATH is the real one)
        models = mock.patch("chira_localai.models", lambda: [])          # never this PC's own Ollama
        models.start()
        self.addCleanup(models.stop)
        self.w = fresh()
        self.scanned = []
        self.ai_setups = []
        self.w.scan_and_add = lambda dirs: self.scanned.append(list(dirs))
        self.w.setup_ai = lambda: self.ai_setups.append(self.scanned[:])     # no download; was it before the scan?

    def tearDown(self):
        v2.ocsetup.find = self.real_find
        v2.SetupWizard.exec = v2.QDialog.exec
        v2.P.data = self.saved
        v2.P.save()
        self.w.close()
        self.w.deleteLater()

    def drive(self, steps):
        def fake_exec(dialog):
            steps(dialog)
            return dialog.result()
        v2.SetupWizard.exec = fake_exec
        self.w.run_setup()

    def test_finish_saves_every_answer_and_scans(self):
        def steps(d):
            self.assertEqual(d.step.text(), f"Step 1 of {d.pages.count()}")
            self.assertFalse(d.back.isEnabled())
            d.next.click()
            d.back.click()
            self.assertEqual(d.pages.currentIndex(), 0)
            while not d.pages.currentWidget().isAncestorOf(d.nsfw):
                if d.pages.currentWidget().isAncestorOf(d.auto_mode):
                    d.auto_mode.setChecked(True)
                d.next.click()
            d.nsfw.setChecked(True)
            d.private.setChecked(False)
            d.next.click()
            self.assertEqual(d.next.text(), "Finish")
            self.assertFalse(d.ai.isChecked())      # opt-in: it downloads
            d.next.click()
        self.drive(steps)
        self.assertTrue(v2.P.data["setup_done"])
        self.assertTrue(json.loads((CONFIG / "settings-v2.json").read_text())["setup_done"])
        profiles = json.loads(PROFILES.read_text())
        if not v2.WINDOWS:                      # no prefixes there: nothing was asked
            self.assertEqual(profiles["defaults"]["prefix"], "auto")
        self.assertEqual(profiles["ui"]["theme"]["color_window"].lower(),
                         v2.theme.preset_theme("cherry")["color_window"].lower())     # the preselected Cherry look
        self.assertTrue(profiles["ui"]["theme"]["colors_enabled"])
        self.assertTrue(profiles["ui"]["nsfw_sources"])
        self.assertFalse(profiles["ui"]["private_browser"])
        self.assertEqual(self.scanned, [[HOME / "Games"]])
        self.assertEqual(self.ai_setups, [])

    def test_ai_ticked_sets_it_up_before_the_scan(self):
        def steps(d):
            for _ in range(d.pages.count() - 1):
                d.next.click()
            self.assertFalse(d.ai.isHidden())
            d.use_opencode.click()
            self.assertTrue(d.ai.isChecked())
            d.next.click()
        self.drive(steps)
        self.assertEqual(self.ai_setups, [[]])
        self.assertEqual(len(self.scanned), 1)

    def test_ai_page_when_opencode_is_installed(self):
        v2.ocsetup.find = lambda: str(HOME / "bin" / "opencode")
        dialog = v2.SetupWizard(self.w, {})
        self.assertTrue(dialog.ai.isHidden())
        self.assertFalse(dialog.values()["ai"])
        texts = [lab.text() for lab in dialog.pages.widget(dialog.pages.count() - 1).findChildren(v2.QLabel)]
        self.assertTrue(any("Ask AI is ready" in t for t in texts), texts)
        dialog.deleteLater()

    def test_closing_keeps_safe_defaults_and_asks_again(self):
        def steps(d):
            d.nsfw.setChecked(True)      # ticked, but the wizard is closed: not saved
            d.next.click()
            d.reject()
        self.drive(steps)
        self.assertFalse(v2.P.data["setup_done"])
        self.assertFalse(json.loads(PROFILES.read_text())["ui"]["nsfw_sources"])
        self.assertEqual(self.scanned, [])

    @linux_only
    def test_no_proton_page_names_the_installed_steam(self):
        dialog = v2.SetupWizard(self.w, {})
        texts = [lab.text() for lab in dialog.pages.widget(3).findChildren(v2.QLabel)]
        self.assertTrue(any(v2.short_path(v2.STEAM_DIR / "compatibilitytools.d") in t for t in texts), texts)
        dialog.deleteLater()

    def pick_language(self, d, code):
        d.languages.setCurrentRow(next(i for i in range(d.languages.count())
                                       if d.languages.item(i).data(v2.Qt.UserRole) == code))

    def test_language_is_the_first_step_with_flags(self):
        with mock.patch("chira_i18n.available", lambda: ["en", "de", "ja"]):
            dialog = v2.SetupWizard(self.w, {})
        texts = [dialog.languages.item(i).text() for i in range(dialog.languages.count())]
        self.assertEqual(texts, ["🇬🇧  English", "🇩🇪  Deutsch", "🇯🇵  日本語"])
        self.assertIs(dialog.pages.currentWidget(), dialog.pages.widget(0))
        self.assertTrue(dialog.pages.widget(0).isAncestorOf(dialog.languages))
        dialog.deleteLater()

    def test_the_system_language_is_preselected_on_a_first_start(self):
        import chira_i18n as i18n
        with mock.patch.object(i18n, "system_language", lambda: "ja"), mock.patch.object(i18n, "_ui", lambda: {}):
            wanted = i18n.language()
        with mock.patch("chira_i18n.shown", wanted), mock.patch("chira_i18n.available", lambda: ["en", "de", "ja"]):
            dialog = v2.SetupWizard(self.w, {})
        self.assertEqual(dialog.languages.currentItem().data(v2.Qt.UserRole), "ja")
        dialog.deleteLater()

    def test_picking_another_language_says_it_will_restart(self):
        with mock.patch("chira_i18n.shown", "en"), mock.patch("chira_i18n.available", lambda: ["en", "de"]):
            d = v2.SetupWizard(self.w, {})
            self.assertTrue(d.language_note.isHidden())
            self.assertEqual(d.next.text(), "Next")
            self.pick_language(d, "de")
            self.assertFalse(d.language_note.isHidden())
            self.assertIn("restart", d.language_note.text())
            self.assertIn("setup will continue", d.language_note.text())
            self.assertEqual(d.next.text(), "Restart and continue")
            self.pick_language(d, "en")
            self.assertTrue(d.language_note.isHidden())
            self.assertEqual(d.next.text(), "Next")
        d.deleteLater()

    def test_another_language_restarts_back_into_the_language_step(self):
        def steps(d):
            self.pick_language(d, "de")
            d.next.click()
            self.assertEqual(d.restart_for, "de")
        with mock.patch("chira_i18n.available", lambda: ["en", "de"]), \
                mock.patch.object(self.w, "restart_app") as restart:
            self.drive(steps)
        restart.assert_called_once()
        ui = json.loads(PROFILES.read_text())["ui"]
        self.assertEqual((ui["language"], ui["setup_resume"]), ("de", True))
        self.assertFalse(v2.P.data["setup_done"])
        self.assertEqual(self.scanned, [])

        def resumed(d):
            self.assertEqual(d.pages.currentIndex(), 0)          # a misclick can still be undone here
            self.assertFalse(d.language_note.isHidden())
            self.assertIn("pick again", d.language_note.text())
            d.reject()
        self.drive(resumed)
        self.assertNotIn("setup_resume", json.loads(PROFILES.read_text())["ui"])

    def finish_on_the_ai_page(self, choose=lambda d: None):
        def steps(d):
            while d.pages.currentIndex() < d.pages.count() - 1:
                d.next.click()
            d.show_models(["ollama/a:1b", "ollama/b:2b"])
            choose(d)
            d.next.click()
        self.drive(steps)
        return {k: v for k, v in json.loads(PROFILES.read_text())["ui"].items() if k.startswith("ai_")}

    def test_a_local_model_picked_in_setup_is_what_ask_ai_opens_with(self):
        self.w.profiles["ui"]["ai_model"] = "opencode/x"

        def local(d):
            d.ai.setChecked(True)
            d.use_local.setChecked(True)
            d.local_models.setCurrentIndex(1)
        picked = {"ai_model": "opencode/x", "ai_local_model": "ollama/b:2b", "ai_use_local": True}
        self.assertEqual(self.finish_on_the_ai_page(local), picked)
        self.assertEqual(self.ai_setups, [])                 # opencode is not needed then
        self.assertEqual(self.finish_on_the_ai_page(), picked)                   # setup again, nothing touched
        back = self.finish_on_the_ai_page(lambda d: d.use_opencode.setChecked(True))
        self.assertEqual(back, {**picked, "ai_use_local": False})

    def choose_gemma(self, outcome, here=False):
        gemma = v2.gemma
        self.opened = []

        def run(dialog):
            self.opened.append((v2.P.data["setup_done"], self.scanned[:]))
            return outcome
        with mock.patch.object(v2.GemmaDialog, "run", run), mock.patch.object(gemma, "installed", lambda: here):
            return self.finish_on_the_ai_page(lambda d: (d.show_gemma((here, "", {"name": "RX", "vram": 8 * 2**30})),
                                                         d.use_gemma.click()))

    def test_gemma_is_the_choice_only_after_its_download(self):
        before = {"ai_local_model": "ollama/b:2b", "ai_use_local": True}
        self.w.profiles["ui"].update(before)
        self.assertEqual(self.choose_gemma(False), before)                # cancelled or failed
        self.assertEqual(self.opened, [(True, [])])                       # after Finish, before the scan's window
        self.assertEqual(self.ai_setups, [])
        chosen = {"ai_local_model": v2.gemma.MODEL, "ai_use_local": True}
        self.assertEqual(self.choose_gemma(True), chosen)
        self.assertEqual(self.choose_gemma(None, here=True), chosen)
        self.assertEqual(self.opened, [])                                 # already there: nothing to download

    def test_gemma_can_be_deleted_in_settings_but_not_while_it_works(self):
        self.w.profiles["ui"].update(ai_local_model=v2.gemma.MODEL, ai_use_local=True, ai_model="opencode/x")
        with mock.patch.object(v2.gemma, "remove") as remove, mock.patch.object(v2, "ask", return_value=True) as asked:
            self.w.remove_gemma()                                         # nothing downloaded
            asked.assert_not_called()
            with mock.patch.object(v2.gemma, "left_over", lambda: True):      # also a half download
                with v2.localai.GEMMA_BUSY:
                    self.w.remove_gemma()
                remove.assert_not_called()
                self.assertIn("still working", self.w.status.text())
                asked.return_value = False
                self.w.remove_gemma()
                remove.assert_not_called()
                asked.return_value = True
                self.w.remove_gemma()
                remove.assert_called_once_with()
                self.assertFalse(v2.localai.GEMMA_BUSY.locked())
                ui = json.loads(PROFILES.read_text())["ui"]
                self.assertEqual((ui.get("ai_local_model"), ui["ai_use_local"], ui["ai_model"]), (None, False, "opencode/x"))
                remove.side_effect = OSError("in use")
                self.w.remove_gemma()
                self.assertIn("in use", self.w.status.text())
                self.assertFalse(v2.localai.GEMMA_BUSY.locked())

    def test_setup_without_an_ai_choice_saves_none(self):
        self.assertEqual(self.finish_on_the_ai_page(), {})

    def test_an_update_during_a_game_waits_until_chira_is_closed_on_windows(self):
        self.w.play_now = {"/games/a.exe": 1}
        dialog = mock.Mock(restart_path=Path("/x/setup.exe"))
        dialog.exec.return_value = v2.QDialog.Accepted
        with mock.patch.object(v2, "UpdateDialog", return_value=dialog), mock.patch.object(v2, "WINDOWS", True), \
                mock.patch.object(self.w, "close") as close:
            self.w.check_updates()
        self.w.play_now = {}
        close.assert_not_called()
        self.assertEqual(self.w.restart_into[0], str(Path("/x/setup.exe")))
        self.assertNotIn("/RELAUNCH=1", self.w.restart_into)            # the user closed Chira: it stays closed
        self.w.restart_into = None

    def test_the_last_runs_exit_code_stays_out_of_the_new_log(self):
        log = HOME / "again.log"
        log.write_text("new run\n")
        old, new = object(), object()
        self.w.log_runs[log] = new
        self.w.watch = {"exe": GAME_B, "key": "k", "t": 0, "seen": False}
        self.w.windows_program_ended(GAME_B, log, 5, old)
        self.assertEqual((log.read_text(), self.w.watch["seen"]), ("new run\n", False))
        self.w.windows_program_ended(GAME_B, log, 5, new)
        self.assertIn("# exit code 0x00000005", log.read_text())
        self.assertTrue(self.w.watch["seen"])
        self.w.watch = None

    def test_no_language_switch_is_saved_while_a_game_is_running(self):
        def steps(d):
            self.pick_language(d, "de")
            d.next.click()
        self.w.play_now = {"/games/a.exe": 1}
        with mock.patch("chira_i18n.available", lambda: ["en", "de"]), \
                mock.patch.object(self.w, "close") as close:
            self.drive(steps)
        self.w.play_now = {}
        close.assert_not_called()
        self.assertNotIn("setup_resume", self.w.profiles["ui"])
        self.assertNotEqual(self.w.profiles["ui"].get("language"), "de")

    def test_finishing_in_the_running_language_drops_a_pending_one(self):
        self.w.profiles.setdefault("ui", {})["language"] = "de"      # picked in Settings, never restarted

        def steps(d):
            for _ in range(d.pages.count()):
                d.next.click()
        with mock.patch("chira_i18n.shown", "en"), mock.patch("chira_i18n.available", lambda: ["en", "de"]):
            self.drive(steps)
        self.assertEqual(json.loads(PROFILES.read_text())["ui"]["language"], "en")

    def test_keeping_the_language_does_not_restart(self):
        def steps(d):
            d.next.click()
            self.assertIsNone(d.restart_for)
            self.assertEqual(d.pages.currentIndex(), 1)
            d.reject()
        with mock.patch.object(self.w, "restart_app") as restart:
            self.drive(steps)
        restart.assert_not_called()

    def test_short_path_of_a_games_folder_is_not_a_dot(self):
        v2.P.data["games_dirs"] = [str(HOME / "Games")]
        self.assertEqual(v2.short_path(HOME / "Games"), os.path.join("~", "Games"))
        self.assertEqual(v2.short_path(GAME_A), os.path.join("nov1", "Alpha", "Alpha.exe"))


if __name__ == "__main__":
    unittest.main()
