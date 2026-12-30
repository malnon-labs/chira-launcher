"""Get the saves for every game in the library in one go: the single-game steps of "Find save game" (search,
download, unpack, find the folder, install with a backup) without the user clicking through them. What can't be
done by itself (no hit, a site that needs the browser, a folder Chira is unsure about, saves of another engine)
is reported as "needs you", so the dialog can open the normal save finder for exactly those games.

No Qt here: run() is called from a worker thread. Every step that touches the network is passed in, so tests
can run it without one.
"""
import fnmatch
import json
import shutil
import threading
import tempfile
import time
from pathlib import Path

from chira_i18n import tr
import chira_saves as saves
import chira_savepaths as savepaths
import chira_saveinstall as sv
from chira_library import atomic_write

INSTALLED, SKIPPED, NEEDS_YOU, NOT_TRIED = "installed", "skipped", "needs_you", "not_tried"
TRIES = 3            # hits tried for one game before giving up on it


class Result:
    def __init__(self, status, reason="", backup=None, count=0):
        self.status, self.reason, self.backup, self.count = status, reason, backup, count


def has_saves(entry, located):
    """True when the game already keeps save files in one of its (existing) save folders: those are the user's
    own progress and are left alone unless asked."""
    root = Path(entry["path"]).parent
    for folder, _why, exists in located:
        folder = Path(folder)
        if not exists or not folder.is_dir():
            continue
        try:
            if folder == root:       # next to the exe: only files that look like saves, the game is in there too
                if any(p.is_file() and any(fnmatch.fnmatch(p.name.lower(), pat.lower())
                                           for pat, _, label in sv.SAVE_PATTERNS if label != "other")
                       for p in folder.iterdir()):
                    return True
            elif any(p.is_file() for p in folder.rglob("*")):
                return True
        except OSError:
            pass
    return False


def get_one(entry, appdata, backup_root, work_root, progress=lambda text: None, *, skip_existing=True,
            search=None, download=None, locate=None, is_open=lambda: True):
    """Try to get and install the save of one library game; returns a Result. Never raises for a game's own
    problems (they become NEEDS_YOU with the reason)."""
    search = search or (lambda e, q, p: saves.patient_search(e, q, p, is_open))
    download = download or sv.download
    locate = locate or savepaths.locate
    exe = Path(entry["path"])
    try:
        located = locate(entry, appdata, progress)
    except Exception:             # the folder list is a help: the files are still looked for
        located = []
    if skip_existing and has_saves(entry, located):
        return Result(SKIPPED, tr("already has saves"))
    try:
        found = search(entry, None, progress)
    except Exception as error:
        return Result(NEEDS_YOU, tr("search failed: {error}").format(error=error))
    hits = found["hits"]
    if not hits:
        if not is_open() and (found.get("again") or found.get("stopped")):      # not every site has answered
            return Result(NOT_TRIED)
        if found.get("errors"):       # a site that answered 429 / timed out is not the same as "no save exists"
            return Result(NEEDS_YOU, tr("a save site did not answer ({error}): try again later"
                                        ).format(error=found["errors"][0][:80]))
        return Result(NEEDS_YOU, tr("no save found on the sites searched"))
    reason = ""
    for hit in hits[:TRIES]:
        if not is_open():
            return Result(NOT_TRIED)
        work = Path(tempfile.mkdtemp(prefix="bulk-", dir=work_root))
        try:
            try:
                archive = download(hit["url"], work, progress)
                files = sv.find_save_files(sv.unpack(archive, work / "unpacked"))
            except Exception as error:        # NeedsBrowser, a bad archive, a malformed page: next hit
                reason = reason or str(error)
                continue
            if not files:
                reason = reason or tr("no save files in {title}").format(title=hit["title"])
                continue
            choices = sv.target_list(exe, appdata, files, located)
            why = sv.unsure(choices, files, entry.get("engine"))
            if why:
                reason = reason or why
                if sv.engine_mismatch(files, entry.get("engine")):
                    continue                  # probably another game's save: the next hit may fit
                return Result(NEEDS_YOU, why)
            folder = choices[0][0]
            if sv.prefix_missing(folder, appdata):
                return Result(NEEDS_YOU, tr("launch the game once first (its Wine prefix is not made yet)"))
            items = sv.plan(files, folder, work / "unpacked")
            if not is_open():                 # Stop (or quitting) came during the download: write nothing
                return Result(NOT_TRIED)
            try:
                backup = sv.install(items, backup_root, entry["name"])
            except OSError as error:
                return Result(NEEDS_YOU, tr("copy failed: {error}").format(error=error))
            return Result(INSTALLED, str(folder), backup, len(items))
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return Result(NEEDS_YOU, reason or tr("no usable save in the first results"))


def run(jobs, backup_root, work_root, report, *, skip_existing=True, is_open=lambda: True, pause=1.0, **steps):
    """jobs: [(entry, appdata)]. report(index, text) is called with a progress text while a game is worked on,
    and report(index, Result) when it is done. Returns the Results in order."""
    Path(work_root).mkdir(parents=True, exist_ok=True)
    results, given_up = [], set()
    steps.setdefault("search", lambda e, q, p: saves.patient_search(e, q, p, is_open, given_up=given_up))
    for n, (entry, appdata) in enumerate(jobs):
        if not is_open():
            results.append(Result(NOT_TRIED))
            report(n, results[-1])
            continue
        try:
            result = get_one(entry, appdata, backup_root, work_root, lambda text, n=n: report(n, text),
                             skip_existing=skip_existing, is_open=is_open, **steps)
        except Exception as error:
            result = Result(NEEDS_YOU, str(error))
        results.append(result)
        report(n, result)
        if result.status != SKIPPED and n + 1 < len(jobs):
            time.sleep(pause)          # a game costs several requests: go gently, the sites rate-limit
    return results


