"""The Diagnose window with a local model picked."""
import unittest
from unittest import mock

from _env import HOME
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
import chira_dialogs as d  # noqa: E402

RESULT = {"findings": [], "notes": [], "errors": [], "logs": [], "events": [], "loops": []}


class Now:
    def run(self, work, done):
        try:
            done(work())
        except Exception as error:
            done(error)

    def post(self, call):
        call()


class Dialog(unittest.TestCase):

    def setUp(self):
        self.found = [{"title": "RTP guide", "url": "https://example.org/rtp", "text": "Install the RTP."}]
        for target, name, value in ((d, "bridge", lambda: Now()), (d.ocsetup, "find", lambda: None),
                                    (d.diag, "analyze", lambda *a: RESULT),
                                    (d.localai, "models", lambda: ["ollama/gemma:2b"]),
                                    (d.localai, "search", lambda q: self.found)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ui = {"ai_disclaimer_seen": True, "ai_model": "opencode/some-free"}

    def window(self):
        w = d.DiagnoseDialog(None, HOME / "g.exe", HOME / "pfx", "Alpha", "Unity", HOME / "g.log", ui=self.ui)
        self.addCleanup(w.deleteLater)
        return w

    def ask(self, **kw):
        w = self.window()
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d.localai, "ask", **kw) as asked, \
                mock.patch.object(d, "AISetupDialog", side_effect=AssertionError("asked to set up opencode")):
            w.ask_ai()
        return w, asked

    def test_local_models_are_in_the_dropdown(self):
        w = self.window()
        self.assertIn("ollama/gemma:2b", [w.model.itemText(i) for i in range(w.model.count())])

    def test_answer_and_sources_without_opencode(self):
        w, asked = self.ask(return_value="Install the RTP first.")
        text = w.answer.toPlainText()
        self.assertIn("Install the RTP first.", text)
        self.assertIn("RTP guide", text)
        self.assertIn("Install the RTP.", asked.call_args[0][1])
        self.assertIsNone(w.local_job)

    def test_the_opencode_model_setting_is_left_alone(self):
        self.ask(return_value="x")
        self.assertEqual(self.ui["ai_model"], "opencode/some-free")
        self.assertEqual(self.ui["ai_local_model"], "ollama/gemma:2b")
        self.assertEqual(self.window().model.currentText(), "ollama/gemma:2b")

    def test_a_failure_is_shown(self):
        w, _ = self.ask(side_effect=RuntimeError("model requires more system memory"))
        self.assertIn("more system memory", w.answer.toPlainText())
        self.assertIsNone(w.local_job)

    def test_no_search_results_is_said(self):
        self.found = []
        w, _ = self.ask(return_value="A guess.")
        self.assertIn("without", w.answer.toPlainText().lower())

    def test_only_web_links_in_the_answer_open(self):
        from PySide6.QtCore import QUrl
        w = self.window()
        self.assertFalse(w.answer.openExternalLinks())
        self.assertFalse(w.answer.openLinks())
        with mock.patch.object(d, "open_private") as opened:
            for link in ("file:///tmp/evil.desktop", "smb://host/x", "evil.desktop"):
                w.answer.anchorClicked.emit(QUrl(link))
            opened.assert_not_called()
            w.answer.anchorClicked.emit(QUrl("https://example.org/fix"))
            opened.assert_called_once_with("https://example.org/fix")

    def test_an_empty_search_box_does_not_search_for_the_games_name(self):
        asked = []
        with mock.patch.object(d.localai, "search", lambda q: asked.append(q) or []):
            self.ask(return_value="x")
        self.assertEqual(len(asked), 1)
        self.assertNotIn("Alpha", asked[0])

    def test_closing_the_window_cancels(self):
        w = self.window()
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d, "bridge") as b:
            w.ask_ai()
            job = w.local_job
            w.reject()
        self.assertTrue(job.is_set())


if __name__ == "__main__":
    unittest.main()
