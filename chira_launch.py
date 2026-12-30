"""Launching games and tools, play tracking, Stop, Diagnose, prefix installs and the tool buttons."""
from chira_i18n import tr  # noqa: E402
from chira_common import *  # noqa: F401,F403
import chira_windows as windows
from chira_ui_forums import ForumDialog, ForumLoginsDialog
from chira_dialogs import *  # noqa: F401,F403
from chira_icons import menu_icon, set_icon



class LaunchMixin:
    """Methods of Launcher (mixed in; self is the Launcher window)."""

    # ------------------------------------------------------
    # Install into prefix: Visual C++, Japanese fonts, RPG Maker RTP
    # ------------------------------------------------------

    def build_install_menu(self, menu):
        m = menu
        m.clear()
        prefix = self.current_prefix()
        if WINDOWS:
            m.addSection(tr("From Microsoft (opens the download page)"))
            for label, url in RUNTIME_PAGES:
                m.addAction(label, lambda url=url: open_private(url))
        else:
            m.addSection(tr("Into {short_path}").format(short_path=short_path(prefix)))
        for key, (label, verbs) in () if WINDOWS else WINETRICKS_SETS.items():
            m.addAction(f"{tr(label)}   (winetricks {' '.join(verbs) if len(verbs) < 3 else verbs[0] + '…'})",
                        lambda key=key: self.install_winetricks(key))
        engine = engines.label(self.detect_engine(self.game)).split(" · ")[0] if self.game and self.game.is_file() else ""
        wanted = RTP_FOR_ENGINE.get(engine, [])
        m.addSection("RPG Maker RTP" + (tr(" (this game: {engine})").format(engine=engine) if wanted else ""))
        for key, (label, _url) in RTP_DOWNLOADS.items():
            act = m.addAction(("★ " if key in wanted else "") + label, lambda key=key: self.install_rtp(key))
            if key in wanted:
                f = act.font()
                f.setBold(True)
                act.setFont(f)
        note = m.addAction(tr("MV / MZ games need no RTP"))
        note.setEnabled(False)
        if not WINDOWS:
            m.addSection(tr("Other"))
        if not WINDOWS:              # there a setup program is started by double-clicking it
            m.addAction(menu_icon("file-plus"), tr("Run a setup .exe in this prefix…"), self.install_setup_exe)

    def install_setup_exe(self):
        """Any installer the game needs (a runtime, a codec, a font pack, the game's own setup), run in the
        game's prefix with its runtime, like the RTP installers."""
        if not self.game:
            return
        if self.prefix_wine_env() is None:          # prefix made yet, runtime found, nothing else running
            return
        prefix = self.current_prefix()
        backend = self.runtime_combo.currentData()
        settings = self.current_settings()
        path, _ = QFileDialog.getOpenFileName(self, tr("Setup to run in the game's prefix"), str(self.game.parent),
                                              (tr("Windows programs") + " (*.exe);;" + tr("All files") + " (*)"))
        if not path:
            return
        shared = tr("\n\nThis prefix is shared with other games.") if prefix == P.shared_prefix else ""
        if not ask(self, tr("Run setup in prefix"),
                   tr("Run {name} in {short_path}?{shared}\n\nIt runs like a Windows installer: click through "
                      "its wizard. Only run setups you trust."
                   ).format(name=Path(path).name, short_path=short_path(prefix), shared=shared), tr("Run setup")):
            return
        self.launch(Path(path), tr("{name} started in the game's prefix").format(name=Path(path).name), is_tool=True,
                    prefix=prefix, backend=backend, settings=settings)

    # ------------------------------------------------------
    # Runtime / prefix rules shared by games, tools and installers
    # ------------------------------------------------------

    def game_runtime(self):
        """(backend, proton_override or None) of the selected game. Raises ValueError on bad options."""
        backend = self.runtime_combo.currentData()
        override = parse_launch_options(self.options_edit.text())[1] if backend != "wine" else None
        return backend, override

    def runtime_dir(self, backend, proton_override=None):
        if proton_override:
            return Path(proton_override).parent
        return self.protons.get(backend)

    def prefix_guard(self, prefix, backend, proton_override=None, what=tr("this game")):
        """Check the prefix against the runtime before anything runs in it. False = don't start.

        A prefix in use by another Wine build: refused (a second wineserver version can't join, and the
        update it runs can break what is running). A prefix last updated by a newer build, a Proton prefix
        under System Wine or a System Wine prefix under Proton: asked once per session."""
        if backend == "windows":
            return True
        key = str(prefix).rstrip("/")
        rdir = self.runtime_dir(backend, proton_override)
        label = "System Wine" if backend == "wine" else (rdir.name if rdir else str(backend))
        ws = prefix_wineserver(running_prefixes().get(key, set()))
        if ws:
            owner = core.wineserver_owner(ws, self.protons)
            if backend == "wine":
                same = owner == "wine"
            else:
                try:
                    same = rdir is not None and ws.startswith(str(Path(rdir).resolve()) + "/")
                except OSError:
                    same = False
            if not same:
                QMessageBox.warning(
                    self, tr("Prefix in use by another runtime"),
                    tr("{short_path} is in use right now by {value}.\n\nStarting {what} in it with {label} at "
                       "the same time fails (Wine version mismatch) and can break what is running.\n\nStop it "
                       "first (■ Stop), or choose {value2} for this game."
                    ).format(short_path=short_path(prefix), value=owner or tr('another Wine build'), what=what, label=label, value2=owner or tr('the same runtime')))
                return False
        pair = (key, label)
        if pair in self.prefix_ok:
            return True
        ver = core.prefix_version(prefix)
        question, yes = None, tr("Continue")
        if backend == "wine":
            if ver:
                question = (tr("{short_path} was set up by Proton ({ver}). System Wine updates it to its own "
                               "Wine version, and Proton redoes that on its next launch, so games sharing this "
                               "prefix can break.\n\nRun with System Wine anyway?"
                            ).format(short_path=short_path(prefix), ver=ver))
                yes = tr("Run with System Wine")
        else:
            runtime_ver = core.runtime_version(rdir) if rdir else None
            if ver and core.is_older(runtime_ver, ver):
                question = (tr("{short_path} was last updated by {ver}; {runtime_ver} is older.\n\nWine does "
                               "not support going back to an older version: games in this prefix may break. A "
                               "per-game prefix avoids that.\n\nLaunch anyway?"
                            ).format(short_path=short_path(prefix), ver=ver, runtime_ver=runtime_ver))
                yes = tr("Launch anyway")
            elif not ver and (wine_dir(prefix) / "system.reg").is_file():
                question = (tr("{short_path} was made by System Wine. {label} will convert it into a Proton "
                               "prefix.\n\nContinue?"
                            ).format(short_path=short_path(prefix), label=label))
                yes = tr("Convert and launch")
        if question:
            if not ask(self, tr("Prefix and runtime"), question, yes, tr("Don't launch"), danger=True):
                return False
            self.prefix_ok.add(pair)
        return True

    def prefix_wine_env(self, prefix=None):
        """(env, prefix, runtime label) for running Wine tools in the selected game's prefix, or None."""
        prefix = prefix or self.current_prefix()
        try:
            backend, override = self.game_runtime()
        except ValueError as error:
            QMessageBox.warning(self, tr("Invalid launch options"), str(error))
            return None
        env = child_env()
        if backend == "wine":
            wine, server = shutil.which("wine"), shutil.which("wineserver")
            label = "System Wine"
        else:
            proton_dir = self.runtime_dir(backend, override)
            if proton_dir is None:
                QMessageBox.warning(self, tr("Proton not found"), tr("Missing runtime: {backend}"
                                                              ).format(backend=backend))
                return None
            wine, server = proton_dir / "files" / "bin" / "wine", proton_dir / "files" / "bin" / "wineserver"
            label = proton_dir.name
        pfx = wine_dir(prefix)
        if not wine or not Path(wine).is_file():
            QMessageBox.warning(self, tr("Wine not found"), tr("No wine binary for {label}.").format(label=label))
            return None
        if not (pfx / "system.reg").is_file():
            QMessageBox.information(self, tr("Prefix not created yet"),
                                    tr("{short_path} has not been set up yet.\nLaunch the game once (it can "
                                       "fail), then install."
                                    ).format(short_path=short_path(prefix)))
            return None
        if not self.prefix_guard(prefix, backend, override, tr("an installer")):
            return None
        key = str(prefix).rstrip("/")
        if prefix_wineserver(running_prefixes().get(key, set())):
            if not ask(self, tr("Prefix in use"),
                       tr("Something is running in {short_path}.\n\nInstalling while a game runs can break it, "
                          "and winetricks waits until everything in the prefix has closed. Continue anyway?"
                       ).format(short_path=short_path(prefix)), tr("Install anyway"), danger=True):
                return None
        env.update(WINEPREFIX=str(pfx), WINE=str(wine), WINESERVER=str(server))
        if (pfx / "drive_c" / "users" / "steamuser").is_dir() and backend == "wine":
            env.setdefault("WINEUSERNAME", "steamuser")
        env.pop("WINEARCH", None)
        return env, prefix, label

    def install_winetricks(self, key):
        label, verbs = WINETRICKS_SETS[key]
        if not shutil.which("winetricks"):
            QMessageBox.warning(self, tr("winetricks not found"),
                                tr("Install it first:  {install_hint}"
                                ).format(install_hint=core.install_hint(core.os_release_ids(), 'winetricks')))
            return
        prepared = self.prefix_wine_env()
        if prepared is None:
            return
        env, prefix, runtime = prepared
        shared = tr(" It is shared with other games.") if prefix == P.shared_prefix else ""
        if not ask(self, tr("Install into prefix"),
                   tr("Install {label} into {short_path} with {runtime}?{shared}\n\nwinetricks -q {join}"
                   ).format(label=tr(label), short_path=short_path(prefix), runtime=runtime, shared=shared, join=' '.join(verbs)), tr("Install")):
            return
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log = LOG_DIR / "winetricks.log"
        handle = open(log, "a", encoding="utf-8")
        handle.write(f"\n# {datetime.now():%Y-%m-%d %H:%M:%S}  {label} → {prefix} ({runtime})\n")
        handle.flush()
        try:
            proc = subprocess.Popen(["winetricks", "-q", *verbs], env=env, stdout=handle,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            handle.close()
            QMessageBox.critical(self, tr("winetricks failed"), str(error))
            return
        prefix_key = str(prefix).rstrip("/")
        self.tool_runs[prefix_key] = proc
        self.sessions.add(proc.pid)
        started, shown = time.time(), [0]
        self.set_status(tr("Installing {label} into {short_path}… (log: {short_path2})"
                        ).format(label=tr(label), short_path=short_path(prefix), short_path2=short_path(log)), "info")

        def poll():
            code = proc.poll()
            if code is None:
                mins = int(time.time() - started) // 60
                if mins > shown[0]:                  # fonts can take 20 minutes: show that it still moves
                    shown[0] = mins
                    self.set_status(tr("Installing {label} into {short_path}… {mins} min so far (log: "
                                       "{short_path2})"
                                    ).format(label=tr(label), short_path=short_path(prefix), mins=mins, short_path2=short_path(log)), "info")
                return
            timer.stop()
            handle.close()
            if self.tool_runs.get(prefix_key) is proc:
                del self.tool_runs[prefix_key]
            if code == 0:
                self.set_status(tr("{label} installed into {short_path}"
                                ).format(label=tr(label), short_path=short_path(prefix)), "ok")
            else:
                # Seen with Proton Experimental on a kernel without ntsync: its wineserver drops mid-install.
                self.set_status(tr("{label}: winetricks failed (exit {code}) — see {short_path}. If it keeps "
                                   "failing, pick another Proton as Runtime and try again"
                                ).format(label=tr(label), code=code, short_path=short_path(log)), "bad")

        timer = QTimer(self)
        timer.timeout.connect(poll)
        timer.start(1000)

    def install_rtp(self, key):
        label, url = RTP_DOWNLOADS[key]
        if not WINDOWS and self.prefix_wine_env() is None:
            return
        # Fixed now: the installer runs where the user agreed, even if another game is selected meanwhile.
        prefix = self.current_prefix()
        backend = self.runtime_combo.currentData()
        settings = self.current_settings()
        if not ask(self, tr("Install RPG Maker RTP"),
                   tr("Download {label} from rpgmakerweb.com and run its installer?\n\nThe installer is a normal "
                      "setup wizard: click Next until it finishes.").format(label=label) if WINDOWS else
                   tr("Download {label} from rpgmakerweb.com and run its installer in {short_path}?\n\nThe "
                      "installer is a normal setup wizard: click Next until it finishes."
                   ).format(label=label, short_path=short_path(prefix)), tr("Download and install")):
            return
        self.set_status(tr("Downloading {label}…").format(label=label), "info")

        def finished(result):
            if isinstance(result, Exception):
                self.set_status(tr("{label}: download failed — {result}").format(label=label, result=result), "bad")
                return
            self.launch(Path(result), tr("{label} installer started").format(label=label), is_tool=True,
                        prefix=prefix, backend=backend, settings=settings)

        def work():
            try:
                return download_rtp(key)
            except Exception as error:      # shown in the status line
                return error

        bridge().run(work, finished)

    def future_appdata(self, prefix, runtime=None):
        """Where AppData will be once the prefix is made by the game's first launch (Proton: steamuser)."""
        if WINDOWS:
            return HOME / "AppData"
        runtime = runtime or self.runtime_combo.currentData()
        user = os.environ.get("USER", "") if runtime == "wine" else "steamuser"
        return wine_dir(prefix) / "drive_c" / "users" / (user or "steamuser") / "AppData"

    def appdata_dir(self, prefix, runtime=None):
        """AppData of the Windows user the selected runtime uses (Proton: steamuser)."""
        if WINDOWS:
            return HOME / "AppData"
        runtime = runtime or self.runtime_combo.currentData()
        users = wine_dir(prefix) / "drive_c" / "users"
        if runtime == "wine" and not (users / "steamuser").is_dir():
            order = (os.environ.get("USER", ""), "steamuser")
        else:
            order = ("steamuser", os.environ.get("USER", ""))
        for user in order:
            appdata = users / user / "AppData"
            if user and appdata.is_dir():
                return appdata
        return None

    def game_appdata(self, entry):
        """AppData in the prefix this library game launches with (its own settings, not the selected game's);
        None when it has no prefix. Where it will be once the game has run, if it hasn't yet."""
        exe = Path(entry["path"])
        profile = self.profiles["games"].get(str(exe))
        s = profile if isinstance(profile, dict) else self.new_game_settings(exe)
        runtime = s.get("runtime") or self.new_game_settings(exe).get("runtime") or "proton"
        prefix = core.effective_prefix(s.get("prefix"), exe, s.get("launch_options", ""), runtime,
                                       shared=P.shared_prefix, dedicated=dedicated_prefix,
                                       auto_prefix=self.auto_prefix_of(exe))[0]
        if not prefix:
            return None
        return self.appdata_dir(prefix, runtime) or self.future_appdata(prefix, runtime)

    SAVE_JOB_FILE = DATA_DIR / "save-bulk-last.json"

    def library_save_jobs(self, scope=None):
        """[(entry, appdata)] of the games a run covers: every game, or one library folder (group)."""
        games = [e for e in self.library.games.values() if Path(e["path"]).is_file()
                 and (scope is None or e.get("group", "?") == scope)]
        games.sort(key=lambda e: e["name"].lower())
        return [(e, self.game_appdata(e)) for e in games]

    def kept_save_job(self, scope):
        """The last run for scope from an earlier session, kept up to date from now on; None when none."""
        by_path = {e["path"]: e for e in self.library.games.values()}
        job = bulk.load_job(self.SAVE_JOB_FILE, scope, by_path.get, self.game_appdata)
        if not job.jobs:
            return None
        job.listeners.append(lambda *_: bulk.save_job(job, self.SAVE_JOB_FILE))
        return job

    def load_last_save_job(self):
        """At start-up: the chip for the run kept last, when games in it still need the user."""
        if getattr(self, "save_job", None) is None:
            job = self.kept_save_job(bulk.last_scope(self.SAVE_JOB_FILE))
            if job is not None and job.counts()[bulk.NEEDS_YOU]:
                self.watch_save_job(job)

    def watch_save_job(self, job):
        """job becomes the run the status chip counts."""
        old = getattr(self, "save_job", None)
        if old is not None and self.update_saves_chip in old.listeners:
            old.listeners.remove(self.update_saves_chip)
        self.save_job = job
        job.listeners.append(self.update_saves_chip)
        self.update_saves_chip()

    def begin_save_job(self, skip_existing=True, scope=None):
        """Start a run over the whole library (or one folder) in the background; the status chip and the window
        follow it. Each result is kept as it comes, so quitting halfway loses nothing."""
        job = bulk.Job(self.library_save_jobs(scope), skip_existing, scope)
        job.listeners.append(lambda *_: bulk.save_job(job, self.SAVE_JOB_FILE))
        self.watch_save_job(job)
        job.start(DATA_DIR / "save-backups", CACHE_DIR / "saves", bridge().post)
        self.update_saves_chip()
        return job

    def stop_save_job(self, wait=5.0):
        """Closing Chira: let the current game's copy finish, then stop (the next game is never started)."""
        job = getattr(self, "save_job", None)
        if job is not None and job.running:
            job.stop()
            if job.thread is not None:
                job.thread.join(wait)

    def update_saves_chip(self, *_):
        """The clickable "Saves 40/166" next to the status line while a run goes on, and after it while games
        still need the user."""
        job, chip = getattr(self, "save_job", None), self.saves_chip
        if job is None or not (job.running or job.finished):
            chip.hide()
            return
        counts = job.counts()
        if job.running:
            chip.setText(tr("Saves {done}/{total}").format(done=counts["done"], total=len(job.jobs)))
        elif job.error is not None:
            chip.setText(tr("Saves: stopped by an error"))
        elif counts[bulk.NEEDS_YOU]:
            chip.setText(tr("Saves: {need} need you").format(need=counts[bulk.NEEDS_YOU]))
        else:
            chip.setText(tr("Saves: all done"))
        chip.show()

    def show_save_job(self):
        """The status chip: the window onto the run it counts (the whole library or one folder)."""
        job = getattr(self, "save_job", None)
        self.get_all_saves(job.scope if job is not None else None)

    def get_all_saves(self, scope=None):
        """Settings → Library & web → Get saves for all games, and a folder's right-click menu (scope = that
        folder): the window onto the current run, the kept last run of that scope, or a new one. One run at a
        time: while one goes on, its window shows, whatever was asked for."""
        job = getattr(self, "save_job", None)
        if job is not None and not job.running and job.scope != scope:
            job = None                       # the chip's run is another folder's: look for this one's
        if job is None:
            job = self.kept_save_job(scope)
        dialog = getattr(self, "save_dialog", None)
        if dialog is not None and alive(dialog):
            if dialog.job is job or job is None and dialog.job.scope == scope:
                dialog.show()
                dialog.raise_()
                dialog.activateWindow()
                return
            dialog.close()
        if job is None:
            jobs = self.library_save_jobs(scope)
            if not jobs:
                QMessageBox.information(self, tr("Get saves for all games"),
                                        tr("The library has no games yet.") if scope is None else
                                        tr("No game of the folder {folder} is on the disk.").format(folder=scope))
                return
            job = bulk.Job(jobs, scope=scope)
        self.save_dialog = SaveBulkDialog(self, job, self.find_saves,
                                          lambda skip, scope=job.scope: self.begin_save_job(skip, scope))
        self.save_dialog.show()

    def open_forums(self, entry=None, kind="saves", forum=False):
        """Steam guides, PCGamingWiki or the game's thread on a forum: saves, guides, fixes, translations and mods."""
        entry = entry or self.review_entry(create=True)
        if entry is None:
            return
        ui = self.profiles.setdefault("ui", {})
        dialog = ForumDialog(self, entry, self.game_appdata(entry), kind, ui=ui, forum=forum,
                             save_ui=lambda: write_json(PROFILES_FILE, self.profiles))
        dialog.exec()
        dialog.deleteLater()

    def forum_logins(self):
        dialog = ForumLoginsDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def find_saves(self, entry=None):
        """Find save game window for a library game (the selected game when entry is None)."""
        if entry is None:
            if not self.game:
                QMessageBox.information(self, tr("Find save game"), tr("Select a game first."))
                return
            self.add_to_library(self.game)
            entry = self.library.get(self.game)
        appdata = None
        if self.game and entry["path"] == str(self.game):
            prefix = self.effective_prefix(self.game)[0]
            appdata = self.appdata_dir(prefix) if prefix else None
            if prefix and appdata is None:
                # not launched yet: the save folders inside the prefix are still known, Install save lists them
                appdata = self.future_appdata(prefix)
        else:
            appdata = self.game_appdata(entry)        # opened for another game (Get saves for all games)
        folders = saves.save_folders(entry["path"], appdata)
        try:        # engine rules + a quick crawl (the online list is only read by Install save)
            folders += [f for f, _, exists in savepaths.locate(entry, appdata, use_manifest=False)
                        if exists and f not in folders and f != Path(entry["path"]).parent]
        except OSError as error:
            note_error(error)
        ui = self.profiles.setdefault("ui", {})
        dialog = SaveFinder(self, entry, folders, ui.get("search_engine", "Google"), appdata=appdata, ui=ui,
                            save_ui=lambda: write_json(PROFILES_FILE, self.profiles))
        dialog.exec()
        dialog.deleteLater()
        box = getattr(self, "ask_save_cb", None)        # "Don't ask me again" may have changed the setting
        if box is not None and alive(box):
            box.blockSignals(True)
            box.setChecked(ui.get("save_install_ask", True))
            box.blockSignals(False)

    def open_appdata(self, prefix):
        appdata = self.appdata_dir(prefix) if prefix else None
        if appdata:
            open_path(appdata)
        elif prefix and prefix.is_dir():
            open_path(prefix)
        else:
            QMessageBox.information(self, tr("Prefix not created yet"),
                                    tr("{prefix}\n\nLaunch the game once first.").format(prefix=prefix))

    def open_prefix_appdata(self):
        if WINDOWS:          # the game's own folder there when it is known, else all of AppData
            entry = self.library.get(self.game) if self.game else None
            known = savepaths.locate(entry, HOME / "AppData", use_manifest=False) if entry else []
            open_path(next((f for f, _, exists in known if exists and f.is_relative_to(HOME)), HOME / "AppData"))
            return
        self.open_appdata(self.effective_prefix(self.game)[0])

    def open_shared_appdata(self):
        self.open_appdata(P.shared_prefix)

    def open_game_folder(self):
        if self.game:
            open_path(self.game.parent)

    # ------------------------------------------------------
    # Running / Stop
    # ------------------------------------------------------

    def check_running(self):
        reap_children()
        if not hasattr(self, "run_label"):
            return
        self.running = running_prefixes()
        rec = self.launched.get(str(self.game)) if self.game else None
        if rec and self.running.get(rec["key"]):
            prefix = rec["prefix"]          # where it was launched, even if the Prefix choice changed since
        else:
            prefix = self.effective_prefix(self.game)[0] if self.game else None
        key = str(prefix).rstrip("/") if prefix else None
        pids = self.running.get(key, set()) if key else set()
        # Only wineserver left = shutting down; don't call that running.
        alive = [p for p in pids if process_name(p) != "wineserver"]
        self.stop_button.setEnabled(bool(pids))
        if alive:
            shared = prefix == P.shared_prefix and not WINDOWS
            self.run_label.setText(tr("● running") + (tr(" (shared prefix)") if shared else ""))
            set_role(self.run_label, "status", kind="ok")
        else:
            self.run_label.setText("")
        self.watch_launch()
        self.track_play()

    def track_play(self):
        """Count play time and sessions for library games seen running.

        A game counts as running while a Wine process's command line holds its
        exe path (exe name if that name is unique in the library). Right after a
        launch from here, any new game process in the launch prefix counts too,
        for games whose launcher starts another exe.
        """
        now = time.time()
        cmds = wine_cmdlines(self.running)
        games = list(self.library.games.values())
        names = {}
        for e in games:
            names.setdefault(Path(e["path"]).name.lower(), []).append(e)
        up, seen_as = set(), {}                # seen_as: {exe path: a process of that game}
        for e in games:
            path = e["path"].lower().replace("\\", "/") if WINDOWS else e["path"].lower()
            name = Path(e["path"]).name.lower()
            # on Windows the program's whole path is known: a same-named program elsewhere is another one
            unique = not WINDOWS and len(names[name]) == 1 and name not in ("game.exe", "launcher.exe")
            for pid, cmd in cmds.items():
                if path in cmd or unique and ("/" + name) in cmd:
                    up.add(e["path"])
                    seen_as[e["path"]] = pid
                    break
        session = getattr(self, "play_launch", None)
        if session and session["path"] not in up:
            boot = uptime()
            started_after = (boot - (now - session["t"]) - 5) if boot else None
            fresh = [p for p in self.running.get(session["key"], set())
                     if process_name(p) not in NOT_THE_GAME
                     and (started_after is None or (process_start(p) or 0) >= started_after)]
            if fresh:
                up.add(session["path"])
                seen_as[session["path"]] = fresh[0]
                session["seen"] = True
            elif session.get("seen") or now - session["t"] > 60:
                self.play_launch = None
        changed = False
        self.look_for_windows(seen_as)
        for path in up:
            entry = self.library.games.get(path) or self.library.get(path)
            if entry is None:
                continue
            last = self.play_now.get(path)
            if last is None:
                entry["play_count"] = (entry.get("play_count") or 0) + 1
                entry["last_played"] = now
                entry.setdefault("first_played", now)
                changed = True
            elif not self.windowless.get(path, {}).get("stray"):
                step = min(now - last, 10)
                entry["play_seconds"] = (entry.get("play_seconds") or 0) + step
                day = datetime.fromtimestamp(now).date().isoformat()
                days = entry.setdefault("play_days", {})
                days[day] = round(days.get(day, 0) + step, 1)
                changed |= self.count_windowless(entry, day, step)
            self.play_now[path] = now
        ended = [p for p in self.play_now if p not in up]
        for path in ended:
            del self.play_now[path]
            self.windowless.pop(path, None)
        self.update_stray_chip()
        if changed or ended or (self.play_now and now - self.play_saved > 60):
            self.library.save()
            self.play_saved = now
            if changed or ended:
                self.refresh_library()
            if changed:
                self.fill_game_combo_keep()        # the dropdown is ordered by last played

    # -- games whose window is gone while the process stays (Alt+F4 can do that) --

    STRAY_AFTER = 180              # seconds of play time without a window

    def look_for_windows(self, seen_as):
        """Keep self.windowless: {exe path: {"tally": {day: seconds counted since its window went}, "stray": bool}}.
        Only for a game whose window was seen before: one drawn straight on Wayland, in VR or in Gamescope may never
        show one here, and two games sharing a prefix can't be told apart."""
        if not seen_as:
            return
        shown = windows.window_pids()
        for path, pid in seen_as.items():
            state = self.windowless.get(path)
            if WINDOWS:                    # asked by the game's folder; its values are everything on the PC
                family = set(self.running.get(Path(path).parent, ())) | {pid}
            else:
                family = next((pids for pids in self.running.values() if pid in pids), {pid})
            alone = sum(1 for other in seen_as.values() if other in family) == 1
            if shown is None or not alone:
                if state and not state["stray"]:
                    del self.windowless[path]
            elif shown & set(family):
                # it has a window, and these processes own it
                self.windowless[path] = {"tally": None, "stray": False, "owners": shown & set(family)}
            elif state and not state["stray"] and not state["owners"] & set(family):
                del self.windowless[path]            # that was a launcher's: what runs now never showed a window here
            elif state and state["tally"] is None:
                state["tally"] = {}                                             # it had one until now

    def count_windowless(self, entry, day, step):
        """Play time just counted for a game without its window: after STRAY_AFTER it is all taken back. True then."""
        state = self.windowless.get(entry["path"])
        if not state or state["tally"] is None:
            return False
        tally = state["tally"]
        tally[day] = tally.get(day, 0) + step
        if sum(tally.values()) < self.STRAY_AFTER:
            return False
        state["stray"] = True
        entry["play_seconds"] = max(0, entry["play_seconds"] - sum(tally.values()))
        for when, seconds in tally.items():
            entry["play_days"][when] = round(max(0, entry["play_days"].get(when, 0) - seconds), 1)
        self.set_status(tr("{name} has no window any more but is still running: its play time stopped when the window "
                           "closed").format(name=entry["name"]), "warn")
        return True

    def update_stray_chip(self):
        """The clickable "Stop …" by the status line while a game runs on without a window."""
        strays = [p for p, state in self.windowless.items() if state["stray"] and self.library.get(p)]
        self.stray_game = strays[0] if strays else None
        if strays:
            self.stray_chip.setText(tr("Stop {name}").format(name=self.library.get(strays[0])["name"].replace("&", "&&")))
        self.stray_chip.setVisible(bool(strays))

    def stop_stray(self):
        if self.stray_game:
            self.open_game_page(self.stray_game)
            self.stop_game()

    def started_since(self, pids, t):
        """pids started after time t (seconds since the epoch), minus Wine/Proton helpers."""
        boot = uptime()
        after = (boot - (time.time() - t) - 5) if boot else None
        return [p for p in pids if process_name(p) not in NOT_THE_GAME
                and (after is None or (process_start(p) or 0) >= after)]

    def watch_launch(self):
        """Notice a game that closes soon after launch, or never shows up."""
        w = getattr(self, "watch", None)
        if not w:
            return
        age = time.time() - w["t"]
        # only processes started by this launch: another game already in a shared prefix doesn't count
        up = self.started_since(self.running.get(w["key"], set()), w["t"])
        if up:
            w["seen"] = True
            if age > 90:
                self.watch = None          # ran normally
                getattr(self, "failed_launches", set()).discard(str(w["exe"]))
            return
        name = (self.library.get(w["exe"]) or {}).get("name") or w["exe"].stem
        if w["seen"]:
            message = tr("{name} closed {age} s after launch").format(name=name, age=int(age))
        elif age > 30:
            message = tr("{name} did not start").format(name=name)
        else:
            return
        self.watch = None
        if not hasattr(self, "failed_launches"):
            self.failed_launches = set()
        self.failed_launches.add(str(w["exe"]))       # its page opens on Launch settings
        self.set_status(message + tr(" · click Diagnose to see why"), "bad")
        self.diag_flagged = getattr(self, "diag_flagged", set()) | {str(w["exe"])}
        if str(self.game) == str(w["exe"]):
            self.diag_flag()

    def diag_flag(self):
        set_icon(self.diag_button, "triangle-alert")
        set_role(self.diag_button, "attention")

    def diag_normal(self):
        set_icon(self.diag_button, "stethoscope")
        set_role(self.diag_button, "secondary")

    def diag_follow_game(self):
        """The ⚠ on Diagnose (and the red status line) belong to the game whose launch failed: switching to
        another game clears them, switching back shows the ⚠ again until Diagnose is opened."""
        flagged = getattr(self, "diag_flagged", set())
        if self.game and str(self.game) in flagged:
            self.diag_flag()
            return
        self.diag_normal()
        if flagged and self.status.property("kind") == "bad":
            self.set_status("", "info")

    def diagnose(self):
        self.diag_normal()
        if self.game:
            getattr(self, "diag_flagged", set()).discard(str(self.game))
        if not self.game:
            return
        entry = self.library.get(self.game) or {}
        engine = entry.get("engine") or engines.label(self.detect_engine(self.game))
        prefix = self.effective_prefix(self.game)[0]
        checks = ((self.jp_cb, "Japanese locale (Locale Emulator)"),) if WINDOWS else (
            (self.jp_cb, "Japanese locale"), (self.protonlog_cb, "Proton log"),
            (self.gamescope_cb, "Gamescope"), (self.nvapi_cb, "NVAPI disabled"))
        options = diag.names_only(self.options_edit.text().strip())
        shared = prefix == P.shared_prefix or bool(self.prefix_users(prefix))
        context = (f"Game: {entry.get('name') or self.game.stem}\nEngine: {engine}\n"
                   f"Runtime: {self.runtime_combo.currentText()}\n"
                   f"Launch options: {options or '(none)'}\n"
                   f"VR mode: {self.vr_combo.currentData()}"
                   + (f" ({diag.VR_SESSION})" if self.vr_combo.currentData() == "session" else "")
                   + (" with WoW64" if self.vr_combo.currentData() not in ("off", "session")
                      and self.wow64_cb.isChecked() else "") + ("\n"
                      "Checkboxes: ") + (", ".join(n for cb, n in checks if cb.isChecked()) or "none") + "\n"
                   + ("" if WINDOWS else ("Prefix: SHARED by many other games (their saves/settings live in it). Never suggest "
                         "deleting or recreating it; suggest a separate prefix for this game instead.")
                      if shared else ("Prefix: this game's own prefix (recreating it is acceptable after "
                                        "backing up saves).")))
        ui = self.profiles.setdefault("ui", {})
        self.last_diagnosis = ""                 # never another game's in a bug report
        dialog = DiagnoseDialog(self, self.game, prefix, entry.get("name") or self.game.stem,
                                engine, log_file(self.game), context, ui,
                                options=(self.options_edit.text,
                                         lambda text, exe=self.game: self.set_options_of(exe, text)),
                                game_running=lambda: bool(self.play_now), shared=shared)
        result = dialog.exec()
        if dialog.result:
            self.last_diagnosis = dialog.report_text()    # offered in Settings → Help → Report a bug
        write_json(PROFILES_FILE, self.profiles)          # remembers the AI model
        if result == DiagnoseDialog.RELAUNCH:
            self.force_proton_log = True
            self.launch_game()

    def set_options_of(self, exe, text):
        """Diagnose → Apply / Undo: only into the game that was diagnosed (still the one shown)."""
        if self.game == exe:
            self.options_edit.setText(text)

    @staticmethod
    def exe_name(pid):
        """The Windows program a Wine process runs ("Game.exe"), from its command line."""
        try:
            argv0 = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0].decode(errors="ignore")
        except OSError:
            return ""
        name = re.split(r"[\\/]", argv0)[-1]
        return name if name.lower().endswith(".exe") else ""

    def prefix_users(self, prefix):
        """Other library games whose saved settings use this prefix (Windows: that lie in this folder)."""
        if WINDOWS:
            return [p for p in self.library.games if p != str(self.game) and Path(p).parent == Path(prefix)]
        key = str(prefix).rstrip("/")
        users = []
        for path, prof in self.profiles["games"].items():
            if path == str(self.game) or not isinstance(prof, dict):
                continue
            mode = prof.get("prefix")
            if mode == "shared":
                target = str(P.shared_prefix)
            elif mode == "auto":
                target = prof.get("auto_prefix") or str(dedicated_prefix(path))
            else:
                target = mode
            if target and str(target).rstrip("/") == key:
                users.append(path)
        return users

    def stop_game(self):
        if not self.game:
            return
        if WINDOWS:
            self.stop_windows_game()
            return
        running = running_prefixes()
        rec = self.launched.get(str(self.game))
        if rec and running.get(rec["key"]):
            prefix = rec["prefix"]           # where it was launched, even if the Prefix choice changed since
        else:
            prefix = self.effective_prefix(self.game)[0]
        if prefix is None:
            return
        key = str(prefix).rstrip("/")
        pids = running.get(key, set())
        wine = [p for p in pids if is_wine_process(p, self.sessions)]
        if not wine:
            self.check_running()
            if pids:
                self.set_status(tr("Only non-Wine programs (a terminal?) have this prefix set; nothing stopped"),
                                "info")
            return
        programs = sorted({n for n in (self.exe_name(p) for p in wine)
                           if n and n.lower() not in NOT_THE_GAME})
        tool = self.tool_runs.get(key)
        tool_running = tool is not None and tool.poll() is None
        shared = prefix == P.shared_prefix or bool(self.prefix_users(prefix))
        if shared or len(programs) > 1 or tool_running:
            lines = [f"• {n}" for n in programs[:10]]
            if tool_running:
                lines.append(tr("• winetricks (an install is still running: stopping it can leave it half done)"))
            if not ask(
                    self, tr("Stop prefix"),
                    tr("Stop everything running in {short_path}?").format(short_path=short_path(prefix))
                    + (tr(" Other games use this prefix too.") if shared else "") + "\n\n"
                    + "\n".join(lines or ["• (Wine background processes)"]),
                    tr("Stop everything"), tr("Keep running"), danger=True):
                return
        if (getattr(self, "watch", None) or {}).get("key") == key:
            self.watch = None                # stopped on purpose: not "closed after launch"
        since = time.time()
        ws = prefix_wineserver(pids)
        asked = {p for p in wine if self.exe_name(p) in programs}
        # 1) ask the programs to close (like clicking the window's X), using the game's own environment
        wine_bin = Path(ws).parent / "wine" if ws else None
        env = None
        for pid in wine:
            try:
                raw = Path(f"/proc/{pid}/environ").read_bytes()
                env = dict(x.split("=", 1) for x in raw.decode(errors="ignore").split("\0") if "=" in x)
                break
            except OSError:
                continue
        if wine_bin and wine_bin.is_file() and env and programs:
            for name in programs:
                try:
                    track(subprocess.Popen([str(wine_bin), "taskkill", "/im", name], env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     stdin=subprocess.DEVNULL, start_new_session=True))
                except OSError:
                    pass
        self.set_status(tr("Stopping {short_path}…").format(short_path=short_path(prefix)), "warn")
        wine_env = {**child_env(), "WINEPREFIX": str(wine_dir(prefix))}

        def again():
            """A game was started in this prefix after Stop was pressed: it shares the wineserver with the old one."""
            return any(r["key"] == key and r.get("t", 0) > since for r in self.launched.values())

        def remaining():
            left = [p for p in running_prefixes().get(key, set()) if is_wine_process(p, self.sessions)]
            return [p for p in left if p in asked] if again() else left

        def stopped():
            self.check_running()
            self.set_status(tr("Stopped {short_path}").format(short_path=short_path(prefix)), "ok")

        def terminate():
            # 2) SIGTERM through the wineserver (or directly), 3) SIGKILL what is left
            left = remaining()
            if not left:
                stopped()
                return
            if ws and os.path.exists(ws) and not again():
                try:
                    track(subprocess.Popen([ws, "-k15"], env=wine_env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True))
                except OSError:
                    pass
            else:
                for pid in left:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
            QTimer.singleShot(3000, kill)

        def kill():
            for pid in remaining():
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            stopped()

        QTimer.singleShot(4000 if programs else 0, terminate)

    def stop_windows_game(self):
        """Stop on Windows: ask the game's windows to close, wait up to 7 s, then end what is left."""
        game, folder = self.game, self.game.parent
        pids = running_prefixes().get(folder, set())
        if not pids:
            self.check_running()
            return
        helper = P.locale_emulator.name.lower() if P.locale_emulator else ""     # waits for the game, ends with it
        programs = sorted({n for n in map(process_name, pids) if n.lower() != helper}, key=str.lower)
        # only this game's own exe: no question; anything else in its folder is named first
        if [n.lower() for n in programs] != [game.name.lower()] or self.prefix_users(folder):
            if not ask(self, tr("Stop game"), tr("Close these programs?") + "\n\n"
                       + "\n".join(f"• {n}" for n in programs[:10]),
                       tr("Stop everything"), tr("Keep running"), danger=True):
                return
        if (getattr(self, "watch", None) or {}).get("key") == str(folder):
            self.watch = None                # stopped on purpose: not "closed after launch"
        name = (self.library.get(game) or {}).get("name") or game.stem
        self.set_status(tr("Stopping {short_path}…").format(short_path=name), "warn")
        asked = set(pids)
        win.close_windows(asked)
        since = time.time()

        def look():
            left = running_prefixes().get(folder, set()) & asked      # never a game started again meanwhile
            if left and time.time() - since < 7:
                QTimer.singleShot(500, look)
                return
            refused = win.terminate(left) if left else set()
            self.check_running()
            if refused:
                self.set_status(tr("{name} runs as administrator: close it in its own window").format(name=name), "bad")
            else:
                self.set_status(tr("Stopped {short_path}").format(short_path=name), "ok")
        QTimer.singleShot(500, look)

    # ------------------------------------------------------
    # Launching
    # ------------------------------------------------------

    def jp_locale_ok(self):
        if not getattr(self, "jp_locale_cache", False):     # checked again until found (installed meanwhile)
            try:
                listing = subprocess.run(["locale", "-a"], capture_output=True, text=True, timeout=5).stdout
                self.jp_locale_cache = core.locale_installed("ja_JP.UTF-8", listing)
            except (OSError, subprocess.SubprocessError):
                self.jp_locale_cache = True          # can't tell: don't warn
        return self.jp_locale_cache

    def screen_pixels(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return None
        size, ratio = screen.size(), screen.devicePixelRatio()
        return round(size.width() * ratio), round(size.height() * ratio)

    def launch(self, exe, label, is_tool=False, tool_args=(), prefix=None, backend=None, settings=None):
        """is_tool: a helper .exe (translator, RTP installer) in the selected game's prefix with its runtime,
        without the game's launch options, VR or play tracking. prefix/backend/settings: fixed values (the
        RTP installer keeps the prefix the user agreed to)."""
        exe, given_prefix = Path(exe), prefix
        backend = backend or self.runtime_combo.currentData()
        s = dict(settings or self.current_settings())
        missing = self.runtime_missing
        if not is_tool and missing and missing[0] == exe:
            if not ask(self, tr("Runtime not installed"),
                       tr("{value}, this game's runtime, is not installed.\n\nLaunch with {value2} and keep "
                          "that for this game?"
                       ).format(value=missing[1], value2=missing[2]), tr("Launch with {value}"
                                                                                 ).format(value=missing[2])):
                return
            self.runtime_missing = None
            s["runtime"] = backend
            self.save_profile()
        if not is_tool and getattr(self, "force_proton_log", False):
            s["proton_log"] = True
        self.force_proton_log = False

        try:
            proton_override = parse_launch_options(s["launch_options"])[1] if backend != "wine" else None
        except ValueError as error:
            QMessageBox.warning(self, tr("Invalid launch options"), str(error))
            return
        overridden = False
        if WINDOWS:
            prefix = exe.parent               # what tells the game's (or the tool's) programs from others
        if prefix is None:
            if is_tool:
                prefix = self.current_prefix()
            else:
                prefix, overridden = self.effective_prefix(exe)
        if prefix is None:
            return
        prefix = Path(prefix)
        what = f"{exe.name}" if is_tool else tr("this game")
        if not self.prefix_guard(prefix, backend, proton_override, what):
            return
        if not prefix.exists() and not prefix.parent.is_dir() \
                and prefix.parent not in (P.prefix_dir, P.shared_prefix.parent):
            QMessageBox.warning(self, tr("Prefix folder missing"),
                                tr("The folder above the prefix does not exist (unmounted drive?):\n\n{parent}"
                                ).format(parent=prefix.parent))
            return
        try:
            prefix.mkdir(parents=True, exist_ok=True)
            if backend == "wine":
                wine_dir(prefix).mkdir(exist_ok=True)
        except OSError as error:
            QMessageBox.critical(self, tr("Launch failed"), tr("Can't create the prefix folder:\n{error}"
                                                        ).format(error=error))
            return
        # A per-game prefix is fixed once used, so moving the game later keeps its saves.
        if not is_tool and not overridden and s.get("prefix") == "auto" and self.game == exe:
            prof = self.profiles["games"].setdefault(str(exe), dict(s))
            if not prof.get("auto_prefix"):
                prof["auto_prefix"] = str(prefix)
                write_json(PROFILES_FILE, self.profiles)

        gs_text = self.profiles.get("ui", {}).get("gamescope_args", "")
        try:
            gs_args = shlex.split(gs_text) if gs_text else None
            plan = core.build_launch(
                exe, s, backend, self.protons, prefix, os.environ, is_tool=is_tool, tool_args=tool_args,
                steam_dir=STEAM_DIR, openvr_runtime=P.openvr_runtime, openxr_json=P.openxr_runtime_json,
                proton_log_dir=diag.proton_log_dir(log_file(exe)), gamescope_args=gs_args,
                screen_size=self.screen_pixels(), locale_emulator=P.locale_emulator)
        except ValueError as error:
            QMessageBox.warning(self, tr("Invalid launch options"), str(error))
            return
        if plan.get("error"):
            QMessageBox.warning(self, tr("Can't launch"), plan["error"])
            return
        jp_skipped = plan.get("jp_skipped", "")
        if jp_skipped and jp_skipped != "64-bit game":
            answer = ask_locale(self, "\n".join(plan["notes"]))
            if answer == "get":
                self.set_status(tr("Working…"))
                bridge().run(le.install, lambda result: self.locale_emulator_ready(
                    result, lambda: self.launch(exe, label, prefix=given_prefix, backend=backend, settings=s)))
            if answer != "start":
                return
        env, command = plan["env"], plan["command"]
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        if env.get("PROTON_LOG_DIR"):
            Path(env["PROTON_LOG_DIR"]).mkdir(parents=True, exist_ok=True)

        reap_children()                # the last run's exit code belongs in its own log
        log, run = log_file(exe), object()
        self.log_runs[log] = run
        try:
            if log.is_file():
                try:
                    log.replace(log.with_suffix(".prev.log"))
                except PermissionError:
                    if not WINDOWS:
                        raise
                    # another program holds one of the two: the old log is written over
            with win.open_log(log) as handle:
                handle.write(f"# {datetime.now():%Y-%m-%d %H:%M:%S}  {shlex.join(command)}\n"
                             f"# prefix {prefix}\n"
                             f"# settings vr={s.get('vr_mode')} wow64={s.get('vr_wow64')} "
                             f"gamescope={s.get('gamescope')} nvapi_off={s.get('nvapi_off')} "
                             f"jp={f'skipped ({jp_skipped})' if jp_skipped else s.get('jp_locale')} tool={is_tool}\n")
                for key in sorted(env):
                    if diag.ENV_KEYS.match(key):
                        handle.write(f"# env {key}={env[key]}\n")
                handle.write("\n")
                handle.flush()
                if WINDOWS:
                    proc = win.start(command, prefix, env=env, cwd=plan["cwd"], stdout=handle,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
                    proc.on_exit = lambda code: self.windows_program_ended(exe, log, code, run)
                else:
                    proc = subprocess.Popen(command, env=env, cwd=plan["cwd"], stdout=handle,
                                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                            start_new_session=True)
        except Exception as error:
            QMessageBox.critical(self, tr("Launch failed"), str(error))
            return
        self.sessions.add(proc.pid)
        track(proc)
        key = str(prefix).rstrip("/")
        if not is_tool:
            self.launched[str(exe)] = {"key": key, "prefix": prefix, "sid": proc.pid, "t": time.time()}

        if s["jp_locale"] and not is_tool and not WINDOWS and not self.jp_locale_ok():
            notes_pre = [tr("⚠ ja_JP.UTF-8 is not installed ({jp_locale_hint})"
                         ).format(jp_locale_hint=core.jp_locale_hint(core.os_release_ids()))]
        else:
            notes_pre = []
        extras = [x for x, on in ((tr("JP locale"), s["jp_locale"] and not is_tool and not jp_skipped),
                                  (tr("Proton log"), "PROTON_LOG_DIR" in env)) if on]
        notes = (plan.get("notes") or []) + notes_pre
        where = [] if WINDOWS else [plan["runtime_label"], short_path(prefix)]
        self.set_status(" · ".join([label] + where + extras + notes
                                   + [f"{datetime.now():%H:%M}"]), "warn" if notes else "ok")
        if not is_tool:
            self.watch = {"exe": exe, "key": key, "t": time.time(), "seen": False}
            self.play_launch = {"path": str(exe), "key": key, "t": time.time()}
            getattr(self, "diag_flagged", set()).discard(str(exe))
            self.diag_normal()
        QTimer.singleShot(1500, self.check_running)
        return True

    def locale_emulator_ready(self, result, start):
        """After the download asked for at a launch: use it, and start the game that needed it."""
        if isinstance(result, Exception):
            self.set_status(tr("Download did not finish: {result}").format(result=result), "bad")
            return
        P.set(locale_emulator=str(result))
        P.save()
        start()

    def windows_program_ended(self, exe, log, code, run=None):
        """How the program ended, for Diagnose: Windows says why it could not start a program only there. One that
        failed before it was ever seen running is reported by watch_launch like one that closed early."""
        if run is not None and self.log_runs.get(log) is not run:
            return                     # started again meanwhile: the log and the watch are the new run's
        watch = getattr(self, "watch", None)
        if code and watch and watch["exe"] == exe:
            watch["seen"] = True
        try:
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(f"\n# exit code 0x{code & 0xFFFFFFFF:08X}\n")
        except OSError as error:
            note_error(error)

    def launch_game(self):
        if not self.game:
            QMessageBox.warning(self, tr("No game selected"), tr("Pick a game in the Library or the Game list first."))
            return
        if not self.game.is_file():
            QMessageBox.warning(self, tr("Game not found"), tr("Could not find:\n{game}").format(game=self.game))
            return
        game = self.game
        if not self.runtime_missing:
            self.save_profile()
        self.add_to_library(game)
        entry = self.library.get(game)
        self.launch(game, tr("Launched {name}").format(name=entry['name']))      # last_played is set once the game is seen running

    # ------------------------------------------------------
    # Tool buttons (Settings → Tool buttons): MTool, Textractor, LunaTranslator…
    # ------------------------------------------------------

    def tools(self):
        return self.profiles.setdefault("ui", {}).setdefault("tools", [])

    def save_tools(self, select=None):
        write_json(PROFILES_FILE, self.profiles)
        self.update_tools(select)

    def update_tools(self, select=None):
        """The launch-row button (one tool: runs it; several: Tools ▾ menu) and the Settings list."""
        tools = self.tools()
        if hasattr(self, "tools_list"):
            row = self.tools_list.currentRow() if select is None else select
            self.tools_list.clear()
            for tool in tools:
                where = {"game": tr("game's prefix"), "custom": tr("fixed prefix")}.get(tool["prefix"],
                                                                                        tr("shared prefix"))
                if not tool["path"].lower().endswith(".exe"):
                    where = tr("Linux program")
                self.tools_list.addItem(f"{tool['name']}   —   {short_path(tool['path'])}"
                                        + ("" if WINDOWS else f"   ({where})"))
            self.tools_list.setCurrentRow(min(max(row, 0), len(tools) - 1) if tools else -1)
            self.update_tool_actions()
        if not hasattr(self, "tools_button"):
            return
        button = self.tools_button
        button.setVisible(bool(tools))
        old = button.menu()
        if len(tools) > 1:
            menu = QMenu(button)
            for i, tool in enumerate(tools):
                action = menu.addAction(tool["name"])
                action.setToolTip(self.tool_tip(tool))
                action.triggered.connect(lambda _=False, i=i: self.run_tool(i))
            menu.setToolTipsVisible(True)
            button.setMenu(menu)
            button.setText(tr("Tools"))
            button.setToolTip(tr("Start one of your tools (Settings → Tool buttons)"))
        else:
            button.setMenu(None)
            if tools:
                fm = button.fontMetrics()           # a long name is shortened with … (the card's width is fixed)
                width = fm.horizontalAdvance(tr("⚠  Diagnose")) + 6
                button.setText(fm.elidedText(tools[0]["name"], Qt.ElideRight, width))
                button.setToolTip(self.tool_tip(tools[0]) + tr("\n(Settings → Tool buttons)"))
        if old is not None:
            old.deleteLater()

    @staticmethod
    def tool_tip(tool):
        if WINDOWS:
            return short_path(tool["path"])
        if not tool["path"].lower().endswith(".exe"):
            return tr("Run {short_path} as a Linux program").format(short_path=short_path(tool['path']))
        where = {"game": tr("the selected game's prefix"), "custom": tr("its fixed prefix")}.get(tool["prefix"],
                                                                                     "the shared prefix")
        return tr("Run {short_path} in {where}").format(short_path=short_path(tool['path']), where=where)

    def update_tool_actions(self, *_):
        if not hasattr(self, "tool_actions"):
            return
        row, count = self.tools_list.currentRow(), self.tools_list.count()
        self.tool_actions["edit"].setEnabled(row >= 0)
        self.tool_actions["remove"].setEnabled(row >= 0)
        self.tool_actions["up"].setEnabled(row > 0)
        self.tool_actions["down"].setEnabled(0 <= row < count - 1)

    def add_tool(self):
        dialog = ToolDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.values():
            self.tools().append(dialog.values())
            self.save_tools(select=len(self.tools()) - 1)
        dialog.deleteLater()

    def edit_tool(self):
        row = self.tools_list.currentRow()
        if row < 0:
            return
        dialog = ToolDialog(self, self.tools()[row])
        if dialog.exec() == QDialog.Accepted and dialog.values():
            self.tools()[row] = dialog.values()
            self.save_tools(select=row)
        dialog.deleteLater()

    def remove_tool(self):
        row = self.tools_list.currentRow()
        if row < 0:
            return
        name = self.tools()[row]["name"]
        if not ask(self, tr("Remove tool button"), tr("Remove the {name} button?\n\nThe program itself is not "
                                                  "deleted."
                                               ).format(name=name),
                   tr("Remove"), tr("Keep"), danger=True):
            return
        del self.tools()[row]
        self.save_tools(select=row)

    def move_tool(self, delta):
        tools, row = self.tools(), self.tools_list.currentRow()
        if not 0 <= row + delta < len(tools) or row < 0:
            return
        tools[row], tools[row + delta] = tools[row + delta], tools[row]
        self.save_tools(select=row + delta)

    def run_first_tool(self):
        if len(self.tools()) == 1:       # with several the button opens its menu instead
            self.run_tool(0)

    def add_launch_with_menu(self, menu, path):
        """"Launch with <tool>" entries for the Windows tools that run in the game's prefix."""
        tools = [(i, t) for i, t in enumerate(self.tools())
                 if t["path"].lower().endswith(".exe") and t["prefix"] in ("game", "custom")]
        if not tools or not path or not Path(path).is_file():
            return
        if len(tools) == 1:
            i, t = tools[0]
            menu.addAction(menu_icon("play"), tr("Launch with {name}").format(name=t['name']),
                           lambda i=i: self.launch_with_tool(i, path))
            return
        sub = menu.addMenu(menu_icon("play"), tr("Launch with…"))
        for i, t in tools:
            sub.addAction(t["name"], lambda i=i: self.launch_with_tool(i, path))

    def tool_prefix(self, cfg):
        """The prefix a tool runs in: None = the selected game's, else the shared or the tool's fixed folder."""
        if cfg.get("prefix") == "shared":
            return P.shared_prefix
        if cfg.get("prefix") == "custom" and cfg.get("prefix_dir"):
            return Path(cfg["prefix_dir"]).expanduser()
        return None

    def launch_with_tool(self, index, path=None):
        """Start the tool (MTool, Textractor…) and then the game, both in one prefix with the game's Proton,
        so the tool sees the game's process. The wait between them is the tool's own setting. A game the tool
        has not patched yet (MTool: its Start Game does that once) cannot be connected by launching alone:
        only the tool starts, and a message says what to do."""
        path = str(path or self.game or "")
        if not path or not Path(path).is_file():
            QMessageBox.warning(self, tr("No game selected"), tr("Pick a game first."))
            return
        if str(self.game) != path:
            self.select_game(path)
        game = Path(path)
        cfg = core.effective_tool(self.tools()[index])
        marker = cfg.get("patched_file")
        if marker and not (game.parent / marker).exists():
            self.prepare_unpatched(index, cfg, game)
            return
        if not self.run_tool(index, cfg):
            return
        delay = int(cfg.get("delay", 5))
        self.set_status(tr("{name} started, the game follows in {delay} s…").format(name=cfg['name'], delay=delay), "info")

        def start_game():
            if self.game == game:            # the user may have picked another game meanwhile
                self.launch_through(cfg, game)
        QTimer.singleShot(delay * 1000, start_game)

    def tool_running(self, cfg):
        """True while the tool's program runs (its settings files are then not ours to edit)."""
        name = Path(cfg["path"]).name.lower()
        self.running = running_prefixes()
        return any(name in cmd.lower() for cmd in wine_cmdlines(self.running).values())

    def prepare_unpatched(self, index, cfg, game):
        """A game the tool has not patched yet. MTool: put the game into MTool's library and make it the last
        game, start MTool, and say which one button patches and starts it. Other cases: say what to do."""
        tool_dir = Path(cfg["path"]).parent
        info = engines.detect(game)
        hook = mtool.hook_for(info["engine"], engines.architecture(game))
        if not (hook and mtool.is_tool_dir(tool_dir)):
            if self.run_tool(index, cfg):
                QApplication.clipboard().setText(windows_path(game))
                QMessageBox.information(
                    self, tr("{name} has not patched this game yet").format(name=cfg['name']),
                    tr("{name} connects to a game it has patched once ({engine} cannot be set up from "
                       "here).\n\nIn {name}: drag the game's exe into it (its Windows path is on the "
                       "clipboard:\n{windows_path}) and press Start Game.\n\nAfter that, Launch with {name} "
                       "starts it by itself."
                    ).format(name=cfg['name'], engine=info['engine'], windows_path=windows_path(game)))
            return
        if self.tool_running(cfg):
            QMessageBox.information(
                self, tr("Close {name} first").format(name=cfg['name']),
                tr("{name} is open, and it keeps its settings in memory, so the launcher can't set the game "
                   "for it.\n\nClose {name} and use Launch with {name} again."
                ).format(name=cfg['name']))
            return
        entry = self.library.get(game) or {}
        try:
            mtool.register_game(tool_dir, game, hook, engines.architecture(game) == "x64",
                                entry.get("site_name") or entry.get("name") or game.parent.name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("Could not set up {name}").format(name=cfg['name']), str(error))
            return
        if self.run_tool(index, cfg):
            QMessageBox.information(
                self, tr("{name} is ready").format(name=cfg['name']),
                tr("{name} is open with this game selected.\n\nPress \"re-Launch Last Game\" in {name} once: "
                   "it patches the game and starts it. From then on, Launch with {name} starts it by itself, "
                   "with no click.").format(name=cfg['name']))

    def launch_through(self, cfg, game):
        """Start the game the way a tool wants: its patched exe (MTool_Game.exe) with the tool's DLL overrides,
        else the normal exe. Play time and the "closed soon after launch" check stay with the library game."""
        name, dlls = cfg.get("game_exe", ""), cfg.get("dll_overrides", "")
        target = game.parent / name if name else game
        if name and not target.is_file():
            target = game                    # e.g. MTool leaves NW.js / RPG Maker games with their own exe
        if WINDOWS:
            dlls = ""                        # Windows loads the DLLs next to the exe first by itself
        if target == game and not dlls:
            self.launch_game()
            return
        s = self.current_settings()
        if dlls:
            s["launch_options"] = (f"WINEDLLOVERRIDES={shlex.quote(dlls)} " + (s.get("launch_options") or "")).strip()
        if not self.runtime_missing:
            self.save_profile()
        self.add_to_library(game)
        entry = self.library.get(game)
        started = self.launch(target, tr("Launched {name} with {name2}"
                                      ).format(name=entry['name'], name2=cfg['name']), settings=s,
                              prefix=self.tool_prefix(cfg) or self.current_prefix())
        if started and getattr(self, "watch", None):
            self.watch["exe"] = game                 # tracking and failure messages belong to the library game
            self.play_launch["path"] = str(game)

    def run_tool(self, index, cfg=None):
        cfg = cfg or self.tools()[index]
        exe = Path(cfg["path"]).expanduser()
        if not exe.is_file():
            QMessageBox.warning(self, tr("Tool not found"), tr("Could not find:\n{exe}\n\nFix it in Settings → "
                                                           "Tool buttons."
                                                        ).format(exe=exe))
            return
        game = self.game
        windows = exe.suffix.lower() == ".exe"
        # .exe tools get Windows paths (Z:\...), so they work even when the tool lives inside drive_c
        conv = windows_path if windows else str
        values = {"game": conv(game) if game else "", "dir": conv(game.parent) if game else "",
                  "tooldir": conv(exe.parent)}
        try:
            args = expand_template(cfg["args"], values)
        except ValueError as error:
            QMessageBox.warning(self, tr("Invalid arguments"), str(error))
            return
        name = cfg["name"] or exe.stem
        if windows:
            prefix = self.tool_prefix(cfg)                                      # None = the selected game's
            return bool(self.launch(exe, tr("{name} started").format(name=name), is_tool=True, tool_args=args, prefix=prefix))
        if WINDOWS:
            self.start_windows_tool(exe, args, name)
            return
        if exe.suffix.lower() in (".bat", ".cmd"):
            QMessageBox.warning(self, tr("Can't run this file"), tr("{name} is a Windows batch file. Point the "
                                                                "button at the program it starts (.exe), which "
                                                                "then runs in the game's prefix."
                                                             ).format(name=exe.name))
            return
        if os.access(exe, os.X_OK):
            command = [str(exe)]
        elif exe.suffix.lower() == ".sh":
            command = ["bash", str(exe)]
        elif exe.suffix.lower() == ".py":
            command = ["python3", str(exe)]
        else:
            QMessageBox.warning(self, tr("Can't run this file"), tr("{exe}\n\nIt is not executable (chmod +x) and "
                                                                "not a .exe, .sh or .py file."
                                                             ).format(exe=exe))
            return
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log = LOG_DIR / "tools.log"
        try:
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(f"\n# {datetime.now():%Y-%m-%d %H:%M:%S}  {shlex.join(command + args)}\n")
                handle.flush()
                proc = track(subprocess.Popen(command + args, cwd=str(exe.parent), stdout=handle,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        start_new_session=True, env=child_env()))
        except OSError as error:
            QMessageBox.critical(self, tr("{name} failed").format(name=name), str(error))
            return
        self.set_status(tr("{name} started").format(name=name), "ok")

        def check():
            code = proc.poll()
            if code not in (None, 0):
                self.set_status(tr("{name} exited with code {code} — see {short_path}"
                                ).format(name=name, code=code, short_path=short_path(log)), "bad")
        QTimer.singleShot(3000, check)

    def start_windows_tool(self, path, args, name):
        """A tool that is no .exe (a script, a shortcut): opened the way a double-click does."""
        try:
            os.startfile(str(path), arguments=subprocess.list2cmdline(args), cwd=str(path.parent))
        except OSError as error:
            QMessageBox.critical(self, tr("{name} failed").format(name=name), str(error))
            return
        self.set_status(tr("{name} started").format(name=name), "ok")

    # ------------------------------------------------------
    # Unity Translator
    # ------------------------------------------------------

    def install_unity_translator(self):
        game = self.game
        if not game or not game.is_file():
            QMessageBox.warning(self, tr("Game not found"), tr("Select the Unity game's .exe first."))
            return
        if str(game) in self.play_now:
            QMessageBox.warning(self, tr("Game is running"), tr("Close the game first: its DLLs can't be replaced "
                                   "while it runs."))
            return
        info = engines.detect(game)
        if not info["engine"].startswith("Unity"):
            QMessageBox.warning(self, tr("Unity game not detected"),
                                tr("This looks like: {engine}").format(engine=info['engine']))
            return
        unity_type = "il2cpp" if "IL2CPP" in info["engine"] else "mono"
        arch = engines.architecture(game)
        if arch is None:
            QMessageBox.warning(self, tr("Architecture unknown"), tr("Could not tell whether it is x86 or x64."))
            return
        package = bepinex_dir() / f"{unity_type}-{arch}"
        xunity = xunity_dir(unity_type == "il2cpp")
        missing = [k for k, d in ((f"{unity_type}-{arch}", package),
                                  ("xunity-il2cpp" if unity_type == "il2cpp" else "xunity-mono", xunity))
                   if not d.is_dir() or core.package_too_old(k, d, game.parent)]
        if missing:
            unknown = [k for k in missing if k not in core.UNITY_PACKAGES]
            if unknown:
                QMessageBox.warning(self, tr("No package"), tr("There is no BepInEx package for Unity {upper} "
                                                           "{arch} games. Put one in\n{package}"
                                                        ).format(upper=unity_type.upper(), arch=arch, package=package))
                return
            names = "\n".join("• " + core.UNITY_PACKAGES[k][0] for k in missing)
            if not ask(self, tr("Download Unity Translator"),
                       tr("Download the official packages (GitHub / builds.bepinex.dev, checksum checked) "
                          "into\n{short_path}?\n\n{names}"
                       ).format(short_path=short_path(P.unity_tools_dir), names=names), tr("Download")):
                return
            self.set_status(tr("Downloading BepInEx / XUnity…"), "info")

            def work():
                try:
                    for k in missing:
                        core.fetch_unity_package(k, P.unity_tools_dir, CACHE_DIR / "downloads", replace=True)
                    return None
                except Exception as error:
                    return error

            def done(error):
                if error:
                    self.set_status(tr("Download failed: {error}").format(error=error), "bad")
                    return
                self.set_status(tr("Unity Translator packages downloaded"), "ok")
                if self.game == game:
                    self.install_unity_translator()

            bridge().run(work, done)
            return
        plan = core.plan_unity_install(game.parent, unity_type, package, xunity)
        if plan.get("error"):
            QMessageBox.warning(self, tr("Unity Translator"), plan["error"])
            return
        pkg_v, xu_v = plan["versions"]
        have = plan["have"]
        lines = [tr("Unity {upper} {arch}").format(upper=unity_type.upper(), arch=arch), str(game), ""]
        if have["bepinex"]:
            lines.append(tr("Installed now: BepInEx {value}").format(value=have['bepinex_version'] or '?')
                         + (f", XUnity {have['xunity_version']}" if have["xunity_version"] else ""))
        lines.append(tr("Package: BepInEx {value}, XUnity {value2}"
                     ).format(value=pkg_v or '?', value2=xu_v or '?'))
        lines += plan["skipped"]
        if not plan["copy"]:
            QMessageBox.information(self, tr("Unity Translator"), "\n".join(lines + ["", tr("Nothing to update.")]))
            return
        lines += ["", tr("Every file that gets replaced is backed up first; Tools → Undo Unity Translator "
                     "puts the game folder back. Your BepInEx config and translations are not touched."), "",
                  tr("Copy BepInEx / XUnity into this game folder?")]
        if not ask(self, tr("Install Unity Translator"), "\n".join(lines), tr("Install")):
            return
        try:
            backup = core.install_packages(game.parent, plan["copy"])
        except Exception as error:
            QMessageBox.critical(self, tr("Installation failed"), tr("{error}\n\nNothing was restored automatically; "
                                                                 "Tools → Undo Unity Translator can put back what "
                                                                 "was copied."
                                                              ).format(error=error))
            return
        self.set_status(tr("Unity Translator installed ({upper} {arch})"
                        ).format(upper=unity_type.upper(), arch=arch), "ok")
        self.update_engine_label()
        QMessageBox.information(
            self, tr("Unity Translator installed"),
            tr("Backup: {short_path}\n\nStart the game once so BepInEx and XUnity create their config."
            ).format(short_path=short_path(backup)))

    def restore_unity_translator(self):
        game = self.game
        if not game or not game.is_file():
            QMessageBox.warning(self, tr("Game not found"), tr("Select the game first."))
            return
        backups = core.list_backups(game.parent)
        # backups from before the current format: a hidden "*-unity-backup" folder with only the loader files
        old = next((d for d in sorted(game.parent.glob(".*-unity-backup"))
                    if d.name != core.BACKUP_DIR_NAME and d.is_dir()), None)
        if not backups:
            extra = (tr("\n\nAn older backup (only the 4 loader files, from before this version) is in\n{old}"
                     ).format(old=old)
                     if old is not None and any(old.iterdir()) else "")
            QMessageBox.information(self, tr("Undo Unity Translator"), tr("No install backups for this game.") + extra)
            return
        if str(game) in self.play_now:
            QMessageBox.warning(self, tr("Game is running"), tr("Close the game first."))
            return
        names = [b.name for b in backups]
        choice, ok = QInputDialog.getItem(self, tr("Undo Unity Translator"),
                                          tr("Put the game folder back to before the install of:"), names, 0, False)
        if not ok:
            return
        backup = backups[names.index(choice)]
        if not ask(self, tr("Undo Unity Translator"),
                   tr("Remove the files that install added and put back the files it replaced "
                      "({choice})?\n\nFiles the game made since (configs, logs, translations) stay."
                   ).format(choice=choice), tr("Undo install"), tr("Keep it")):
            return
        try:
            manifest = core.restore_install(game.parent, backup)
        except Exception as error:
            QMessageBox.critical(self, tr("Undo failed"), str(error))
            return
        self.update_engine_label()
        self.set_status(tr("Unity Translator undone: {count} files removed, {count2} put back"
                        ).format(count=len(manifest['created']), count2=len(manifest['replaced'])), "ok")
