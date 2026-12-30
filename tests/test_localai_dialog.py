"""The Diagnose window with a local model picked."""
import unittest
from unittest import mock

from _env import HOME
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication, QLabel, QWidget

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


class Window(unittest.TestCase):

    def setUp(self):
        self.found = [{"title": "RTP guide", "url": "https://example.org/rtp", "text": "Install the RTP."}]
        for target, name, value in ((d, "bridge", lambda: Now()), (d.ocsetup, "find", lambda: None),
                                    (d.diag, "analyze", lambda *a, **k: RESULT),
                                    (d.localai, "models", lambda: ["ollama/gemma:2b"]),
                                    (d.localai, "search", lambda q: self.found)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ui = {"ai_disclaimer_seen": True, "ai_model": "opencode/some-free"}

    def window(self, **kw):
        w = d.DiagnoseDialog(None, HOME / "g.exe", HOME / "pfx", "Alpha", "Unity", HOME / "g.log", ui=self.ui, **kw)
        self.addCleanup(w.deleteLater)
        return w

    def ask(self, **kw):
        w = self.window()
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d.localai, "ask", **kw) as asked, \
                mock.patch.object(d, "AISetupDialog", side_effect=AssertionError("asked to set up opencode")):
            w.ask_ai()
        return w, asked


class Dialog(Window):

    def test_the_answer_is_asked_for_in_the_interface_language(self):
        with mock.patch.object(d.i18n, "shown", "ru"):
            _w, asked = self.ask(return_value="x")
            self.assertIn("whole answer in Russian", asked.call_args[0][1])
            w = self.window()
            w.opencode = "opencode"
            w.model.setCurrentText("opencode/some-free")
            with mock.patch.object(d.subprocess, "Popen", side_effect=OSError("no")) as popen, \
                    mock.patch.object(d.ocsetup, "run_flags", return_value=[]):
                w.ask_ai()
            self.assertIn("whole answer in Russian", popen.call_args[0][0][-1])
        with mock.patch.object(d.i18n, "shown", "en"):
            _w, asked = self.ask(return_value="x")
            self.assertNotIn("whole answer in", asked.call_args[0][1])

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

    def test_no_local_model_is_asked_while_a_game_runs(self):
        w = self.window(game_running=lambda: True)
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d.localai, "ask") as asked, mock.patch.object(d.localai, "search") as searched:
            w.ask_ai()
        asked.assert_not_called()
        searched.assert_not_called()
        self.assertIsNone(w.local_job)
        self.assertIs(w.views.currentWidget(), w.answer.parentWidget())
        self.assertIn("A game is running", w.answer.toPlainText())
        self.assertTrue(w.model.isEnabled())                     # an online model can be picked at once

    def test_a_game_started_meanwhile_cancels_the_local_answer(self):
        games = []
        w = self.window(game_running=lambda: bool(games))
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d, "bridge"):
            w.ask_ai()
            job = w.local_job
            w.ai_tick()
            self.assertFalse(job.is_set())
            games.append("g.exe")
            w.tick.timeout.emit()
        self.assertTrue(job.is_set())
        self.assertIsNone(w.local_job)
        self.assertFalse(w.tick.isActive())
        self.assertIn("A game is running", w.answer.toPlainText())

    def warned(self, w):
        return w.local_warning.isVisibleTo(w.answer.parentWidget())

    def test_a_local_answer_carries_a_warning_and_an_online_one_does_not(self):
        w, _ = self.ask(return_value="Delete everything.")
        self.assertTrue(self.warned(w))
        self.assertIn("can be very wrong", w.local_warning.text())
        self.assertEqual((w.local_warning.property("role"), w.local_warning.property("kind")), ("status", "warn"))
        self.assertIn("can be very wrong", (HOME / "g.ai.md").read_text(encoding="utf-8"))      # the kept copy too
        w.views.setCurrentIndex(0)
        w.views.setCurrentIndex(1)
        self.assertTrue(self.warned(w))
        w.opencode = "opencode"
        w.model.setCurrentText("opencode/some-free")
        proc = mock.Mock(stdout=["> agent\n", "Install the RTP.\n"])
        with mock.patch.object(d.subprocess, "Popen", return_value=proc), \
                mock.patch.object(d.ocsetup, "run_flags", return_value=[]):
            w.ask_ai()
        self.assertFalse(self.warned(w))
        self.assertNotIn("very wrong", (HOME / "g.ai.md").read_text(encoding="utf-8"))

    def test_the_warning_is_there_while_the_answer_grows_and_not_after_a_failure(self):
        seen = []

        def ask(model, text, grew, stop):
            grew("Turn off")
            seen.append(self.warned(w))
            raise RuntimeError("gone")
        w = self.window()
        w.model.setCurrentText("ollama/gemma:2b")
        with mock.patch.object(d.localai, "ask", ask):
            w.ask_ai()
        self.assertEqual(seen, [True])
        self.assertFalse(self.warned(w))

    def test_nothing_in_an_answer_can_be_applied(self):
        options = ["-w"]
        w = self.window(options=(lambda: options[0], lambda text: options.__setitem__(0, text)))
        w.fix_list = ["A=1 %command%"]                       # from the launcher's own findings
        w.model.setCurrentText("ollama/gemma:2b")
        text = "Use '%command% -dx11' [Apply](fix:0) <fix:0> <a href='fix:0'>Apply</a>"
        with mock.patch.object(d.localai, "ask", return_value=text), mock.patch.object(d, "open_private") as opened:
            w.ask_ai()
            w.answer.anchorClicked.emit(QUrl("fix:0"))
        opened.assert_not_called()
        self.assertEqual((options, w.fix_list), (["-w"], ["A=1 %command%"]))

    def test_an_online_model_is_asked_while_a_game_runs(self):
        w = self.window(game_running=lambda: True)
        w.opencode = "opencode"
        w.model.setCurrentText("opencode/some-free")
        proc = mock.Mock(stdout=["> agent\n", "Install the RTP.\n"])
        with mock.patch.object(d.subprocess, "Popen", return_value=proc) as popen, \
                mock.patch.object(d.ocsetup, "run_flags", return_value=[]):
            w.ask_ai()
            w.ai_tick()
        popen.assert_called_once()
        self.assertIn("Install the RTP.", w.answer.toPlainText())


