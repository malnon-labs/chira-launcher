"""The real Launcher window, offscreen, in a throwaway HOME with fake games and a fake Proton."""
import importlib.util
import json
import unittest
from pathlib import Path

from _env import HOME, ROOT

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
CONFIG = HOME / ".config" / "chira"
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


write_profiles()

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])
spec = importlib.util.spec_from_file_location("launcher_v2", ROOT / "launcher.py")
v2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)
v2.set_bridge(v2.Bridge())
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)     # answer every question "Yes"
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)


def fresh():
    v2.lib._backed_up.clear()
    w = v2.Launcher()
    w.auto_covers = lambda *a, **k: None            # no network
    return w


class LauncherFlows(unittest.TestCase):

    def setUp(self):
        write_profiles()
        self.w = fresh()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_startup_migrations(self):
        profiles = json.loads(PROFILES.read_text())
        self.assertEqual(profiles["games"][str(GAME_A)]["vr_mode"], "session")    # old "off" kept its meaning
        self.assertIn(str(GAME_A), self.w.library.games)
        self.assertIn(str(GAME_B), self.w.library.games)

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

    def test_delete_files_only_takes_the_game_folder(self):
        import chira_ui_library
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
        self.assertEqual(t["surface_window"].lower(), "#141a28")
        self.assertEqual(t["surface_card"].lower(), "#0e1320")
        self.assertEqual(t["border_subtle"].lower(), "#34405c")
        self.assertEqual(t["accent"].lower(), "#7db8f0")
        self.assertEqual(v2.QApplication.palette().highlight().color().name(), "#7db8f0")
        self.w.apply_theme({**self.w.theme_cfg, **v2.theme.preset_theme("system")})
        self.assertEqual(v2.theme.OVERRIDES, {})

    def test_wizard_look_page(self):
        wiz = v2.SetupWizard(self.w, {})
        self.assertEqual(wiz.look_id(), "cherry")                # first run: Cherry is preselected
        self.assertEqual(wiz.values()["look"], "cherry")
        self.assertEqual(v2.theme.OVERRIDES.get("window", "").lower(), "#3a1620")     # live preview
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

    def test_undo_restores_everything(self):
        entry = self.w.library.get(GAME_B)
        entry.update(rating=4, notes="n", play_seconds=100)
        self.w.remove_entries([entry], ask=False)
        self.w.undo_remove()
        back = self.w.library.get(GAME_B)
        self.assertEqual((back["rating"], back["notes"], back["play_seconds"]), (4, "n", 100))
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

    def test_moved_game_found_by_scan_name(self):
        self.assertTrue(self.w.same_game("/x/FAVS/Beta/Beta.exe", str(GAME_B)))
        self.assertFalse(self.w.same_game("/x/FAVS/Other/Beta.exe", str(GAME_B)))

    def test_prefix_guard_refuses_older_runtime_when_answer_no(self):
        prefix = HOME / "pfx-test"
        prefix.mkdir(exist_ok=True)
        (prefix / "version").write_text("GE-Proton11-12")       # newer than the installed 11-11
        try:
            QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
            self.assertFalse(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))
            QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
            self.assertTrue(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))
            QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
            self.assertTrue(self.w.prefix_guard(prefix, "GE-Proton11-11-x86_64"))   # asked once per session
        finally:
            QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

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

    def test_close_saves_pending_notes(self):
        self.w.select_game(GAME_A)
        self.w.notes_edit.setPlainText("typed just before closing")
        self.w.close()
        data = json.loads((CONFIG / "library.json").read_text())
        self.assertEqual(data["games"][str(GAME_A)]["notes"], "typed just before closing")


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
        self.w.tool_actions["remove"].click()          # QMessageBox.question answers Yes in these tests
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
        write_profiles()
        self.saved = dict(v2.P.data)
        v2.P.data["setup_done"] = False
        self.real_find = v2.ocsetup.find
        v2.ocsetup.find = lambda: None              # as if opencode is not installed (PATH is the real one)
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
            self.assertEqual(d.step.text(), "Step 1 of 6")
            self.assertFalse(d.back.isEnabled())
            d.next.click()
            d.back.click()
            self.assertEqual(d.pages.currentIndex(), 0)
            d.next.click()
            d.next.click()
            d.next.click()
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
        self.assertEqual(profiles["defaults"]["prefix"], "auto")
        self.assertEqual(profiles["ui"]["theme"]["color_window"], "#3A1620")     # the preselected Cherry look
        self.assertTrue(profiles["ui"]["theme"]["colors_enabled"])
        self.assertTrue(profiles["ui"]["nsfw_sources"])
        self.assertFalse(profiles["ui"]["private_browser"])
        self.assertEqual(self.scanned, [[HOME / "Games"]])
        self.assertEqual(self.ai_setups, [])

    def test_ai_ticked_sets_it_up_before_the_scan(self):
        def steps(d):
            for _ in range(5):
                d.next.click()
            self.assertFalse(d.ai.isHidden())
            d.ai.setChecked(True)
            d.next.click()
        self.drive(steps)
        self.assertEqual(self.ai_setups, [[]])
        self.assertEqual(len(self.scanned), 1)

    def test_ai_page_when_opencode_is_installed(self):
        v2.ocsetup.find = lambda: str(HOME / "bin" / "opencode")
        dialog = v2.SetupWizard(self.w, {})
        self.assertTrue(dialog.ai.isHidden())
        self.assertFalse(dialog.values()["ai"])
        texts = [lab.text() for lab in dialog.pages.widget(5).findChildren(v2.QLabel)]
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

    def test_no_proton_page_names_the_installed_steam(self):
        dialog = v2.SetupWizard(self.w, {})
        texts = [lab.text() for lab in dialog.pages.widget(2).findChildren(v2.QLabel)]
        self.assertTrue(any(v2.short_path(v2.STEAM_DIR / "compatibilitytools.d") in t for t in texts), texts)
        dialog.deleteLater()

    def test_short_path_of_a_games_folder_is_not_a_dot(self):
        v2.P.data["games_dirs"] = [str(HOME / "Games")]
        self.assertEqual(v2.short_path(HOME / "Games"), "~/Games")
        self.assertEqual(v2.short_path(GAME_A), "nov1/Alpha/Alpha.exe")


if __name__ == "__main__":
    unittest.main()
