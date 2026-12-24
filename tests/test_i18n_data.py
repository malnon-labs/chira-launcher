"""A translation changes what is on screen and nothing else: folder names, patterns, searches, saved values
and what is sent to the AI or a bug report stay the same."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _env import HOME, ROOT  # noqa: F401  (throwaway HOME first)

SCRIPT = r'''
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + "/tests")
from _env import HOME
import chira_i18n
if sys.argv[2] == "marked":
    class Marking:
        def translate(self, context, text):
            return "⟦" + text + "⟧"
    chira_i18n._translator = Marking()
import chira_diagnose as diag, chira_saveinstall as si, chira_saves as saves, chira_savepaths as sp
from chira_ui_library import user_folders

folder = Path(sys.argv[3])
entry = {"path": str(folder / "g" / "Game.exe"), "name": "Zorblax"}
(folder / "g" / "www" / "save").mkdir(parents=True)
(folder / "g" / "Game.exe").write_bytes(b"MZ")
found = sp.locate(entry, use_manifest=False)
reviews = [{"name": "Zorblax", "notes": "good", "engine": "Unity", "play_time": "1 h", "sessions": 2, "rating": 0,
            "first_played": 0, "last_played": 1700000000, "path": "x", "tags": ["a"]}]
exports = {}
import chira_common as common
for ext in (".md", ".txt", ".html"):
    common.export_reviews(folder / ("r" + ext), reviews)
    exports[ext] = (folder / ("r" + ext)).read_text(encoding="utf-8")
print(json.dumps({
    "exports": exports,
    "searches": saves.browser_searches("Zorblax", "Zorblax", "ゾ"),
    "places": [str(p) for p, _, _ in found],
    "patterns": [[p[0]] for p in diag.PATTERNS], "dll": [p[0] for p in diag.DLL_ADVICE],
    "titles": [list(p[1:]) for p in diag.PATTERNS],
    "cleaned": [diag.clean_line(x) for x in ("err:x: bad value", "; starting debugger...", "(thread 1a) boom")],
    "saves": [[pattern, list(rels), label] for pattern, rels, label in si.SAVE_PATTERNS], "any": si.ANY,
    "family": [si._family(x) for x in ("RPG Maker MV/MZ", "Unity (Mono)", "Ren'Py")],
    "folders": sorted(str(p) for p in user_folders()),
}))
'''

CODE_LIKE = re.compile(r"\*\.\w|\\[bdsSw]|\(\?|\[\^|^[a-z-]+: [^ ]+;|^(Downloads|Desktop|Documents|Music|Pictures|"
                       r"Videos|Players|Worlds|AI translation)$|\b(font-weight|background|padding):")


class TheTemplateIsComplete(unittest.TestCase):
    """A translator sees every text: in chira_template.ts, and written so that lupdate can find it."""

    def setUp(self):
        import xml.etree.ElementTree as ET
        tree = ET.parse(ROOT / "translations" / "chira_template.ts")
        self.template = {m.findtext("source") for m in tree.getroot().iter("message")}

    def test_every_marked_text_is_in_the_template(self):
        missing = []
        for path in sorted(ROOT.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "QT_TR_NOOP") and node.args \
                        and isinstance(node.args[0], ast.Constant) and node.args[0].value not in self.template:
                    missing.append(f"{path.name}:{node.lineno}: {node.args[0].value[:60]!r}")
        self.assertEqual(missing, [], "\n" + "\n".join(missing))

    def test_every_diagnose_finding_can_be_translated(self):
        import chira_diagnose as diag
        import chira_windiag as windiag
        texts = [advice for _, advice in diag.DLL_ADVICE + windiag.DLL_ADVICE] + list(windiag.RULE_ADVICE.values())
        texts += [t for row in windiag.EXIT_CODES.values() for t in row[:2]]
        texts += [windiag.EXTRACT, windiag.MIXED, windiag.CRASHED_IN]
        texts += [t for row in diag.PATTERNS for t in row[1:3] if t]
        texts.append(diag._dll_advice("nothing.dll"))
        self.assertEqual([t for t in texts if t not in self.template], [])


LOAD = r'''
import json, sys
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[1] + "/tests")
from _env import HOME
import xml.etree.ElementTree as ET
import chira_i18n
lost = []
for message in ET.parse(sys.argv[1] + "/translations/chira_template.ts").getroot().iter("message"):
    source = message.findtext("source")
    if chira_i18n.tr(source) != "\u27e6" + source + "\u27e7":
        lost.append(source[:60])
print(json.dumps({"shown": chira_i18n.shown, "lost": lost}))
'''


class ACompiledTranslationLoads(unittest.TestCase):
    """The way translations/README.md describes it: template -> lrelease -> the user's folder -> Settings."""

    @unittest.skipUnless(shutil.which("lrelease-qt6") or shutil.which("lrelease"), "needs Qt's lrelease")
    def test_every_text_of_the_template_is_found_at_run_time(self):
        import xml.etree.ElementTree as ET
        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / ("AppData/Roaming" if sys.platform == "win32" else ".config") / "chira"
            (config / "translations").mkdir(parents=True)
            (config / "profiles-v2.json").write_text(json.dumps({"ui": {"language": "es"}}))
            tree = ET.parse(ROOT / "translations" / "chira_template.ts")
            for message in tree.getroot().iter("message"):
                translation = message.find("translation")
                translation.text = "\u27e6" + message.findtext("source") + "\u27e7"
                translation.attrib.pop("type", None)
            tree.write(Path(home) / "es.ts", encoding="utf-8", xml_declaration=True)
            tool = shutil.which("lrelease-qt6") or shutil.which("lrelease")
            subprocess.run([tool, str(Path(home) / "es.ts"), "-qm", str(config / "translations" / "chira_es.qm")],
                           check=True, capture_output=True)
            env = {**os.environ, "CHIRA_TEST_HOME": home, "QT_QPA_PLATFORM": "offscreen"}
            result = subprocess.run([sys.executable, "-c", LOAD, str(ROOT)], capture_output=True, text=True,
                                    timeout=100, env=env)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        self.assertEqual(json.loads(result.stdout), {"shown": "es", "lost": []})


class OnlyTheScreenChanges(unittest.TestCase):

    def run_with(self, mode, folder):
        env = {k: v for k, v in os.environ.items() if k != "CHIRA_TEST_HOME"}
        env.update(QT_QPA_PLATFORM="offscreen", CHIRA_TEST_HOME=folder)
        result = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), mode, folder], capture_output=True,
                                text=True, timeout=100, env=env)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        same = result.stdout.replace(json.dumps(folder)[1:-1], "<tmp>")
        return json.loads(re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d", "<now>", same))       # the minute may change between the two

    def test_data_is_the_same_with_a_translation(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            plain, marked = (
                self.run_with(mode, str(Path(folder).resolve()))              # Windows may give a short RUNNER~1 path
                for mode, folder in (("plain", a), ("marked", b)))
        for key in plain:
            self.assertEqual(marked[key], plain[key], key)

    def test_nothing_that_looks_like_code_is_translated(self):
        found = []
        for path in sorted(ROOT.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                        and isinstance(node.args[0], ast.Constant) and CODE_LIKE.search(node.args[0].value):
                    found.append(f"{path.name}:{node.lineno}: {node.args[0].value[:60]!r}")
        self.assertEqual(found, [], "\n" + "\n".join(found))


if __name__ == "__main__":
    unittest.main()