GOOD = {"name": "Radeon RX 580", "vram": 8 * 2**30}
WEAK = {"name": "GeForce GT 1030", "vram": 2 * 2**30}


class Gemma(Window):
    """The model Chira can download, in the same window."""

    def setUp(self):
        super().setUp()
        self.gpu, self.there = GOOD, False
        for name, value in (("gpu", lambda: self.gpu), ("installed", lambda: self.there)):
            patch = mock.patch.object(d.gemma, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def listed(self):
        w = self.window()
        return d.gemma.MODEL in [w.model.itemText(i) for i in range(w.model.count())]

    def test_it_is_listed_when_downloaded_or_when_the_card_is_good_enough(self):
        self.assertTrue(self.listed())
        self.gpu = WEAK
        self.assertFalse(self.listed())
        self.gpu = None
        self.assertFalse(self.listed())
        self.there = True
        self.assertTrue(self.listed())

    def pick(self, download, **kw):
        w = self.window(**kw)
        w.model.setCurrentText(d.gemma.MODEL)
        with mock.patch.object(d.GemmaDialog, "run", download) as run, \
                mock.patch.object(d.localai, "ask", return_value="An answer.") as asked:
            w.ask_ai()
        return w, run, asked

    def test_without_the_download_it_asks_first(self):
        w, _, asked = self.pick(lambda dialog: False)
        asked.assert_not_called()
        self.assertNotIn("ai_use_local", self.ui)
        w, _, asked = self.pick(lambda dialog: True)
        asked.assert_called_once()
        self.assertEqual((self.ui["ai_local_model"], self.ui["ai_use_local"]), (d.gemma.MODEL, True))
        self.assertEqual(self.ui["ai_model"], "opencode/some-free")          # AI names and search words read this
        self.assertTrue(w.local_warning.isVisibleTo(w.answer_page))
        self.there = True
        with mock.patch.object(d, "GemmaDialog", side_effect=AssertionError("asked again")):
            w.ask_ai()

    def test_a_running_game_comes_before_the_download_and_after_it(self):
        def never(dialog):
            raise AssertionError("offered a download during a game")
        w, _, asked = self.pick(never, game_running=lambda: True)
        self.assertIn("A game is running", w.answer.toPlainText())
        games = []
        w, _, asked = self.pick(lambda dialog: games.append(1) or True, game_running=lambda: bool(games))
        asked.assert_not_called()
        self.assertIn("A game is running", w.answer.toPlainText())

    def test_the_slow_first_answer_is_announced(self):
        """The graphics driver prepares the model once, over a minute without a word (72 s on an RTX 4060)."""
        seen = []
        for model in (d.gemma.MODEL, "ollama/gemma:2b"):
            w = self.window()
            w.model.setCurrentText(model)
            self.there = True
            with mock.patch.object(d.localai, "ask",
                                   side_effect=lambda *a: seen.append(w.answer.toPlainText()) or "An answer."):
                w.ask_ai()
        self.assertIn("first answer", seen[0])
        self.assertNotIn("first answer", seen[1])


class GemmaDownload(unittest.TestCase):

    def dialog(self, download, bridge=Now, **kw):
        for target, name, value in ((d, "bridge", lambda: bridge()), (d.gemma, "download", download)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        dialog = d.GemmaDialog(None, **kw)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_it_names_the_size_and_waits_for_the_button(self):
        calls = []
        dialog = self.dialog(lambda progress, stop: calls.append(1) or True)
        self.assertIn("3.1 GB", dialog.needs.text())
        self.assertIn("4 GB", dialog.needs.text())
        self.assertEqual((dialog.needs.property("role"), dialog.needs.property("kind")), ("status", "bad"))
        self.assertEqual(calls, [])
        dialog.go.click()
        self.assertEqual(calls, [1])
        self.assertTrue(dialog.downloaded)

    def test_progress_in_megabytes(self):
        seen = []

        def download(progress, stop):
            progress(1_550_000_000, 3_100_000_000)
            seen.append((dialog.state.text(), dialog.bar.value(), d.localai.GEMMA_BUSY.locked()))
            return True
        dialog = self.dialog(download)
        dialog.start()
        self.assertEqual(seen, [("Downloading… 1550 / 3100 MB", 500, True)])
        self.assertFalse(d.localai.GEMMA_BUSY.locked())

    def test_a_failure_says_so_and_can_be_tried_again(self):
        dialog = self.dialog(mock.Mock(side_effect=[RuntimeError("disk full"), True]))
        dialog.start()
        self.assertFalse(dialog.downloaded)
        self.assertIn("disk full", dialog.state.text())
        self.assertIn("keeps your earlier choice", dialog.state.text())
        dialog.go.click()
        self.assertTrue(dialog.downloaded)

    def test_cancel_stops_the_download_and_says_what_happens(self):
        waiting = []

        class Later:
            def run(self, work, done):
                waiting.append((work, done))

            def post(self, call):
                call()
        dialog = self.dialog(lambda progress, stop: not stop.is_set(), bridge=Later)
        dialog.start()
        dialog.later.click()
        self.assertTrue(dialog.is_open)                      # it still has to say how it ended
        work, done = waiting.pop()
        done(work())
        self.assertFalse(dialog.downloaded)
        self.assertIn("cancelled", dialog.state.text())
        self.assertTrue(dialog.go.isEnabled())
        dialog.start()
        dialog.reject()                                      # the window's X, or Esc
        work, done = waiting.pop()
        self.assertFalse(work())                             # it is told to stop too


class Setup(unittest.TestCase):
    """The Ask AI page of the first setup."""

    def wizard(self, models=(), ui=None, bridge=Now, opencode=None, gpu=None):
        parent = QWidget()
        parent.profiles = {"ui": ui or {}}
        for target, name, value in ((d, "bridge", lambda: bridge()), (d.ocsetup, "find", lambda: opencode),
                                    (d.localai, "models", lambda: list(models)), (d.gemma, "gpu", lambda: gpu)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        w = d.SetupWizard(parent, {})
        self.addCleanup(parent.deleteLater)
        while w.pages.currentIndex() < w.pages.count() - 1:
            w.go(1)
        return w

    def shown(self, w, widget):
        return widget.isVisibleTo(w.pages.currentWidget())

    def test_opencode_is_the_default_and_a_local_model_can_be_picked(self):
        w = self.wizard(["ollama/a:1b", "ollama/b:2b"])
        self.assertTrue(w.no_ai.isChecked())
        w.use_opencode.click()
        self.assertEqual(w.values()["local_model"], "")
        self.assertTrue(self.shown(w, w.local_models))
        self.assertFalse(self.shown(w, w.local_note))
        w.ai.setChecked(True)
        self.assertTrue(w.values()["ai"])
        w.local_models.setCurrentIndex(1)
        w.local_models.activated.emit(1)                 # picking a model picks the local choice
        self.assertTrue(w.use_local.isChecked())
        self.assertEqual((w.values()["local_model"], w.values()["ai"]), ("ollama/b:2b", False))

    def test_the_ollama_choice_only_shows_when_there_is_a_model(self):
        w = self.wizard()
        for widget in (w.use_local, w.local_models, w.local_note):
            self.assertFalse(self.shown(w, widget))
        w = self.wizard(["ollama/a:1b"])
        self.assertTrue(self.shown(w, w.use_local))
        self.assertFalse(self.shown(w, w.local_note))
        w = self.wizard([], {"ai_local_model": "ollama/b:2b", "ai_use_local": True})     # Ollama is off just now
        self.assertTrue(self.shown(w, w.use_local))

    def test_gemma_can_be_picked_with_a_good_card(self):
        w = self.wizard(gpu=GOOD)
        self.assertTrue(w.no_ai.isChecked())
        w.use_opencode.click()
        self.assertTrue(w.use_gemma.isEnabled())
        self.assertIn("Radeon RX 580, 8 GB", w.gemma_state.text())
        w.ai.setChecked(True)
        w.use_gemma.click()
        self.assertEqual((w.values()["local_model"], w.values()["ai"]), (d.gemma.MODEL, False))
        self.assertFalse(w.ai.isEnabled())
        red = [x.text() for x in w.pages.currentWidget().findChildren(QLabel) if x.property("kind") == "bad"]
        self.assertEqual(len(red), 1)
        for words in ("4 GB", "3.1 GB", "low-power", "very wrong"):
            self.assertIn(words, red[0])

    def test_gemma_is_nowhere_when_it_is_not_offered(self):
        with mock.patch.object(d.gemma, "OFFERED", False):
            w = self.wizard(gpu=GOOD)
            self.assertFalse(self.shown(w, w.use_gemma))
            self.assertFalse(self.shown(w, w.about_gemma))
            self.assertFalse(w.use_gemma.isEnabled())
            self.assertEqual(d.look_at_gemma(), (False, "none", None))

    def test_a_card_of_unknown_size_can_be_picked_and_shows_no_size(self):
        w = self.wizard(gpu={"name": "NVIDIA GeForce RTX 4060", "vram": 0})
        self.assertTrue(w.use_gemma.isEnabled())
        self.assertTrue(w.gemma_state.text().endswith("RTX 4060"), w.gemma_state.text())

    def test_the_page_is_never_too_small_for_its_text(self):
        with mock.patch.object(d, "tr", lambda text: text + " and some more words" * 3 if len(text) > 100 else text):
            w = self.wizard(["ollama/a:1b"], gpu=GOOD)
        w.show()
        # no processEvents: launchers left by earlier tests would open their first setup and wait for an answer
        for _ in range(3):
            for widget in (w, w.pages, w.pages.currentWidget()):
                if widget.layout():
                    widget.layout().activate()
        for label in w.pages.currentWidget().findChildren(QLabel):
            if label.isVisible() and label.wordWrap():
                self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()), label.text())

    def test_gemma_is_gray_with_the_reason_without_a_good_card(self):
        for gpu, reason in ((None, "No dedicated graphics card"), (WEAK, "GeForce GT 1030, 2 GB")):
            w = self.wizard(gpu=gpu)
            self.assertFalse(w.use_gemma.isEnabled())
            self.assertIn(reason, w.gemma_state.text())

    def test_the_card_is_checked_in_the_background(self):
        waiting = []

        class Later:
            def run(self, work, done):
                waiting.append((work, done))
        w = self.wizard(gpu=GOOD, bridge=Later)
        self.assertFalse(w.use_gemma.isEnabled())
        self.assertIn("Checking", w.gemma_state.text())
        for work, done in waiting:
            done(work())
        self.assertTrue(w.use_gemma.isEnabled())

    def test_gemma_chosen_before_stays_chosen(self):
        ui = {"ai_local_model": d.gemma.MODEL, "ai_use_local": True}
        for gpu in (GOOD, WEAK, None):                                       # e.g. the card's driver is gone
            w = self.wizard(["ollama/a:1b"], dict(ui), gpu=gpu)
            self.assertTrue(w.use_gemma.isChecked())
            self.assertEqual(w.values()["local_model"], d.gemma.MODEL)
            self.assertEqual(w.local_models.findText(d.gemma.MODEL), -1)     # it is not Ollama's

    def test_ollama_started_meanwhile_is_found_on_coming_back_to_the_page(self):
        w = self.wizard()
        with mock.patch.object(d.localai, "models", lambda: ["ollama/a:1b"]):
            w.go(-1)
            w.go(1)
        self.assertTrue(self.shown(w, w.use_local))
        self.assertFalse(self.shown(w, w.local_note))

    def test_the_saved_local_model_stays_chosen_also_without_ollama(self):
        ui = {"ai_local_model": "ollama/b:2b", "ai_use_local": True}
        for models in ([], ["ollama/a:1b", "ollama/b:2b"]):
            w = self.wizard(models, dict(ui))
            self.assertTrue(w.use_local.isChecked())
            self.assertEqual(w.values()["local_model"], "ollama/b:2b")

    def test_a_model_ollama_no_longer_has_is_not_offered(self):
        gone = {"ai_local_model": "ollama/gone:7b", "ai_use_local": False}
        w = self.wizard(["ollama/new:1b"], dict(gone))
        w.use_local.click()
        self.assertEqual(w.values()["local_model"], "ollama/new:1b")
        self.assertFalse(self.shown(w, w.local_note))
        self.assertEqual(self.wizard([], dict(gone)).local_models.currentText(), "ollama/gone:7b")   # Ollama is off

    def test_the_active_model_that_is_gone_stays_until_another_is_picked_and_is_named(self):
        w = self.wizard(["ollama/new:1b"], {"ai_local_model": "ollama/gone:7b", "ai_use_local": True})
        self.assertEqual(w.values()["local_model"], "ollama/gone:7b")        # an untouched page changes nothing
        self.assertTrue(self.shown(w, w.local_note))
        self.assertIn("no longer has gone:7b", w.local_note.text())
        self.assertGreaterEqual(w.local_models.findText("ollama/new:1b"), 0)

    def test_the_lookup_does_not_block_the_page_or_reach_a_closed_window(self):
        waiting = []

        class Later:
            def run(self, work, done):
                waiting.append((work, done))
        w = self.wizard(["ollama/a:1b"], bridge=Later)
        self.assertEqual(len(waiting), 2)                # Ollama and the card, only once the page is shown
        self.assertFalse(self.shown(w, w.use_local))
        w.reject()
        for work, done in waiting:
            done(work())
        self.assertEqual(w.local_models.count(), 0)


if __name__ == "__main__":
    unittest.main()
