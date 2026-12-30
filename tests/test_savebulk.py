import shutil
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

import _env  # noqa: F401  (sets HOME first)
import chira_saveinstall as sv
import chira_savebulk as bulk


class SaveBulk(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.backups, self.work = self.tmp / "backups", self.tmp / "work"
        self.work.mkdir()

    def game(self, name, engine="RPG Maker MV", saves=()):
        folder = self.tmp / name
        (folder / "www" / "save").mkdir(parents=True)
        for s in saves:
            (folder / "www" / "save" / s).write_text("mine")
        exe = folder / "Game.exe"
        exe.write_bytes(b"MZ")
        return {"name": name, "path": str(exe), "engine": engine}

    def archive(self, names):
        def download(url, dest, progress=lambda t: None):
            z = Path(dest) / "s.zip"
            with zipfile.ZipFile(z, "w") as f:
                for n in names:
                    f.writestr(n, "theirs")
            return z
        return download

    HIT = {"hits": [{"site": "x", "title": "Game save", "url": "https://x.example/p", "date": ""}],
           "errors": [], "queries": []}

    def get(self, entry, **steps):
        steps.setdefault("search", lambda e, q, p: self.HIT)
        steps.setdefault("locate", lambda e, a, p: [(Path(e["path"]).parent / "www" / "save", "engine", True)])
        return bulk.get_one(entry, None, self.backups, self.work, **steps)

    def test_installs_when_everything_is_clear(self):
        entry = self.game("A")
        r = self.get(entry, download=self.archive(["Save/file1.rpgsave"]))
        self.assertEqual(r.status, bulk.INSTALLED)
        self.assertEqual((Path(entry["path"]).parent / "www/save/file1.rpgsave").read_text(), "theirs")
        self.assertEqual(sv.undo(r.backup), 1)
        self.assertEqual(list(self.work.iterdir()), [])          # work folder tidied up

    def test_existing_saves_are_left_alone(self):
        entry = self.game("A", saves=["file1.rpgsave"])
        r = self.get(entry, download=self.archive(["file1.rpgsave"]))
        self.assertEqual(r.status, bulk.SKIPPED)
        self.assertEqual((Path(entry["path"]).parent / "www/save/file1.rpgsave").read_text(), "mine")
        r = self.get(entry, download=self.archive(["file1.rpgsave"]), skip_existing=False)
        self.assertEqual(r.status, bulk.INSTALLED)

    def test_no_hit_needs_the_user(self):
        r = self.get(self.game("A"), search=lambda e, q, p: {"hits": [], "errors": [], "queries": []})
        self.assertEqual(r.status, bulk.NEEDS_YOU)

    def test_a_site_that_failed_is_not_reported_as_no_save(self):
        r = self.get(self.game("A"), search=lambda e, q, p: {"hits": [], "queries": [],
                                                              "errors": ["SaveGame.Pro: HTTP Error 429"]})
        self.assertIn("429", r.reason)

    def test_browser_host_needs_the_user_and_the_next_hit_is_tried(self):
        calls = []

        def download(url, dest, progress=lambda t: None):
            calls.append(url)
            if len(calls) == 1:
                raise sv.NeedsBrowser("captcha")
            return self.archive(["a.rpgsave"])(url, dest)
        hits = {"hits": self.HIT["hits"] * 2, "errors": [], "queries": []}
        hits["hits"] = [{**h, "url": f"https://x.example/{n}"} for n, h in enumerate(hits["hits"])]
        r = self.get(self.game("A"), search=lambda e, q, p: hits, download=download)
        self.assertEqual((r.status, len(calls)), (bulk.INSTALLED, 2))

        def blocked(url, dest, progress=lambda t: None):
            raise sv.NeedsBrowser("captcha")
        r = self.get(self.game("B"), download=blocked)
        self.assertEqual((r.status, r.reason), (bulk.NEEDS_YOU, "captcha"))

    def test_unknown_folder_and_other_engine_need_the_user(self):
        entry = self.game("A")
        r = self.get(entry, download=self.archive(["a.rpgsave"]), locate=lambda e, a, p: [])
        self.assertEqual(r.status, bulk.INSTALLED)       # www/save exists: the engine says where
        entry = self.game("B", engine="Unity")
        r = self.get(entry, download=self.archive(["a.rpgsave"]))
        self.assertEqual(r.status, bulk.NEEDS_YOU)
        self.assertFalse(any((Path(entry["path"]).parent / "www/save").iterdir()))

    def test_run_goes_on_after_a_failure_and_can_be_stopped(self):
        a, b = self.game("A"), self.game("B")
        seen = []

        def search(e, q, p):
            if e["name"] == "A":
                raise OSError("down")
            return self.HIT
        results = bulk.run([(a, None), (b, None)], self.backups, self.work, lambda n, x: seen.append(n), pause=0,
                           search=search, download=self.archive(["a.rpgsave"]),
                           locate=lambda e, ap, p: [(Path(e["path"]).parent / "www" / "save", "x", True)])
        self.assertEqual([r.status for r in results], [bulk.NEEDS_YOU, bulk.INSTALLED])
        results = bulk.run([(a, None)], self.backups, self.work, lambda n, x: None, is_open=lambda: False)
        self.assertEqual(results[0].status, bulk.NOT_TRIED)

    def test_a_job_runs_in_the_background_and_is_kept_between_sessions(self):
        import queue
        a, b = self.game("A"), self.game("B")
        posted = queue.Queue()
        job = bulk.Job([(a, None), (b, None)])
        seen = []
        job.listeners.append(seen.append)
        job.start(self.backups, self.work, posted.put, pause=0, search=lambda e, q, p: self.HIT,
                  download=self.archive(["a.rpgsave"]),
                  locate=lambda e, ap, p: [(Path(e["path"]).parent / "www" / "save", "x", True)])
        while not job.finished:                      # the GUI thread: runs what the worker posts
            posted.get(timeout=10)()
        self.assertEqual(job.counts()["installed"], 2)
        self.assertFalse(job.running)
        self.assertIn(0, seen)
        path = self.tmp / "last.json"
        bulk.save_job(job, path)
        import json
        again = bulk.load_job(path, None, {a["path"]: a}.get, lambda e: None)
        self.assertEqual([r.status for r in again.results], ["installed"])        # B is gone from the library
        self.assertEqual(again.results[0].backup, job.results[0].backup)
        self.assertIsNone(again.scope)                    # the whole library
        self.assertTrue(again.finished)

    def test_the_last_run_of_each_folder_is_kept(self):
        import json
        a, b = self.game("A"), self.game("B")
        path = self.tmp / "last.json"
        for scope, entry in ((None, a), ("nov1", b)):
            job = bulk.Job([(entry, None)], scope=scope)
            job.results, job.finished = [bulk.Result(bulk.NEEDS_YOU, "x")], True
            bulk.save_job(job, path)
        entries = {a["path"]: a, b["path"]: b}.get
        self.assertEqual(bulk.last_scope(path), "nov1")
        whole = bulk.load_job(path, None, entries, lambda e: None)
        self.assertEqual([e["name"] for e, _ in whole.jobs], ["A"])
        folder = bulk.load_job(path, "nov1", entries, lambda e: None)
        self.assertEqual([e["name"] for e, _ in folder.jobs], ["B"])
        self.assertFalse(bulk.load_job(path, "other", entries, lambda e: None).jobs)
        path.write_text(json.dumps({"games": [{"path": a["path"], "status": "installed"}]}))   # the old format
        self.assertEqual(len(bulk.load_job(path, None, entries, lambda e: None).jobs), 1)

    def test_a_crashed_run_says_why_and_is_not_kept(self):
        import queue
        posted = queue.Queue()
        job = bulk.Job([(self.game("A"), None)])
        with mock.patch.object(bulk, "run", side_effect=OSError("disk full")):
            job.start(self.backups, self.work, posted.put)
            while not job.finished:
                posted.get(timeout=10)()
        self.assertIn("disk full", str(job.error))
        path = self.tmp / "last.json"
        bulk.save_job(job, path)
        self.assertFalse(path.exists())

    def test_results_handed_over_at_quit_are_not_lost(self):
        job = bulk.Job([(self.game("A"), None)])
        job.arrived = {0: bulk.Result(bulk.INSTALLED, count=1)}     # posted, never run: the window closed
        job.flush()
        self.assertEqual(job.results[0].status, bulk.INSTALLED)

    def test_stop_while_a_site_is_waited_for_leaves_the_game_untried(self):
        result = bulk.get_one(self.game("A"), None, self.backups, self.work, is_open=lambda: False, locate=lambda e, a, p: [],
                              search=lambda e, q, p: {"hits": [], "errors": ["x: timed out"], "queries": [],
                                                     "again": [("x", "A")]})
        self.assertEqual(result.status, bulk.NOT_TRIED)

    def test_nothing_is_installed_once_stop_was_pressed(self):
        a = self.game("A")
        answers = iter([True])                                 # open for the download, stopped before installing
        result = bulk.get_one(a, None, self.backups, self.work, is_open=lambda: next(answers, False),
                              search=lambda e, q, p: self.HIT, download=self.archive(["a.rpgsave"]),
                              locate=lambda e, ap, p: [(Path(e["path"]).parent / "www" / "save", "x", True)])
        self.assertEqual(result.status, bulk.NOT_TRIED)
        self.assertFalse((Path(a["path"]).parent / "www" / "save" / "a.rpgsave").exists())

    def test_the_kept_runs_survive_a_bad_file_and_games_that_left(self):
        import json
        a, b = self.game("A"), self.game("B")
        path = self.tmp / "last.json"
        job = bulk.Job([(a, None), (b, None)])
        job.results, job.finished = [bulk.Result(bulk.INSTALLED, "f", Path("/bk/a"), 1),
                                     bulk.Result(bulk.INSTALLED, "f", Path("/bk/b"), 1)], True
        bulk.save_job(job, path)
        again = bulk.load_job(path, None, {a["path"]: a}.get, lambda e: None)     # B left the library
        bulk.save_job(again, path)
        data = json.loads(path.read_text())["runs"][""]["games"]
        self.assertEqual(sorted(g["backup"] for g in data), [str(Path("/bk/a")), str(Path("/bk/b"))])  # B's way back is kept
        path.write_text("{broken")
        bulk.save_job(job, path)
        self.assertEqual(path.read_text(), "{broken")                           # never written over

    def test_a_job_can_be_stopped(self):
        import queue
        posted = queue.Queue()
        job = bulk.Job([(self.game("A"), None), (self.game("B"), None)])

        def search(e, q, p):
            job.stop()                               # the user presses Stop while the first game is searched
            return {"hits": [], "errors": [], "queries": []}
        job.start(self.backups, self.work, posted.put, pause=0, search=search, locate=lambda e, a, p: [])
        while not job.finished:
            posted.get(timeout=10)()
        self.assertEqual([r.status for r in job.results], [bulk.NEEDS_YOU, bulk.NOT_TRIED])


if __name__ == "__main__":
    unittest.main()
