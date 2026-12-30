"""Every text on screen goes through tr(): with a fake translation that marks what it translated, nothing
on the main window and the main dialogs may be left unmarked."""
import ast
import os
import re
import subprocess
import sys
import unittest

from _env import HOME, ROOT  # noqa: F401  (throwaway HOME first)

SCRIPT = r'''
import importlib.util, re, sys, time
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + "/tests")
from _env import HOME, ROOT
import chira_i18n

class Marking:
    def translate(self, context, text):
        return "⟦" + text + "⟧"
chira_i18n._translator = Marking()

from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QGroupBox, QLabel, QLineEdit, QMenu,
                               QTabBar, QWidget)
app = QApplication([])
exe = HOME / "Games" / "Zorblax" / "Zorblax.exe"
exe.parent.mkdir(parents=True, exist_ok=True)
exe.write_bytes(b"MZ" + b"\0" * 4000)
spec = importlib.util.spec_from_file_location("launcher_marked", ROOT / "launcher.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
launcher.set_bridge(launcher.Bridge())
launcher.Launcher.startup_tasks = lambda self: None          # its delayed first-start steps would run in the middle of a later test
window = launcher.Launcher()
window.auto_covers = lambda *a, **k: None
window.add_to_library(exe)
entry = window.library.get(exe)
entry.update(play_count=2, play_seconds=7500, first_played=time.time() - 900, last_played=time.time() - 90)
window.select_game(exe)
window.history_page.refresh()

import chira_dialogs as d
import chira_ui_update as u

class Never:
    def run(self, work, done): pass
    def post(self, call): pass
u.bridge = d.bridge = lambda: Never()
windows = [window, d.DefaultsDialog, d.SetupWizard, d.FoldersDialog, d.SitesDialog, d.TagDialog,
           d.PlayTimeDialog, d.TagPrefsDialog, d.FolderOrderDialog, d.NameRulesDialog, d.AISetupDialog,
           d.ProtonSetupDialog, d.ToolDialog, u.UpdateDialog, u.BugReportDialog]
arguments = {"DefaultsDialog": lambda: (window, window.protons, {}, {}),
             "SitesDialog": lambda: (window, set(), set()), "FolderOrderDialog": lambda: (window, []),
             "NameRulesDialog": lambda: (window, [], [], str), "SetupWizard": lambda: (window, window.protons),
             "TagDialog": lambda: (window, [entry], []), "PlayTimeDialog": lambda: (window, entry),
             "TagPrefsDialog": lambda: (window, {}, set(), set()), "BugReportDialog": lambda: (window,)}

def texts(root):
    for w in [root] + root.findChildren(QWidget):
        yield w, w.toolTip()
        if w.isWindow():
            yield w, w.windowTitle()
        if isinstance(w, (QLabel, QAbstractButton)):
            yield w, w.text()
        if isinstance(w, QGroupBox):
            yield w, w.title()
        if isinstance(w, QLineEdit):
            yield w, w.placeholderText()
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                yield w, w.itemText(i)
        if isinstance(w, QTabBar):
            for i in range(w.count()):
                yield w, w.tabText(i)
        for action in w.actions():
            yield w, action.text()

# names: of this program, of others, of languages, sites, the game, folders; Qt translates its own buttons
NOT_TRANSLATED = re.compile(r"^(Chira Launcher|Zorblax|Proton|Proton log|System Wine|UMU-Proton|GE-Proton[-\d\w]*|Cancel|Save|OK|Close"
                            r"|Google|Bing|DuckDuckGo|Yandex|Unknown engine|Epic|GOG|Steam|Lutris|VNDB|itch\.io|SaveGame\.Pro|SaveGameDownload|Saves for Games|Ludusavi manifest|Web \(Bing\)|(PROTON_LOG=1 )?%command% -windowed|Windows)$"
                            r"|^\d\d \w{3} – \d\d \w{3} \d{4}$"      # a date range, in the language's own month names
                            r"|^[/~]|^[A-Z]:\\|^([\U0001F1E6-\U0001F1FF]{2}\s+)?(Deutsch|English|Español|Français|Italiano|Polski|Português)")
failed = []
for make in windows:
    name = getattr(make, "__name__", "Launcher")
    if isinstance(make, type):
        try:
            make = make(*arguments.get(name, lambda: (window,))())
        except TypeError as error:
            failed.append(f"{name}: cannot build: {error}")
            continue
    for widget, text in texts(make):
        plain = re.sub(r"⟦[^⟦⟧]*⟧", "", text or "")
        while "⟦" in plain and re.search(r"⟦[^⟦⟧]*⟧", plain):
            plain = re.sub(r"⟦[^⟦⟧]*⟧", "", plain)
        plain = re.sub(r"<[^>]*>|⟦|⟧|​", " ", plain)
        if re.search(r"[A-Za-z]{3,}", plain) and not NOT_TRANSLATED.search(plain.strip()):
            failed.append(f"{name}: {type(widget).__name__}: {plain.strip()[:90]!r}")
# texts that only show up in rows, cards and tooltips
import chira_common as c, chira_library as lib
built = [c.duration_text(seconds) for seconds in (5, 120, 7500, 500000)]
built += [lib.ago(t) for t in (None, time.time() - 90, time.time() - 7500, time.time() - 500000)]
built += [window.history_page.total.text(), window.page_pos.text()]
window.library.get(exe).update(play_count=0, play_seconds=0, last_played=None)
next(b for b in window.view_group.buttons() if b.property("view") == "cards").setChecked(True)
window.refresh_library()
from chira_ui_library import CARD_ROLE
for row in range(window.library_list.count()):
    data = window.library_list.item(row).data(CARD_ROLE)
    built.append((data or {}).get("bottom_right", ""))
for text in built:
    plain = text or ""
    while re.search(r"⟦[^⟦⟧]*⟧", plain):
        plain = re.sub(r"⟦[^⟦⟧]*⟧", "", plain)
    if re.search(r"(?<![A-Za-z])(min|h|d|of|ago|played|never|game|games|Not)(?![A-Za-z])", plain):
        failed.append(f"built text: {text!r}")
print("\n".join(sorted(set(failed))))
'''