class Job:
    """One "get all saves" run that outlives its window: the launcher keeps it, the dialog and the status chip
    only look at it. Everything here changes on the GUI thread (post(function) hands the worker's news over);
    listeners are called as listener(index or None) after a change."""

    def __init__(self, jobs, skip_existing=True, scope=None):
        self.jobs = jobs                          # [(entry, appdata)]
        self.scope = scope                        # the library folder (group) it covers; None = every game
        self.skip_existing = skip_existing
        self.results = [None] * len(jobs)
        self.current, self.current_text = None, ""
        self.running = self.finished = False
        self.cancelled = False
        self.error = None                         # what stopped the whole run (not one game's problem)
        self.extra = []                           # kept games no longer in the library (their way back stays)
        self.thread = None
        self.listeners = []

    def notify(self, n=None):
        for listener in list(self.listeners):
            listener(n)

    def counts(self):
        out = {k: 0 for k in (INSTALLED, SKIPPED, NEEDS_YOU, NOT_TRIED)}
        for r in self.results:
            if r is not None:
                out[r.status] += 1
        out["done"] = sum(1 for r in self.results if r is not None and r.status != NOT_TRIED)
        return out

    def start(self, backup_root, work_root, post, **steps):
        self.running, self.finished, self.cancelled, self.error = True, False, False, None
        self.results = [None] * len(self.jobs)

        self.arrived = {}                       # results as the worker hands them over (flush() at quit)

        def report(n, value):
            if not isinstance(value, str):
                self.arrived[n] = value
            post(lambda: self._report(n, value))

        def work():
            try:
                run(self.jobs, backup_root, work_root, report, skip_existing=self.skip_existing,
                    is_open=lambda: not self.cancelled, **steps)
            except Exception as error:          # noqa: BLE001 - shown in the window, never lost silently
                post(lambda error=error: setattr(self, "error", error))
            finally:
                post(self._done)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancelled = True

    def flush(self):
        """At quit, after the worker has stopped: results it handed over that the GUI thread had no time to
        take in yet (so the backups they made can still be undone later)."""
        for n, value in list(getattr(self, "arrived", {}).items()):
            self.results[n] = value

    def _report(self, n, value):
        if isinstance(value, str):
            self.current, self.current_text = n, value
        else:
            self.results[n] = value
            if self.current == n:
                self.current, self.current_text = None, ""
        self.notify(n)

    def _done(self):
        self.running, self.finished = False, True
        self.current = None
        self.notify()

    # -- kept between sessions, so the games that need you can be opened later --

    def to_json(self):
        return {"scope": self.scope, "games": self.extra + [{"path": e["path"], "status": r.status, "reason": r.reason, "count": r.count,
                           "backup": str(r.backup) if r.backup else None}
                          for (e, _), r in zip(self.jobs, self.results) if r is not None]}

    @classmethod
    def from_json(cls, data, entry_of, appdata_of):
        """A finished run read back; games no longer in the library are dropped."""
        jobs, results, extra = [], [], []
        for g in data.get("games", []) if isinstance(data, dict) else []:
            if not isinstance(g, dict) or g.get("status") not in (INSTALLED, SKIPPED, NEEDS_YOU, NOT_TRIED):
                continue
            entry = entry_of(g.get("path", ""))
            if entry is None:
                if g["status"] == INSTALLED and g.get("backup"):
                    extra.append(g)
                continue
            jobs.append((entry, appdata_of(entry)))
            results.append(Result(g["status"], g.get("reason", ""), Path(g["backup"]) if g.get("backup") else None,
                                  int(g.get("count") or 0)))
        scope = data.get("scope") if isinstance(data, dict) else None
        job = cls(jobs, scope=scope if isinstance(scope, str) else None)
        job.results, job.finished, job.extra = results, bool(jobs), extra
        return job


def _key(scope):
    return "" if scope is None else "folder:" + scope


def _runs(path):
    """({key: run}, last key) from the file; the old one-run format counts as the whole library's run. Raises
    ValueError when the file is there but can't be read (it is then never written over)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, None
    except OSError as error:
        raise ValueError(str(error)) from error
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a run list")
    if "runs" not in data:
        return {"": data}, ""
    runs = data["runs"] if isinstance(data["runs"], dict) else {}
    return runs, data.get("last")


def save_job(job, path):
    """Keep the run, next to the last run of every other folder (one per scope). A run without results, or
    one that failed as a whole, replaces nothing."""
    if job.error is not None or not any(r is not None for r in job.results):
        return
    state = [(r.status, r.reason, str(r.backup), r.count) if r is not None else None for r in job.results]
    if getattr(job, "saved_state", None) == (str(path), state):
        return                                   # only progress text changed
    try:
        runs, _ = _runs(path)
    except ValueError:
        return
    runs[_key(job.scope)] = job.to_json()
    try:
        atomic_write(path, json.dumps({"last": _key(job.scope), "runs": runs}, ensure_ascii=False))
    except OSError:
        return
    job.saved_state = (str(path), state)


def last_scope(path):
    """The scope of the run kept last (None = the whole library, also when nothing is kept)."""
    try:
        _, last = _runs(path)
    except ValueError:
        return None
    return last[len("folder:"):] if isinstance(last, str) and last.startswith("folder:") else None


def load_job(path, scope, entry_of, appdata_of):
    """The kept run for scope (a Job with no games when there is none)."""
    try:
        runs, _ = _runs(path)
    except ValueError:
        runs = {}
    job = Job.from_json(runs.get(_key(scope)) or {}, entry_of, appdata_of)
    job.scope = scope
    return job