class Coverage(unittest.TestCase):

    def test_no_text_is_left_untranslated(self):
        env = {k: v for k, v in os.environ.items() if k != "CHIRA_TEST_HOME"}      # its own, empty library
        env["QT_QPA_PLATFORM"] = "offscreen"
        result = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT)], capture_output=True, text=True,
                                timeout=200, env=env)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        self.assertEqual(result.stdout.strip(), "", "\n" + result.stdout)

    def test_window_calls_get_no_bare_sentences(self):
        """Menus and message boxes are built on demand and are not on screen above: read the code instead."""
        shown = {"setText", "set_status", "setToolTip", "addAction", "warning", "information", "critical", "ask",
                 "QLabel", "QPushButton", "action", "setWindowTitle", "addButton", "switch", "getOpenFileName",
                 "QCheckBox", "setPlaceholderText", "tile", "addTab", "page", "addSection", "addMenu"}
        code = re.compile(r"^(--|/|#|%)|^[A-Z0-9_]+=|::")
        bare = []
        for path in sorted(ROOT.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                if getattr(node.func, "attr", getattr(node.func, "id", "")) not in shown:
                    continue
                for arg in node.args + [k.value for k in node.keywords]:
                    if isinstance(arg, ast.Constant):
                        text = arg.value
                    elif isinstance(arg, ast.JoinedStr):
                        text = "".join(v.value for v in arg.values if isinstance(v, ast.Constant))
                    else:
                        continue
                    if isinstance(text, str) and re.search(r"[A-Za-z]{2,} [a-z]{2,}", text) and not code.match(text):
                        bare.append(f"{path.name}:{arg.lineno}: {text[:60]!r}")
        self.assertEqual(bare, [], "\n" + "\n".join(bare))


if __name__ == "__main__":
    unittest.main()
