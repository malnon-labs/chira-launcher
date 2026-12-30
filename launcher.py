#!/usr/bin/env python3
"""Chira Launcher: a light launcher for your game folders; runs Windows games on Linux with Proton or Wine.

Compact tabbed UI with per-game profiles, a library with covers, engine
detection, logs and a Stop button. Settings live in the config folder
(chira_settings.APP_ID): settings-v2.json, profiles-v2.json and library.json.

Modules next to this file:
  chira_common.py    constants, helpers, imports
  chira_dialogs.py   dialogs and widgets
  chira_ui_theme.py  theme editor + background (ThemeMixin)
  chira_ui_library.py library tab, reviews, covers (LibraryMixin)
  chira_launch.py    launch, play tracking, installs (LaunchMixin)
  chira_engines.py  engine detection
  chira_library.py  library storage, folder scan, display names
  chira_covers.py   cover search (Steam, DLsite, VNDB)
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chira_i18n import tr  # noqa: E402
from chira_common import *  # noqa: E402,F401,F403
from chira_dialogs import *  # noqa: E402,F401,F403
from chira_ui_theme import THEME_DEFAULTS, ThemeMixin, clean_theme  # noqa: E402
from chira_ui_library import CardDelegate, LibraryMixin  # noqa: E402
from chira_ui_gamepage import GamePageMixin  # noqa: E402
from chira_ui_history import HistoryPage  # noqa: E402
from chira_ui_update import BugReportDialog, UpdateDialog, WhatsNewDialog, WHATS_NEW_FILE  # noqa: E402
import chira_update as update  # noqa: E402
from chira_launch import LaunchMixin  # noqa: E402
from chira_icons import menu_icon, set_icon, tab_icon  # noqa: E402



THIRD_PARTY_HTML = tr("""
   <h3>Third-party software</h3>
   <p>Chira Launcher is an independent project. It is not affiliated with, sponsored by or endorsed by any
   project below; the names are used only to say what Chira works with.</p>
   <p><b>Downloaded only when you ask for it</b> (from the official release pages, checked against fixed
   SHA-256 sums where the launcher pins them; not part of Chira):</p>
   <ul>
   <li><a href="https://github.com/anomalyco/opencode">opencode</a>: the helper behind Ask AI. MIT licence.</li>
   <li><a href="https://github.com/BepInEx/BepInEx">BepInEx</a>: plugin loader used by the Unity Translator.
   LGPL-2.1 licence.</li>
   <li><a href="https://github.com/bbepis/XUnity.AutoTranslator">XUnity.AutoTranslator</a>: the translator
   plugin the Unity Translator installs. MIT licence.</li>
   <li>RPG Maker run-time packages (RTP): from their publishers' own download pages, under the publishers'
   terms.</li>
   <li><a href="https://github.com/mtkennerly/ludusavi-manifest">Ludusavi manifest</a>: where games keep their
   saves (data from PCGamingWiki), fetched when Find save game needs it. MIT licence.</li>
   </ul>
   <p><b>Programs it uses if you have them</b> (not included): Proton / GE-Proton, Wine, winetricks, Gamescope,
   Steam, 7-Zip. Each has its own licence.</p>
   <p><b>Bundled in the download:</b> Python (PSF licence) and Qt 6 through PySide6 (LGPL-3.0), plus the
   PyInstaller bootloader (GPL-2.0 with an exception for the programs it packs). The button and menu icons
   are from <a href="https://lucide.dev">Lucide</a> (ISC licence, <code>icons/LICENSE</code>). Their licence texts are
   available from their projects.</p>
   <p>Chira itself is distributed under the GNU General Public License v3.0 or later, without any warranty.</p>
   """)


def logo_file():
    """The bundled cherry logo (PNG), next to the program when frozen, else in packaging/; None if missing."""
    base = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parent / "packaging"
    return base / "chira.png" if (base / "chira.png").is_file() else None


def logo_label(size):
    """A QLabel showing the logo at `size` px (empty when the file is missing)."""
    label = QLabel()
    path = logo_file()
    if path:
        label.setPixmap(QPixmap(str(path)).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return label


class Launcher(GamePageMixin, LibraryMixin, ThemeMixin, LaunchMixin, QWidget):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.restart_into = None            # the command to start after closing (update, new language)

        self.protons = find_protons()
        self.profiles = load_profiles()
        self.library = lib.Library()
        self.icons = {}
        self.game = None
        self.loading = False
        self.prefix_prev_index = 0
        self.loading_view = False
        self.running = {}
        self.log_runs = {}          # log file -> the launch it belongs to
        self.play_now = {}           # exe path -> last time it was seen running
        self.play_saved = 0
        self.windowless = {}         # exe path -> since when a running game has no window (look_for_windows)
        self.stray_game = None
        self.prefix_ok = set()       # (prefix, runtime) pairs the user said "launch anyway" to this session
        self.launched = {}           # exe path -> {"key", "prefix", "sid"} of launches from here
        self.sessions = set()        # session ids of processes started from here (games, tools)
        self.tool_runs = {}          # prefix key -> running winetricks Popen
        self.runtime_missing = None  # (game, saved runtime) when the saved runtime is not installed
        self.engine_cache = {}
        self.engine_gen = 0
        self.cover_job = False
        self.cover_lock = threading.Lock()
        self.cover_cancel = threading.Event()
        self.cover_queue = []        # (path, queries, want_cover, want_tags, name), shared with workers
        self.cover_pending = {}      # path -> (entry, want_cover, want_tags), GUI thread only
        self.cover_stats = {}
        self.cover_restart = False   # start again after the running fetch has stopped
        covers.NSFW = bool(self.profiles.get("ui", {}).get("nsfw_sources", False))
        covers.LANGUAGE = i18n.content_language(self.profiles.get("ui", {}))
        self.load_sites_off()
        PRIVATE_BROWSER[0] = bool(self.profiles.get("ui", {}).get("private_browser", True))
        lib.NAME_RULES[:] = self.profiles.get("ui", {}).get("name_rules", [])
        self.show_hidden = False                 # Filter → Show hidden games (not remembered)
        if core.migrate_tools(self.profiles.setdefault("ui", {})):     # the old single Translator button
            write_json(PROFILES_FILE, self.profiles)
        self.migrate_library()
        self.theme_cfg = {**THEME_DEFAULTS, **clean_theme(self.profiles.get("ui", {}).get("theme", {}))}
        self.system_font = QFont(QApplication.font())
        self.bg_source = QPixmap()
        self.bg_cache = None
        self.bg_key = None
        self.bg_shift = (0.0, 0.0)
        self.parallax_timer = QTimer(self)
        self.parallax_timer.setInterval(33)
        self.parallax_timer.timeout.connect(self.parallax_tick)

        self.build_ui()
        guard_wheel(self)
        self.apply_theme(self.theme_cfg)
        self.fill_runtime_combo()
        self.fill_prefix_combo()
        last = self.profiles.get("ui", {}).get("last_game")
        self.game = Path(last) if last and os.path.isfile(last) else None
        self.fill_game_combo()
        self.on_game_changed()
        self.loading_done = True
        self.refresh_library()
        self.set_status(tr("Ready") if WINDOWS else
                        tr("Ready · {count} Proton versions found").format(count=len(self.protons)), "ok")
        self.resize(680, 390)
        geometry = self.profiles.get("ui", {}).get("geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))

        QTimer.singleShot(400, self.startup_tasks)

        self.monitor = QTimer(self)
        self.monitor.timeout.connect(self.check_running)
        self.monitor.start(2000)
        self.check_running()

    def startup_tasks(self):
        ui = self.profiles.setdefault("ui", {})
        # (settings that can't be read are no first start: the setup could not save its answers either)
        if not P.unreadable and (not P.data["setup_done"] or ui.get("setup_resume")):
            self.run_setup()
        else:
            if "nsfw_sources" not in ui:
                ui["nsfw_sources"] = False
                write_json(PROFILES_FILE, self.profiles)
            self.show_whats_new()
        self.load_last_save_job()
        self.auto_covers()
        QTimer.singleShot(5000, self.ai_words)
        opencode = ocsetup.find()
        if opencode:       # `opencode run --help` takes seconds: learn the flags now, not when Ask AI is clicked
            bridge().run(lambda: ocsetup.run_flags(opencode), lambda _: None)

    def set_nsfw(self, on):
        ui = self.profiles.setdefault("ui", {})
        if bool(ui.get("nsfw_sources")) == on:
            return
        ui["nsfw_sources"] = on
        write_json(PROFILES_FILE, self.profiles)
        if self.cover_job:
            self.stop_covers()          # workers read covers.NSFW: don't mix results of both settings
        covers.NSFW = on
        self.fill_tag_combo()
        self.refresh_library()
        if on:
            # look again where only the safe sites were asked
            for e in self.library.games.values():
                if not e.get("site_tags_nsfw"):
                    e.pop("site_tags", None)
                if not e.get("site_name") and not e.get("custom_name"):
                    e.pop("site_name_tried", None)
            self.set_status(tr("Adult sites on: looking up covers, names and tags again…"), "info")
            if self.cover_job:
                self.cover_restart = True      # cover_all_done starts it once the old fetch has stopped
            else:
                self.auto_covers(force=True)
        else:
            self.set_status(tr("Adult sites off: only Steam, GOG, Epic, itch.io, Lutris and VNDB are used"), "info")

    def find_duplicates(self):
        dialog = DuplicatesDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def storage_warning(self):
        bad, fixed = sorted(lib.UNREADABLE | P.unreadable), sorted(lib.RECOVERED | P.recovered)
        if fixed:
            self.set_status(tr("Recovered {join} from its backup (.bak)"
                            ).format(join=', '.join(Path(p).name for p in fixed)), "warn")
        if bad:
            QMessageBox.warning(self, tr("Settings file damaged"),
                                tr("These files exist but could not be read:\n\n") + "\n".join(bad) +
                                tr("\n\nThey are NOT overwritten while the launcher runs, so nothing is lost. "
                                   "Changes you make now to that data will not be saved. Fix or restore the "
                                   "file (a .bak copy may be next to it), then restart the launcher."))

    def hasHeightForWidth(self):
        """On Windows, Qt keeps a window with wrapped texts at its preferred height or more, not its minimum. The
        banner is a share of the page's height, so each try to make the window smaller made it larger."""
        return not WINDOWS and super().hasHeightForWidth()

    def closeEvent(self, event):
        """Remember window size and position for the next start."""
        ui = self.profiles.setdefault("ui", {})
        ui["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        self.save_notes()                 # notes typed in the last 0.7 s
        self.library.save()               # play time since the last minute save
        write_json(PROFILES_FILE, self.profiles)
        if getattr(self, "cover_cancel", None):
            self.cover_cancel.set()
        if getattr(self, "save_job", None) is not None and self.save_job.running:
            self.stop_save_job()          # Get saves for all games: finish the game being copied, then stop
            self.save_job.flush()         # its last results are kept too
            bulk.save_job(self.save_job, self.SAVE_JOB_FILE)
        super().closeEvent(event)

    def migrate_library(self):
        """Put games known from recent/profiles into the library once."""
        changed = False
        ui = self.profiles.setdefault("ui", {})
        for path in load_recent() + [Path(p) for p in self.profiles["games"]]:
            if str(path) in self.library.removed:
                continue                  # removed by the user: stays removed
            if os.path.isfile(path) and self.library.get(path) is None:
                self.library.add(path, engines.label(engines.detect(path)), save=False)
                changed = True
        if not ui.get("vr_session_migrated"):
            # VR "Off" used to mean "whatever the desktop session has"; that choice is now "Session default".
            # Games known before this change keep it; new games get the new "Off" (VR hidden).
            for prof in self.profiles["games"].values():
                if isinstance(prof, dict) and prof.get("vr_mode", "off") == "off":
                    prof["vr_mode"] = "session"
            ui["vr_session_games"] = sorted(p for p in self.library.games if p not in self.profiles["games"])
            ui["vr_session_migrated"] = True
            write_json(PROFILES_FILE, self.profiles)
        if changed:
            self.library.save()

    # ------------------------------------------------------
    # UI
    # ------------------------------------------------------

    def build_about_tab(self):
        """About: logo, version, licence, and the third-party software the launcher downloads or bundles."""
        page = QWidget()
        box = QVBoxLayout(page)
        head = QHBoxLayout()
        head.addWidget(logo_label(64))
        self.about_title = QLabel()
        self.about_title.setTextFormat(Qt.RichText)
        self.about_title.setOpenExternalLinks(True)
        head.addWidget(self.about_title, 1)
        box.addLayout(head)
        self.about_text = QTextBrowser()
        self.about_text.setOpenExternalLinks(True)
        self.about_text.setFrameShape(QFrame.NoFrame)
        box.addWidget(self.about_text, 1)
        self.style_about()
        return page

    def style_about(self):
        """(Re)fill the About tab with the link colour of the current theme (the default is dark blue)."""
        link = theme.color("accent_label")
        self.about_title.setText(
            tr("<h2>{app_name}</h2>Version {app_version} · free software, GPL-3.0-or-later<br><a "
               "style='color:{link}' "
               "href='https://github.com/malnon-labs/chira-launcher'>github.com/malnon-labs/chira-launcher</a>"
            ).format(app_name=APP_NAME, app_version=APP_VERSION, link=link))
        self.about_text.document().setDefaultStyleSheet(f"a {{ color: {link}; }}")
        self.about_text.setHtml(THIRD_PARTY_HTML)
    def build_ui(self):
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        root.addWidget(self.tabs)

        # --- Game tab: the game's page (chira_ui_gamepage); this is its Launch settings form ---
        page = QWidget()
        grid = QGridLayout(page)
        grid.setColumnStretch(1, 1)

        # The game dropdown is no longer shown (games are picked in the Library), but it still holds the
        # current game and its order.
        self.game_combo = QComboBox(self)
        self.game_combo.hide()
        self.game_combo.currentIndexChanged.connect(self.on_game_combo_changed)

        self.game_path_label = WrapLabel(grey=True)
        self.engine_label = WrapLabel()

        self.runtime_combo = QComboBox()
        self.runtime_combo.currentIndexChanged.connect(self.on_setting_changed)

        self.prefix_combo = QComboBox()
        self.prefix_combo.currentIndexChanged.connect(self.on_prefix_changed)
        open_prefix = QToolButton()
        set_icon(open_prefix, "folder-open")
        open_prefix.setToolTip(tr("Open this prefix's AppData folder (saves, configs)"))
        open_prefix.clicked.connect(self.open_prefix_appdata)

        self.prefix_label = WrapLabel(grey=True)

        labels = []

        def form_label(text):
            label = QLabel(text)
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            labels.append(label)
            return label

        def block(*parts):
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 0, 0, 0)
            for part, stretch in parts:
                row.addWidget(part, stretch)
            return w

        grid.addWidget(form_label(tr("Engine")), 0, 0)
        grid.addWidget(self.engine_label, 0, 1)
        grid.addWidget(self.game_path_label, 1, 1)
        # Runtime and Prefix side by side when the window is wide enough, stacked when not
        runtime = block((form_label(tr("Runtime")), 0), (self.runtime_combo, 1))
        prefix = QWidget()
        pbox = QGridLayout(prefix)
        pbox.setContentsMargins(0, 0, 0, 0)
        pbox.setHorizontalSpacing(grid.horizontalSpacing() if grid.horizontalSpacing() >= 0 else 6)
        pbox.addWidget(form_label(tr("Prefix")), 0, 0)
        pbox.addWidget(self.prefix_combo, 0, 1)
        pbox.addWidget(open_prefix, 0, 2)
        pbox.addWidget(self.prefix_label, 1, 1, 1, 2)
        pbox.setColumnStretch(1, 1)
        self.runtime_prefix = SideBySide([runtime, prefix], min_each=330)
        grid.addWidget(self.runtime_prefix, 2, 0, 1, 2, Qt.AlignTop)
        self.options_edit = QLineEdit()
        self.options_edit.setPlaceholderText("PROTON_LOG=1 %command% -windowed")
        self.options_edit.setToolTip(tr("Steam style: KEY=value sets environment variables · a wrapper before "
                                        "%command% · game arguments after it.\n/path/to/proton run overrides "
                                        "Runtime · STEAM_COMPAT_DATA_PATH (Proton) or WINEPREFIX (System Wine) "
                                        "overrides Prefix.\nKEY=value here wins over the checkboxes and VR."))
        if WINDOWS:
            self.options_edit.setPlaceholderText("%command% -windowed")
            self.options_edit.setToolTip(tr("Steam style: KEY=value sets environment variables · a program before "
                                            "%command% starts the game · game arguments after it."))
        self.options_edit.textChanged.connect(self.on_setting_changed)
        options_hint = set_role(QLabel(tr("KEY=value sets env vars · wrapper %command% args")), "hint")
        options_hint.setToolTip(self.options_edit.toolTip())
        self.jp_cb = QCheckBox(tr("Japanese locale (ja_JP.UTF-8)"))
        self.jp_cb.setToolTip(tr("Fixes garbled text and start crashes in many Japanese games"))
        self.protonlog_cb = QCheckBox(tr("Proton log"))
        self.protonlog_cb.setToolTip(tr("PROTON_LOG=1, saved in the logs folder"))
        self.gamescope_cb = QCheckBox(tr("Gamescope (fullscreen)"))
        self.gamescope_cb.setToolTip(tr("gamescope -f at the size of the screen the launcher is on "
                                        "(Settings → Gamescope to change). Skipped when the launch options "
                                        "already start gamescope."))
        self.nvapi_cb = QCheckBox(tr("Disable NVAPI"))
        self.nvapi_cb.setToolTip(tr("For diagnosing D3D12 / NVAPI crashes"))
        if WINDOWS:
            self.jp_cb.setText(tr("Japanese locale (Locale Emulator)"))
        self.options_panel = QWidget()
        panel = QGridLayout(self.options_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.addWidget(self.options_edit, 0, 0)
        panel.addWidget(options_hint, 1, 0)
        boxes = (self.jp_cb, self.gamescope_cb, self.protonlog_cb, self.nvapi_cb)
        for cb in boxes:
            cb.toggled.connect(self.on_setting_changed)
        panel.addWidget(SideBySide(boxes, min_each=170, spacing=12), 2, 0)
        grid.setRowMinimumHeight(3, 8)
        options_label = form_label(tr("Options"))
        options_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        options_label.setContentsMargins(0, 5, 0, 0)
        grid.addWidget(options_label, 4, 0)
        grid.addWidget(self.options_panel, 4, 1)
        # VR: this game's VR mode (saved per game like everything above)
        self.vr_combo = QComboBox()
        for key, label in vr_modes():
            self.vr_combo.addItem(label, key)
        self.vr_combo.setToolTip(tr("Per launch only, nothing global changes. Off hides your desktop VR setup "
                                    "(WiVRn / OpenComposite) from the game; Session default passes it through. "
                                    "Big VR titles: use the Universal VR Launcher."))
        self.vr_combo.currentIndexChanged.connect(self.on_setting_changed)
        self.wow64_cb = QCheckBox(tr("WoW64 (32-bit VR games)"))
        self.wow64_cb.setToolTip(tr("PROTON_USE_WOW64=1, needed for 32-bit VR games. Use a per-game prefix: "
                                    "a prefix keeps the mode it was created with."))
        self.wow64_cb.toggled.connect(self.on_setting_changed)
        self.vr_hint = set_role(QLabel(""), "hint")
        self.vr_hint.setWordWrap(True)
        self.vr_hint.setMinimumWidth(1)
        vr_panel = QWidget()
        vr_box = QGridLayout(vr_panel)
        vr_box.setContentsMargins(0, 0, 0, 0)
        vr_box.addWidget(self.vr_combo, 0, 0)
        vr_box.addWidget(self.wow64_cb, 0, 1)
        vr_box.addWidget(self.vr_hint, 1, 0, 1, 2)
        vr_box.setColumnStretch(0, 1)
        grid.setRowMinimumHeight(5, 8)
        grid.addWidget(form_label("VR"), 6, 0)
        grid.addWidget(vr_panel, 6, 1)
        grid.setRowStretch(7, 1)
        if WINDOWS:                       # what only exists around Proton; the widgets stay, for the code that reads them
            for w in (self.runtime_prefix, self.gamescope_cb, self.protonlog_cb, self.nvapi_cb, self.wow64_cb):
                w.hide()
        width = max(l.fontMetrics().horizontalAdvance(l.text()) for l in labels) + 4
        for l in labels:                  # one label column, also inside the side-by-side blocks
            l.setFixedWidth(width)
        self.tabs.addTab(self.build_game_page(page), tab_icon("gamepad-2"), tr("Game"))

        # --- Library tab ---
        page = QWidget()
        box = QVBoxLayout(page)
        row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("Search library (name, folder, engine, tag)…"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.refresh_library)
        self.build_search_extras()
        add_folder = set_icon(set_role(QPushButton(tr("Add folder…")), "secondary"), "folder-plus")
        add_folder.setToolTip(tr("Scan a folder (e.g. one of your dated folders) for games"))
        add_folder.clicked.connect(self.add_folder)
        more = QToolButton()
        set_icon(more, "ellipsis")
        more.setToolTip(tr("More library actions"))
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        menu.addAction(menu_icon("file-plus"), tr("Add a game's exe…"), self.browse_game)
        menu.addSeparator()
        menu.addAction(menu_icon("images"), tr("Fetch missing covers, descriptions + site tags now"),
                       lambda: self.auto_covers(force=True))
        menu.addAction(menu_icon("circle-stop"), tr("Stop cover / site-tag fetch"), self.stop_covers)
        menu.addAction(menu_icon("sparkles"), tr("Translate names with AI (romaji / machine-translated)"),
                       lambda: self.ai_names(manual=True))
        menu.addSeparator()
        self.undo_action = menu.addAction(menu_icon("undo-2"), tr("Undo remove"), self.undo_remove)
        self.undo_action.setEnabled(bool(self.library.undo))
        menu.addAction(menu_icon("copy"), tr("Find duplicate games…"), self.find_duplicates)
        menu.addAction(menu_icon("file-down"), tr("Export library…"), self.export_library_dialog)
        menu.addAction(menu_icon("chart-column"), tr("Play report"), self.play_report)
        menu.addSeparator()
        menu.addAction(menu_icon("refresh-cw"), tr("Re-detect engines"), self.redetect_engines)
        menu.addAction(menu_icon("file-x"), tr("Remove games whose exe is gone"), self.prune_library)
        more.setMenu(menu)
        row.addWidget(self.search_edit, 1)
        row.addWidget(add_folder)
        row.addWidget(more)
        box.addLayout(row)

        ui = self.profiles.setdefault("ui", {})
        row = QHBoxLayout()
        self.view_group = QButtonGroup(self)
        for key, name, tip in (("list", "list", tr("List view")), ("cards", "layout-grid", tr("Card view"))):
            button = QToolButton()
            set_icon(button, name)
            button.setToolTip(tip)
            button.setCheckable(True)
            button.setChecked(ui.get("view", "list") == key)
            button.setProperty("view", key)
            self.view_group.addButton(button)
            row.addWidget(button)
        self.view_group.buttonClicked.connect(self.on_view_changed)
        self.size_slider = QSlider(Qt.Horizontal)
        self.size_slider.setRange(30, 200)
        self.size_slider.setValue(int(ui.get("size", 54)))
        self.size_slider.setToolTip(tr("Cover / card size"))
        self.size_slider.setMaximumWidth(140)
        self.size_slider.setMinimumWidth(80)
        self.size_slider.valueChanged.connect(self.on_view_changed)
        row.addWidget(QLabel(tr("Size")))
        row.addWidget(self.size_slider)
        self.sort_combo = QComboBox()
        for key, text in (("folder", tr("By folder")), ("engine", tr("By engine")), ("tag", tr("By tag")),
                          ("played", tr("Last played")), ("time", tr("Most played")), ("name", tr("Name")),
                          ("added", tr("By date")), ("rating", tr("Rating"))):
            self.sort_combo.addItem(text, key)
        self.sort_combo.setCurrentIndex(max(self.sort_combo.findData(ui.get("sort", "folder")), 0))
        self.sort_combo.setToolTip(tr("Sort / group the library"))
        self.sort_combo.currentIndexChanged.connect(self.on_view_changed)
        self.sub_combo = QComboBox()
        self.sub_combo.setMinimumWidth(145)                 # this and the tags give way in a small window
        for key, text in (("played", tr("then Last played")), ("name", tr("then Name")), ("added", tr("then Date")),
                          ("time", tr("then Most played")), ("rating", tr("then Rating"))):
            self.sub_combo.addItem(text, key)
        self.sub_combo.setCurrentIndex(max(self.sub_combo.findData(ui.get("sub_sort", "played")), 0))
        self.sub_combo.setToolTip(tr("Order of the games inside each folder"))
        self.sub_combo.currentIndexChanged.connect(self.on_view_changed)
        self.folder_order_button = QToolButton()
        set_icon(self.folder_order_button, "arrow-up-down")
        self.folder_order_button.setToolTip(tr("Drag the folders into the order you want"))
        self.folder_order_button.clicked.connect(self.edit_folder_order)
        self.tag_combo = QComboBox()
        self.tag_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.tag_combo.setMinimumContentsLength(4)
        self.tag_combo.setToolTip(tr("Show only games with this tag"))
        self.tag_combo.currentIndexChanged.connect(self.on_view_changed)
        self.filter_button = QToolButton()
        self.filter_button.setText(tr("Filter"))
        self.filter_button.setPopupMode(QToolButton.InstantPopup)
        set_icon(self.filter_button, "funnel")
        self.filter_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.filter_menu = QMenu(self.filter_button)
        self.filter_menu.setToolTipsVisible(True)
        self.filter_menu.aboutToShow.connect(self.build_filter_menu)
        self.filter_button.setMenu(self.filter_menu)
        self.filter_button.setToolTip(tr("Show only some games: played / unplayed, engine, rated, notes, missing…"))
        dice = QToolButton()
        set_icon(dice, "shuffle")
        dice.setToolTip(tr("Pick a random game from the games shown"))
        dice.clicked.connect(self.random_game)
        row.addWidget(self.sort_combo)
        row.addWidget(self.sub_combo)
        row.addWidget(self.folder_order_button)
        row.addWidget(self.tag_combo, 1)
        row.addWidget(self.filter_button)
        row.addWidget(dice)
        box.addLayout(row)

        self.library_list = QListWidget()
        self.library_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.library_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.library_list.setTextElideMode(Qt.ElideRight)
        self.library_list.setUniformItemSizes(False)
        self.library_list.setItemDelegate(CardDelegate(self))
        self.library_list.setMouseTracking(True)            # cards and rows light up on hover
        self.library_list.viewport().setAttribute(Qt.WA_Hover, True)
        self.tint_selection(self.library_list)
        self.library_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.library_list.customContextMenuRequested.connect(self.library_menu)
        self.library_list.itemClicked.connect(self.library_clicked)
        self.library_list.currentItemChanged.connect(self.library_current_changed)    # arrow keys
        self.library_list.itemDoubleClicked.connect(self.library_double_clicked)
        self.sticky = QLabel(self.library_list.viewport())
        self.sticky.hide()
        self.sticky.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.library_list.verticalScrollBar().valueChanged.connect(self.update_sticky_header)
        self.library_list.viewport().installEventFilter(self)
        box.addWidget(self.library_list, 1)
        self.library_page = page
        self.tabs.addTab(page, tab_icon("library-big"), tr("Library"))

        self.library.on_moved = self.carry_settings
        self.history_page = HistoryPage(self.library, self.open_game_page, self.history_cleared)
        self.tabs.addTab(self.history_page, tab_icon("history"), tr("History"))

        # --- Settings tab: pages with their names on the left (a click shows one page) ---
        pages = SidePages(self.scrolled)
        ui = self.profiles.get("ui", {})

        def action(icon_name, title, slot, description, role="secondary"):
            row = set_icon(ActionRow(title, description, role), icon_name)
            row.clicked.connect(slot)
            return row

        def switch(icon_name, title, description, on, slot, tip=""):
            control = Switch(on)
            control.toggled.connect(slot)
            row = SettingRow(icon_name, title, description, control)
            if tip:
                row.setToolTip(tip)
            return row, control

        classic, self.classic_cb = switch("rotate-ccw", tr("Classic look"),
                                          tr("v0.1: system tabs, plain buttons, colours exactly as picked"),
                                          self.theme_cfg.get("ui_style") == "classic", self.set_classic_look)
        self.language_combo = QComboBox()
        self.language_combo.addItem(tr("Same as the system"), "")
        for code in i18n.available():
            self.language_combo.addItem(i18n.label(code), code)
        self.language_combo.setCurrentIndex(max(self.language_combo.findData(ui.get("language", "")), 0))
        self.language_combo.currentIndexChanged.connect(self.set_language)
        self.restart_button = set_icon(set_role(QPushButton(tr("Restart now")), "primary"), "refresh-cw")
        self.restart_button.clicked.connect(self.restart_app)
        self.restart_row = SettingRow("refresh-cw", tr("Restart Chira to use the new language"), "",
                                      self.restart_button)
        self.restart_row.setVisible(False)
        self.translate_combo = QComboBox()
        self.translate_combo.addItem(tr("Same as the interface"), "")
        for code in i18n.LANGUAGES:
            self.translate_combo.addItem(i18n.label(code), code)
        self.translate_combo.setCurrentIndex(max(self.translate_combo.findData(ui.get("translate_to", "")), 0))
        self.translate_combo.currentIndexChanged.connect(self.set_translate_to)
        pages.add(tr("Look"), "palette", [
            action("palette", tr("Theme…"), self.edit_theme,
                   tr("Background image, blur, tint, parallax, transparency, colours and style")),
            classic,
            SettingRow("languages", tr("Language"), tr("Of the interface; shows at the next start"),
                       self.language_combo, 200),
            self.restart_row,
            SettingRow("languages", tr("Translate games into"), tr("Names and descriptions translated from now on"),
                       self.translate_combo, 200)])

        self.gs_args = QLineEdit(ui.get("gamescope_args", ""))
        self.gs_args.setPlaceholderText(tr("empty = -f -W <screen width> -H <screen height>"))
        self.gs_args.editingFinished.connect(self.save_gamescope_args)
        gamescope = SettingRow("monitor", tr("Gamescope options"), tr("Used by a game's Gamescope checkbox"),
                               self.gs_args, 240)
        gamescope.setToolTip(tr("Arguments for the Gamescope checkbox, e.g.  -f -W 2560 -H 1440 -r 144"))
        pad, _ = switch(
            "gamepad-2", tr("Controller"), tr("Move around Chira with a gamepad while its window is active"),
            ui.get("gamepad", True), self.set_gamepad,
            tr("D-pad / left stick: move · A: press · B: back · X: right-click menu · Y: ⋯ menu or search · "
               "LB/RB: main tabs · Start: Launch · Select: Game ⇄ Library. Arrow keys and Enter work too."))
        logs = action("scroll-text", tr("Open logs folder"),
                      lambda: (LOG_DIR.mkdir(parents=True, exist_ok=True), open_path(LOG_DIR)),
                      tr("What every game printed at its last launch") if WINDOWS else
                      tr("Launcher and Proton logs of every game"))
        defaults = action("sliders-horizontal", tr("New-game defaults…"), self.edit_defaults,
                          tr("Options a game gets the first time you open it") if WINDOWS else
                          tr("Runtime, prefix and options a game gets the first time you open it"))
        folders = action("folders", tr("Folders && tools…"), self.edit_folders,
                         tr("Games folders, Unity packages, Locale Emulator") if WINDOWS else
                         tr("Games folders, prefixes, Unity packages, VR runtimes"))
        if WINDOWS:
            gamescope.setParent(self)
            gamescope.hide()
            pages.add(tr("Games"), "gamepad-2", [pad, defaults, folders, logs])
        else:
            pages.add(tr("Games"), "gamepad-2", [
                pad, defaults,
                action("download", tr("Download Proton…"), self.download_proton,
                       tr("GE-Proton or UMU-Proton from GitHub (about 500 MB, no admin rights)")),
                action("trash", tr("Proton versions…"), self.manage_protons,
                       tr("See how much room each added Proton takes and delete old ones")),
                gamescope, folders,
                action("folder-cog", tr("Open shared prefix AppData"), self.open_shared_appdata,
                       tr("Saves and settings of games in the shared prefix")),
                logs])

        adult, self.nsfw_cb = switch("shield", tr("Adult (18+) sites"), tr("For covers, names and tags"),
                                     bool(ui.get("nsfw_sources", False)), self.set_nsfw, NSFW_HELP)
        private, self.private_cb = switch(
            "venetian-mask", tr("Private browser window"), tr("Web pages open in incognito, out of your history"),
            PRIVATE_BROWSER[0], self.set_private_browser,
            tr("Searches from Diagnose, Find cover and Find save game open in a private window, so they stay "
               "out of your browser history"))
        ask, self.ask_save_cb = switch(
            "message-circle-question-mark", tr("Ask before Get this save installs"),
            tr("Off: installs right away (what it replaces is backed up; Undo)"),
            ui.get("save_install_ask", True), self.set_ask_save,
            tr("Find save game → Get this save: show where the files go and wait for Install"))
        self.engine_combo = QComboBox()
        self.engine_combo.addItems(saves.ENGINE_NAMES)
        self.engine_combo.setCurrentIndex(max(self.engine_combo.findText(ui.get("search_engine", "Google")), 0))
        self.engine_combo.currentTextChanged.connect(self.set_search_engine)
        from_cover, self.about_cover_cb = switch(
            "scroll-text", tr("Cover and description from the same page"),
            tr("A cover you pick brings its page's description; a page you choose brings its cover"),
            ui.get("about_from_cover", True), self.set_about_from_cover,
            tr("Find cover & name: the page the chosen cover came from (Steam, GOG, VNDB, DLsite, Ryuugames, "
               "Otomi) becomes the game's description page, and Overview → Choose page… also takes that page's "
               "cover. Off: the two are chosen separately (right-click a result → Use this page for the "
               "description still works)."))
        words, self.ai_words_cb = switch(
            "sparkles", tr("AI search words"), tr("Find games by nickname or genre: sends your game titles to Ask AI"),
            ui.get("ai_words", False), self.set_ai_words,
            tr("Needs Ask AI (Diagnose → Ask AI). One pass per new game; the words are saved, so searching "
               "itself stays offline. Only titles are sent."))
        pages.add(tr("Library && web"), "library-big", [
            adult, private, from_cover, words,
            SettingRow("search", tr("Default search engine"), tr("For Find save game → Search in browser"),
                       self.engine_combo, 150),
            ask,
            action("save", tr("Get saves for all games…"), lambda: self.get_all_saves(),
                   tr("Find and install saves for every game; one folder: right-click its name in the library")),
            action("globe", tr("Sites searched…"), self.edit_sites,
                   tr("Which sites Find cover, the cover fetch and Find save game ask")),
            action("shield", tr("Forum logins…"), self.forum_logins,
                   tr("Your login for F95zone or ULMF, for covers and the game's forum thread")),
            action("tags", tr("Tag preferences…"), self.edit_tag_prefs,
                   tr("Liked ♥ and disliked ✕ tags (tint in the library, filter)")),
            action("replace", tr("Name cleanup rules…"), self.edit_name_rules,
                   tr("Your own find → replace rules for game names"))])

        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(0, 1)
        self.tools_list = QListWidget()
        self.tools_list.itemDoubleClicked.connect(lambda *_: self.edit_tool())
        self.tools_list.currentRowChanged.connect(self.update_tool_actions)
        grid.addWidget(self.tools_list, 0, 0)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        self.tool_actions = {}
        moves = QHBoxLayout()
        for key, text, name, slot, tip in (
                ("add", tr("Add…"), "plus", self.add_tool, ""), ("edit", tr("Edit…"), "pencil", self.edit_tool, ""),
                ("remove", tr("Remove"), "trash", self.remove_tool, ""),
                ("up", "", "chevron-up", lambda: self.move_tool(-1), tr("Move up (first = the button's tool)")),
                ("down", "", "chevron-down", lambda: self.move_tool(1), tr("Move down"))):
            button = set_icon(set_role(QPushButton(text), "secondary"), name)
            button.clicked.connect(slot)
            button.setToolTip(tip)
            (moves if key in ("up", "down") else column).addWidget(button)
            self.tool_actions[key] = button
        column.addLayout(moves)
        column.addStretch(1)
        grid.addLayout(column, 0, 1)
        self.tools_list.setFixedHeight(column.sizeHint().height())
        hint = set_role(QLabel(tr("Programs you start next to your games: MTool, Textractor, LunaTranslator… "
                                  "One tool gets its own button by Launch; several share a Tools ▾ menu.")), "hint")
        hint.setWordWrap(True)
        grid.addWidget(hint, 1, 0, 1, 2)
        box.setContentsMargins(6, 4, 6, 4)
        pages.add(tr("Tool buttons"), "wrench", [box])

        delete_gemma = [action("trash", tr("Ask AI: delete {name}…").format(name=gemma.NAME), self.remove_gemma,
                               tr("Frees about {size} GB, if you downloaded it").format(size=gemma_size()), role="danger")]
        pages.add(tr("Help"), "circle-question-mark", [
            action("refresh-cw", tr("Check for updates…"), self.check_updates,
                   tr("Asks GitHub for the newest version, only when you press this")),
            action("triangle-alert", tr("Report a bug…"), self.report_bug,
                   tr("A new GitHub issue with your setup filled in; you read it before sending")),
            action("wand-sparkles", tr("Run setup again…"), self.run_setup, tr("The first-start questions")),
            action("sparkles", tr("Ask AI: remove helper…"), self.remove_ai_helper,
                   tr("Delete the opencode copy this launcher downloaded (yours is kept)"), role="danger"),
            *(delete_gemma if gemma.OFFERED else [])])
        self.tint_selection(pages.index)
        self.settings_pages = pages
        self.tabs.addTab(pages, tab_icon("settings"), tr("Settings"))
        self.tabs.addTab(self.build_about_tab(), tab_icon("info"), tr("About"))

        self.update_tools()

        # --- Always visible: status line + running indicator ---
        row = QHBoxLayout()
        self.status = WrapLabel(grey=True)
        self.status.setTextFormat(Qt.PlainText)
        self.run_label = QLabel()
        self.saves_chip = set_role(QPushButton(), "quiet")        # Get saves for all games: click to look
        self.saves_chip.setToolTip(tr("Get saves for all games: click to see how it is going"))
        self.saves_chip.clicked.connect(self.show_save_job)
        self.saves_chip.hide()
        self.save_job = self.save_dialog = None
        self.stray_chip = set_role(QPushButton(), "quiet")
        set_icon(self.stray_chip, "circle-stop")
        self.stray_chip.setToolTip(tr("This game's window is closed, but the game is still running in the background. "
                                      "Click to end it"))
        self.stray_chip.clicked.connect(self.stop_stray)
        self.stray_chip.hide()
        row.addWidget(self.status, 1)
        row.addWidget(self.stray_chip)
        row.addWidget(self.saves_chip)
        row.addWidget(self.run_label)
        root.addLayout(row)

    @staticmethod
    def scrolled(page):
        """Wrap a tab page in a see-through scroll area, so a long page never forces a tall window."""
        area = QScrollArea()
        area.setWidget(page)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        # See-through without a stylesheet: a stylesheet here would also switch the scroll bar from the
        # desktop style (Breeze) to Qt's plain fallback look.
        area.setAutoFillBackground(False)
        area.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        return area

    def set_classic_look(self, on):
        """Settings → Look: the v0.1.0 look, or back to the style used before (Console by default)."""
        cfg = dict(self.theme_cfg)
        ui = self.profiles.setdefault("ui", {})
        if on:
            if cfg.get("ui_style") != "classic":
                ui["style_before_classic"] = cfg.get("ui_style")
            cfg["ui_style"] = "classic"
        else:
            import chira_styles
            cfg["ui_style"] = ui.get("style_before_classic") or chira_styles.DEFAULT
        self.apply_theme(cfg)
        ui["theme"] = self.theme_cfg
        write_json(PROFILES_FILE, self.profiles)

    @staticmethod
    def tint_selection(view):
        """Darker selection fill so white text stays readable (Breeze #3daee9 + white = 2.49:1)."""
        pal = view.palette()
        pal.setColor(QPalette.Highlight, QColor(theme.color("primary")))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        view.setPalette(pal)

    def check_updates(self):
        dialog = UpdateDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.restart_path:
            if self.play_now and WINDOWS:  # only downloaded so far: main() starts the installer after Chira is closed
                self.restart_into = update.setup_command(dialog.restart_path, relaunch=False)
                self.set_status(tr("A game is running: the update is installed when you close Chira"), "warn")
            elif self.play_now:            # the update is in place already; it starts with the next launch
                self.set_status(tr("A game is running: close it first, or its play time would be miscounted"),
                                "warn")
            else:
                self.restart_into = (update.setup_command(dialog.restart_path) if WINDOWS else
                                     [str(dialog.restart_path)])        # main() starts it once this window is gone
                self.close()
        dialog.deleteLater()

    def show_whats_new(self):
        """Once, at the first start after Check for updates installed a new version: its notes (kept then, so
        nothing is asked from GitHub now)."""
        release = update.whats_new(WHATS_NEW_FILE)
        if release:
            dialog = WhatsNewDialog(self, release)
            dialog.exec()
            dialog.deleteLater()

    def report_bug(self):
        dialog = BugReportDialog(self, getattr(self, "last_diagnosis", ""))
        dialog.exec()
        dialog.deleteLater()

    def remove_ai_helper(self):
        if not ocsetup.own_binary():
            self.set_status(tr("This launcher has not installed an Ask AI helper")
                            + (tr(" (an opencode you installed yourself is used).") if ocsetup.find() else "."), "info")
            return
        if ask(self, tr("Remove Ask AI helper"), tr("Remove the opencode copy downloaded by this launcher?\n"
                  "You can set it up again from Diagnose → Ask AI."), tr("Remove"), tr("Keep it"), danger=True):
            ocsetup.uninstall()
            self.set_status(tr("Ask AI helper removed"), "ok")

    def remove_gemma(self):
        if not gemma.left_over():
            self.set_status(tr("{name} is not downloaded").format(name=gemma.NAME), "info")
            return
        if not ask(self, tr("Delete {name}").format(name=gemma.NAME),
                   tr("Delete the download of {name}? You can get it again from Diagnose → Ask AI."
                      ).format(name=gemma.NAME), tr("Delete"), tr("Keep it"), danger=True):
            return
        if not localai.GEMMA_BUSY.acquire(blocking=False):
            self.set_status(tr("{name} is still working: try again in a moment").format(name=gemma.NAME), "warn")
            return
        try:
            gemma.remove()
        except (OSError, RuntimeError) as error:
            self.set_status(tr("Could not delete:") + f" {error}", "bad")
            return
        finally:
            localai.GEMMA_BUSY.release()
        ui = self.profiles.setdefault("ui", {})
        if ui.get("ai_local_model") == gemma.MODEL:
            del ui["ai_local_model"]
            ui["ai_use_local"] = False
            write_json(PROFILES_FILE, self.profiles)
        self.set_status(tr("{name} deleted").format(name=gemma.NAME), "ok")

    def set_status(self, text, kind="info"):
        """Status line; kind = info | ok | warn | bad sets its colour. Green (ok) fades back to the muted
        colour after 4 s, so green stays the Launch button's colour."""
        set_role(self.status, "status", kind=kind)
        self.status.setText(text)
        if kind == "ok":
            QTimer.singleShot(4000, lambda: self.status.text() == text
                              and self.status.property("kind") == "ok"
                              and set_role(self.status, "status", kind="info"))

    def refresh_protons(self):
        """Look for Proton builds again (after a download) and keep the chosen runtime selected."""
        keep = self.runtime_combo.currentData()
        self.protons = find_protons()
        self.runtime_combo.blockSignals(True)
        self.runtime_combo.clear()
        self.runtime_combo.blockSignals(False)
        self.fill_runtime_combo()
        index = self.runtime_combo.findData(keep)
        if index >= 0:
            self.runtime_combo.blockSignals(True)
            self.runtime_combo.setCurrentIndex(index)
            self.runtime_combo.blockSignals(False)
        self.set_status(tr("{count} Proton versions found").format(count=len(self.protons)), "ok")

    def download_proton(self):
        dialog = ProtonSetupDialog(self)
        done = dialog.exec() == QDialog.Accepted
        name = dialog.installed
        dialog.deleteLater()
        if done and name:
            self.refresh_protons()
            self.set_status(tr("{name} is ready: pick it on the Game tab").format(name=name), "ok")

    def manage_protons(self):
        running = set()
        for exe in self.play_now:
            s = self.profiles["games"].get(exe)
            running.add(s.get("runtime") if isinstance(s, dict) else None)
            running.add((self.profiles.get("defaults") or {}).get("runtime"))   # a game without its own
        dialog = ProtonVersionsDialog(self, self.profiles, running - {None})
        dialog.exec()
        if dialog.changed:
            self.refresh_protons()
        dialog.deleteLater()

    def fill_runtime_combo(self):
        self.runtime_combo.blockSignals(True)
        if WINDOWS:
            self.runtime_combo.addItem("Windows", "windows")
            self.runtime_combo.blockSignals(False)
            return
        for name in self.protons:
            self.runtime_combo.addItem(name, name)
        if self.protons:
            self.runtime_combo.insertSeparator(self.runtime_combo.count())
        self.runtime_combo.addItem("System Wine", "wine")
        self.runtime_combo.blockSignals(False)

    def fill_prefix_combo(self):
        c = self.prefix_combo
        c.blockSignals(True)
        c.addItem(shared_label(), "shared")
        c.addItem(tr("Per-game (created automatically)"), "auto")
        named = []
        # Per-game prefixes of library games stay hidden; anything else (also an orphaned per-game prefix
        # of a moved game) is listed so it can be picked again.
        auto_names = {safe_id(p) for p in self.library.games}
        auto_names |= {Path(pr["auto_prefix"]).name for pr in self.profiles["games"].values()
                       if isinstance(pr, dict) and pr.get("auto_prefix")}
        try:
            named = sorted(d for d in P.prefix_dir.iterdir()
                           if d.is_dir() and not is_auto_prefix(d.name, auto_names))
        except OSError:
            pass
        if named:
            c.insertSeparator(c.count())
            for d in named:
                c.addItem(f"game-prefixes/{d.name}", str(d))
        c.insertSeparator(c.count())
        c.addItem(tr("Other folder…"), "__browse__")
        c.blockSignals(False)

    def game_order(self):
        """Library games whose exe exists, most recently played first, then newest folders."""
        games = [e for e in self.library.games.values() if os.path.isfile(e["path"])]
        return sorted(games, key=lambda e: (-(e.get("last_played") or 0),
                                            -(e.get("folder_date") or e.get("added") or 0)))

    def fill_game_combo(self):
        """The dropdown shows names only (the path is on the line below); keeps the current game."""
        keep = str(self.game) if getattr(self, "game", None) else None
        games = self.game_order()
        names = {}
        for e in games:
            names[e["name"]] = names.get(e["name"], 0) + 1
        c = self.game_combo
        c.blockSignals(True)
        c.clear()
        for e in games:
            text = e["name"] + (f"   ·   {e.get('group', '')}" if names[e["name"]] > 1 else "")
            c.addItem(text, e["path"])
            c.setItemData(c.count() - 1, e["path"], Qt.ToolTipRole)
        if not games:
            c.addItem(tr("No game yet — Browse…, Library, or drop an .exe here"), None)
        lost = keep is None and bool(games)      # no game yet: follow the first one the dropdown shows
        if keep:
            i = c.findData(keep)
            if i >= 0:
                c.setCurrentIndex(i)
            else:
                lost = True              # removed or its exe is gone: follow what the dropdown shows
        c.blockSignals(False)
        if lost and getattr(self, "loading_done", False):
            self.on_game_changed()

    # ------------------------------------------------------
    # Profiles
    # ------------------------------------------------------

    def current_settings(self):
        runtime = self.runtime_combo.currentData()
        missing = self.runtime_missing
        if missing and missing[0] == self.game and runtime == missing[2]:
            runtime = missing[1]         # not installed: keep the saved choice until the user picks one
        return {
            "runtime": runtime,
            "prefix": self.prefix_combo.currentData(),
            "launch_options": self.options_edit.text(),
            "gamescope": self.gamescope_cb.isChecked(),
            "nvapi_off": self.nvapi_cb.isChecked(),
            "jp_locale": self.jp_cb.isChecked(),
            "proton_log": self.protonlog_cb.isChecked(),
            "vr_mode": self.vr_combo.currentData(),
            "vr_wow64": self.wow64_cb.isChecked(),
        }

    def apply_settings(self, s):
        s = {**DEFAULTS, **s}
        if WINDOWS or s["runtime"] == GE_LATEST:
            s["runtime"] = default_runtime(self.protons)
        self.loading = True

        self.runtime_missing = None
        i = self.runtime_combo.findData(s["runtime"])
        if i < 0:
            fallback = default_runtime(self.protons)
            i = self.runtime_combo.findData(fallback)
            i = max(i, 0)
            self.runtime_missing = (self.game, s["runtime"], self.runtime_combo.itemData(i))
        self.runtime_combo.setCurrentIndex(max(i, 0))

        self.select_prefix(s["prefix"])
        self.options_edit.setText(s["launch_options"])
        self.gamescope_cb.setChecked(bool(s["gamescope"]))
        self.nvapi_cb.setChecked(bool(s["nvapi_off"]))
        self.jp_cb.setChecked(bool(s["jp_locale"]))
        self.protonlog_cb.setChecked(bool(s["proton_log"]))
        i = self.vr_combo.findData(s["vr_mode"])
        self.vr_combo.setCurrentIndex(max(i, 0))
        self.wow64_cb.setChecked(bool(s["vr_wow64"]))

        self.loading = False
        self.refresh_indicators()

    def select_prefix(self, value):
        c = self.prefix_combo
        i = c.findData(value)
        if i < 0 and value not in (None, "__browse__"):
            i = c.count() - 1          # before "Other folder…"
            c.blockSignals(True)
            c.insertItem(i, short_path(value), value)
            c.blockSignals(False)
        c.blockSignals(True)
        c.setCurrentIndex(max(i, 0))
        c.blockSignals(False)
        self.prefix_prev_index = c.currentIndex()

    def save_profile(self):
        settings = self.current_settings()
        if self.game:
            old = self.profiles["games"].get(str(self.game))
            # keep fields that have no widget (auto_prefix: the game's own prefix, fixed once created)
            self.profiles["games"][str(self.game)] = {**(old if isinstance(old, dict) else {}), **settings}
        write_json(PROFILES_FILE, self.profiles)

    def run_setup(self):
        """First-run wizard (also Settings → Run setup again)."""
        ui = self.profiles.setdefault("ui", {})
        resuming = "setup_resume" in ui
        dialog = SetupWizard(self, self.protons)
        if resuming:                               # the wizard took the flag: once is enough
            write_json(PROFILES_FILE, self.profiles)
        dialog.nsfw.setChecked(bool(ui.get("nsfw_sources", False)))
        dialog.private.setChecked(bool(ui.get("private_browser", True)))
        current = self.profiles.get("defaults", {}).get("prefix")
        dialog.auto_mode.setChecked(current == "auto")
        accepted = dialog.exec() == QDialog.Accepted
        v = dialog.values()
        restart_for = dialog.restart_for
        dialog.deleteLater()
        if restart_for:                            # setup goes on after the restart, in that language
            self.apply_theme(self.theme_cfg)
            if self.play_now:                      # no restart now, so nothing is saved for one
                self.restart_app()                 # says why
                return
            ui["language"], ui["setup_resume"] = restart_for, True
            write_json(PROFILES_FILE, self.profiles)
            self.restart_app()
            return
        if not accepted:
            self.apply_theme(self.theme_cfg)       # the wizard previewed a look; back to the saved one
            if "nsfw_sources" not in ui:
                ui["nsfw_sources"] = False
                write_json(PROFILES_FILE, self.profiles)
            return
        if (ui.get("language") or i18n.system_language()) != i18n.shown:
            ui["language"] = i18n.shown            # step 1 was answered with the running language
            write_json(PROFILES_FILE, self.profiles)
        P.set(games_dirs=v["games_dirs"], prefix_dir=v["prefix_dir"], setup_done=True)
        # the shared prefix follows the prefixes folder only while it is still the untouched default
        if P.data["shared_prefix"] == DEFAULTS_SETTINGS["shared_prefix"] and not P.shared_prefix.exists():
            P.set(shared_prefix=v["shared_prefix"])
        if not P.save():
            self.storage_warning()
        # a folder of the user's own shows as "shared": kept unless the other choice was picked
        if current is None or v["new_game_prefix"] != ("auto" if current == "auto" else "shared"):
            self.profiles.setdefault("defaults", {})["prefix"] = v["new_game_prefix"]
        self.nsfw_cb.setChecked(v["nsfw"])            # set_nsfw saves and refreshes
        ui["nsfw_sources"] = v["nsfw"]
        self.private_cb.setChecked(v["private"])
        download = v["local_model"] == gemma.MODEL and not gemma.installed()
        if download:
            pass                                   # it becomes the choice once it is there, below
        elif v["local_model"]:                     # where the Ask AI window keeps its choice
            ui["ai_local_model"], ui["ai_use_local"] = v["local_model"], True
        elif ui.get("ai_use_local"):
            ui["ai_use_local"] = False
        if v["look"]:
            self.apply_theme({**self.theme_cfg, **theme.preset_theme(v["look"])})
            ui["theme"] = self.theme_cfg
        write_json(PROFILES_FILE, self.profiles)
        self.settings_changed()
        if v["ai"]:     # before the scan: its results window would open on top of this one
            self.setup_ai()
        if download:
            dialog = GemmaDialog(self, start=True)
            if dialog.run():
                ui["ai_local_model"], ui["ai_use_local"] = gemma.MODEL, True
                write_json(PROFILES_FILE, self.profiles)
            dialog.deleteLater()
        dirs = [Path(d) for d in v["games_dirs"] if Path(d).is_dir()]
        if v["scan"] and dirs:
            self.scan_and_add(dirs)

    def setup_ai(self):
        """The wizard's "Set up Ask AI": shows what it is and waits for the "Set it up for me" button."""
        dialog = AISetupDialog(self, ready_text=tr("Ready! Ask AI is on the Diagnose window."))
        path = dialog.run()
        dialog.deleteLater()
        return path

    def edit_folders(self):
        dialog = FoldersDialog(self)
        if dialog.exec() == QDialog.Accepted:
            P.set(**dialog.values())
            saved = P.save()
            self.settings_changed()
            if saved:
                self.set_status(tr("Folders & tools saved"), "ok")
            else:
                self.storage_warning()
        dialog.deleteLater()

    def settings_changed(self):
        """Folders or optional tools changed: refresh what shows them."""
        current_vr = self.vr_combo.currentData()
        self.vr_combo.blockSignals(True)
        self.vr_combo.clear()
        for key, label in vr_modes():
            self.vr_combo.addItem(label, key)
        self.vr_combo.setCurrentIndex(max(self.vr_combo.findData(current_vr), 0))
        self.vr_combo.blockSignals(False)
        self.prefix_combo.blockSignals(True)
        self.prefix_combo.clear()
        self.prefix_combo.blockSignals(False)
        self.fill_prefix_combo()
        if self.game:
            self.on_game_changed()
        lib.group_sort_key.cache_clear()
        self.refresh_library()

    def load_sites_off(self):
        off = self.profiles.get("ui", {}).get("sites_off", {})
        covers.OFF.clear()
        covers.OFF.update(off.get("covers", []))
        saves.OFF.clear()
        saves.OFF.update(off.get("saves", []))

    def edit_sites(self):
        off = self.profiles.get("ui", {}).get("sites_off", {})
        dialog = SitesDialog(self, set(off.get("covers", [])), set(off.get("saves", [])))
        if dialog.exec() != QDialog.Accepted:
            return
        result = dialog.sites_off()
        if result == {"covers": sorted(off.get("covers", [])), "saves": sorted(off.get("saves", []))}:
            return
        if self.cover_job:
            self.stop_covers()          # the workers read covers.OFF: don't mix results of both settings
        self.profiles.setdefault("ui", {})["sites_off"] = result
        write_json(PROFILES_FILE, self.profiles)
        self.load_sites_off()
        n = len(result["covers"]) + len(result["saves"])
        self.set_status(tr("Sites searched saved · {n} switched off").format(n=n) if n else tr("Sites searched saved · all on"), "ok")

    def set_private_browser(self, on):
        PRIVATE_BROWSER[0] = bool(on)
        self.profiles.setdefault("ui", {})["private_browser"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)

    def set_ask_save(self, on):
        self.profiles.setdefault("ui", {})["save_install_ask"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)

    def set_about_from_cover(self, on):
        self.profiles.setdefault("ui", {})["about_from_cover"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)

    def set_ai_words(self, on):
        self.profiles.setdefault("ui", {})["ai_words"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)
        if on and not ocsetup.find():
            self.set_status(tr("AI search words need the Ask AI helper: open Diagnose → Ask AI once to set it up"),
                            "warn")
        self.ai_words()

    def set_gamepad(self, on):
        self.profiles.setdefault("ui", {})["gamepad"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)
        nav = getattr(self, "nav", None)
        if nav is not None:
            nav.use_pads(bool(on))

    def pad_action(self, name, focus):
        """Controller buttons beyond moving and A/B (chira_nav.Navigator.pad), in the main window."""
        tabs = self.tabs
        if name in ("lb", "rb"):
            tabs.setCurrentIndex((tabs.currentIndex() + (1 if name == "rb" else -1)) % tabs.count())
            tabs.tabBar().setFocus(Qt.TabFocusReason)
        elif name == "select":
            if tabs.currentWidget() is self.game_page:
                self.back_to_library()
            elif self.game:
                self.open_game_page(str(self.game))
        elif name == "start":
            if self.game and self.launch_button.isEnabled() and tabs.currentWidget() in (self.game_page,
                                                                                       self.library_page):
                self.launch_button.click()
        elif name == "y":
            if tabs.currentWidget() is self.game_page:
                self.page_more.showMenu()
            elif tabs.currentWidget() is self.library_page:
                self.focus_search()
        elif name == "x":
            view = self.library_list
            if focus is view and view.currentIndex().isValid():
                self.library_menu(view.visualRect(view.currentIndex()).center())
            elif focus is not None:
                from PySide6.QtTest import QTest
                QTest.keyClick(focus, Qt.Key_Menu)

    def set_language(self, *_):
        self.profiles.setdefault("ui", {})["language"] = self.language_combo.currentData()
        write_json(PROFILES_FILE, self.profiles)
        wanted = self.language_combo.currentData() or i18n.system_language()
        if wanted not in i18n.available():
            wanted = "en"
        self.restart_row.setVisible(wanted != i18n.shown)
        if wanted != i18n.shown:
            self.set_status(tr("The new language shows the next time Chira starts"), "info")

    def restart_app(self):
        if self.play_now:
            self.set_status(tr("A game is running: close it first, or its play time would be miscounted"), "warn")
            return
        app = running_appimage()
        if app:
            self.restart_into = [str(app)]
        elif getattr(sys, "frozen", False):
            self.restart_into = [sys.executable]
        else:
            self.restart_into = [sys.executable, str(Path(__file__).resolve())]
        self.close()

    def set_translate_to(self, *_):
        ui = self.profiles.setdefault("ui", {})
        ui["translate_to"] = self.translate_combo.currentData()
        if self.cover_job and not self.cover_cancel.is_set():
            self.stop_covers()          # workers read covers.LANGUAGE: don't mix two languages in one fetch
            self.cover_restart = True   # cover_all_done starts it again, in the new language
        covers.LANGUAGE = i18n.content_language(ui)
        write_json(PROFILES_FILE, self.profiles)
        self.show_about(self.review_entry())

    def set_search_engine(self, name):
        self.profiles.setdefault("ui", {})["search_engine"] = name
        write_json(PROFILES_FILE, self.profiles)

    def save_gamescope_args(self):
        self.profiles.setdefault("ui", {})["gamescope_args"] = self.gs_args.text().strip()
        write_json(PROFILES_FILE, self.profiles)

    def on_setting_changed(self, *_):
        if self.loading:
            return
        if self.sender() is self.runtime_combo:
            self.runtime_missing = None  # the user picked a runtime
        self.save_profile()
        self.refresh_indicators()

    def refresh_indicators(self):
        """Labels that summarise hidden tabs and the effective prefix."""
        vr_on = self.vr_combo.currentData() not in ("off", "session")
        self.wow64_cb.setEnabled(vr_on)
        if hasattr(self, "page_tabs"):      # VR on: the Launch settings tab says so (it's set there)
            self.page_tabs.setTabText(1, tr("Launch settings · VR") if vr_on else tr("Launch settings"))
            self.page_tabs.tabBar().setTabTextColor(1, QColor(theme.color("warning_text")) if vr_on
                                                    else QApplication.palette().windowText().color())
        self.update_vr_note()
        prefix_now = self.effective_prefix(self.game)[0] if self.game else None
        entry = self.library.get(self.game) if self.game else None
        has_sim = bool(entry) and engines.VR_SIMULATOR in (entry.get("engine") or "").split(" · ")
        if has_sim and self.vr_combo.currentData() == "off":
            self.vr_hint.setText(tr("This game ships Unity's built-in VR simulator: with VR Off it can start "
                                    "it and play on the desktop, no headset (W A S D to move, hold right-click "
                                    "to look, click to select). A game can ship it without using it; launch it "
                                    "to see."))
            set_role(self.vr_hint, "hint")
        elif has_sim and self.vr_combo.currentData() == "session":
            self.vr_hint.setText(tr("No headset? This game ships Unity's built-in VR simulator: pick Off (VR "
                                    "hidden from the game) and it can start on the desktop with W A S D and "
                                    "the mouse."))
            set_role(self.vr_hint, "hint")
        elif vr_on and self.runtime_combo.currentData() == "wine":
            self.vr_hint.setText(tr("⚠ VR modes need Proton: System Wine has no VR bridge."))
            set_role(self.vr_hint, "status", kind="warn")
        elif vr_on and self.wow64_cb.isChecked() and prefix_now is not None \
                and prefix_now != self.dedicated_prefix_of(self.game):
            self.vr_hint.setText(tr("⚠ WoW64 in a shared or named prefix: a prefix keeps the mode it was "
                                    "created with, and other games in it don't use WoW64. "
                                    "Use a per-game prefix (Prefix above)."))
            set_role(self.vr_hint, "status", kind="warn")
        else:
            self.vr_hint.setText("")          # nothing to say: no line under the VR row
        self.vr_hint.setVisible(bool(self.vr_hint.text()))

        if self.game:
            self.game_path_label.setText(short_path(self.game))
            self.game_path_label.setToolTip(str(self.game))
        else:
            self.game_path_label.setText("")

        if WINDOWS:
            self.check_running()
            return
        prefix, overridden = self.effective_prefix(self.game)
        if prefix is None:
            text = tr("Select a game to see its prefix")
        else:
            text = short_path(prefix)
            if overridden:
                text = tr("⚠ overridden by launch options → {text}").format(text=text)
            elif not prefix.exists():
                text += tr("   (new, created on first launch)")
            elif prefix == P.shared_prefix:
                text += tr("   (shared with other games)")
        warn = prefix is not None and overridden
        if prefix is not None:
            ver = core.prefix_version(prefix)
            backend = self.runtime_combo.currentData()
            if ver:
                text += tr("\nLast run with {ver}").format(ver=ver)
                runtime_ver = core.runtime_version(self.protons[backend]) if backend in self.protons else None
                if backend == "wine":
                    text += tr("  ⚠ System Wine on a Proton prefix")
                    warn = True
                elif core.is_older(runtime_ver, ver):
                    text += tr("  ⚠ {runtime_ver} is older").format(runtime_ver=runtime_ver)
                    warn = True
        missing = self.runtime_missing
        if missing and missing[0] == self.game:
            text += tr("\n⚠ Saved runtime {value} is not installed; {value2} will be used"
                    ).format(value=missing[1], value2=missing[2])
            warn = True
        self.prefix_label.setText(text)
        set_role(self.prefix_label, "status", kind="warn" if warn else "info")
        self.prefix_label.setToolTip(str(prefix) if prefix else "")
        self.check_running()

    # ------------------------------------------------------
    # Game selection
    # ------------------------------------------------------

    def on_game_combo_changed(self, *_):
        """Picked in the dropdown (click or mouse wheel): the library list follows. Not done in on_game_changed,
        which also runs for clicks in the list itself and must not clear a multi-selection there."""
        self.on_game_changed()
        self.follow_game_in_library()

    def follow_game_in_library(self):
        view = getattr(self, "library_list", None)
        if view is None:
            return
        target = str(self.game) if self.game else None
        current = view.currentItem()
        if current is not None and current.data(Qt.UserRole) == target and current.isSelected():
            return
        view.clearSelection()
        for i in range(view.count()):
            item = view.item(i)
            if target and item.data(Qt.UserRole) == target:
                view.setCurrentItem(item)        # library_current_changed: list has no focus, does nothing
                view.scrollToItem(item)
                return
        view.setCurrentItem(None)               # filtered out of the list: nothing stays highlighted

    def on_game_changed(self, *_):
        data = self.game_combo.currentData()
        self.game = Path(data) if data else None
        if self.game:
            self.profiles.setdefault("ui", {})["last_game"] = str(self.game)
        profile = self.profiles["games"].get(str(self.game)) if self.game else None
        # A game without a profile starts from the new-game defaults (Tools → New-game defaults…).
        self.apply_settings(profile if profile is not None else self.new_game_settings(self.game))
        if self.runtime_missing:
            self.set_status(tr("{value} is not installed: {value2} is selected for now (saved only when you "
                               "launch or pick one)"
                            ).format(value=self.runtime_missing[1], value2=self.runtime_missing[2]), "warn")
        self.update_engine_label()
        self.update_game_cover()
        self.diag_follow_game()
        self.load_review()
        self.update_hero()

    def eventFilter(self, obj, event):
        if obj is getattr(self, "game_page_ref", None) and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.fit_hero)
        elif hasattr(self, "library_list") and obj is self.library_list.viewport() \
                and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.fit_card_headers)
            QTimer.singleShot(0, self.update_sticky_header)
            QTimer.singleShot(0, self.place_empty_box)
        elif obj is getattr(self, "search_edit", None):
            if event.type() == QEvent.Resize:
                QTimer.singleShot(0, self.place_search_count)
            elif event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress) and event.key() == Qt.Key_Escape:
                if event.type() == QEvent.KeyPress:          # Esc: clear the search, then go to the list
                    if obj.text():
                        obj.clear()
                    else:
                        self.library_list.setFocus()
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def new_game_settings(self, exe=None):
        old = exe is not None and str(exe) in self.profiles.get("ui", {}).get("vr_session_games", [])
        s = {**NEW_GAME_DEFAULTS, **self.profiles.get("defaults", {}), "vr_mode": "session" if old or WINDOWS else "off"}
        if WINDOWS or s["runtime"] == GE_LATEST:
            s["runtime"] = default_runtime(self.protons)
        return s

    def edit_defaults(self):
        current = self.current_settings() if self.game else None
        dialog = DefaultsDialog(self, list(self.protons), self.profiles.get("defaults", {}), current)
        if dialog.exec() == QDialog.Accepted:
            self.profiles["defaults"] = dialog.values()
            write_json(PROFILES_FILE, self.profiles)
            self.set_status(tr("New-game defaults saved"), "ok")

    def detect_engine(self, path):
        """Engine detection, cached by the exe's and its folder's modification time."""
        path = Path(path)
        try:
            key = (str(path), path.stat().st_mtime, path.parent.stat().st_mtime)
        except OSError:
            return engines.detect(path)
        info = self.engine_cache.get(key)
        if info is None:
            info = self.engine_cache[key] = engines.detect(path)
        return info

    def update_engine_label(self):
        if not self.game or not os.path.isfile(self.game):
            self.engine_label.setText("")
            return
        game = self.game
        self.engine_gen += 1
        gen = self.engine_gen
        entry = self.library.get(game)
        if entry and entry.get("engine"):
            self.engine_label.setText(entry["engine"])          # until the fresh result arrives

        def done(info):
            if gen != self.engine_gen or not alive(self) or isinstance(info, Exception):
                return
            text = engines.label(info)
            if info["engine"].startswith("Unity") and "XUnity" not in info["notes"]:
                text += tr("   (Unity Translator: game page → Translation)")
            if not info["known"]:
                text = "⚠ " + text
            self.engine_label.setText(text)
            set_role(self.engine_label, "status", kind="accent" if info["known"] else "warn")
            entry = self.library.get(game)
            if entry is not None and entry.get("engine") != engines.label(info):
                entry["engine"] = engines.label(info)
                self.library.save()

        def work():
            try:
                return self.detect_engine(game)     # reads up to 40 MB of an unknown exe: not on the GUI thread
            except Exception as error:
                return error

        bridge().run(work, done)

    def select_game(self, path):
        """Make path the current game (added to the library if it is new). The dropdown
        is ordered by when games were last played."""
        path = Path(path)
        if self.library.get(path) is None and path.is_file():
            self.add_to_library(path)
        i = self.game_combo.findData(str(path))
        if i < 0:
            self.game = path
            self.fill_game_combo()
            i = self.game_combo.findData(str(path))
        self.game_combo.blockSignals(True)
        self.game_combo.setCurrentIndex(max(i, 0))
        self.game_combo.blockSignals(False)
        self.on_game_changed()

    def add_to_library(self, path):
        self.library.removed.discard(str(path))      # added by hand: no longer "removed"
        if self.library.get(path) is None:
            entry = self.library.add(path, engines.label(engines.detect(path)))
            self.refresh_library()
            self.auto_covers([entry], force=True)

    def browse_game(self):
        start = self.game.parent if self.game else P.games_root
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Select Windows game"), str(start),
            (tr("Windows executables") + " (*.exe);;" + tr("All files") + " (*)"))
        if path:
            self.add_to_library(path)
            self.select_game(path)

    def dragEnterEvent(self, event):
        if any(u.isLocalFile() and (u.toLocalFile().lower().endswith(".exe")
                                    or Path(u.toLocalFile()).is_dir())
               for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.suffix.lower() == ".exe":
                self.add_to_library(path)
                self.select_game(path)
                event.acceptProposedAction()
                return
            if path.is_dir():
                event.acceptProposedAction()
                self.scan_and_add(path)
                return

    def fill_game_combo_keep(self):
        self.fill_game_combo()          # keeps the current game itself

    # ------------------------------------------------------
    # Prefix
    # ------------------------------------------------------

    def on_prefix_changed(self, index):
        if self.prefix_combo.itemData(index) == "__browse__":
            path = QFileDialog.getExistingDirectory(
                self, tr("Select prefix folder (the one containing pfx/)"), str(P.prefix_dir))
            problem = core.check_prefix_folder(path) if path else None
            if problem:
                message, suggestion = problem
                if suggestion and ask(self, tr("Prefix folder"), tr("{message}\n\nUse {suggestion} instead?"
                                                             ).format(message=message, suggestion=suggestion),
                                      tr("Use that folder")):
                    path = str(suggestion)
                else:
                    if not suggestion:
                        QMessageBox.warning(self, tr("Prefix folder"), message)
                    path = ""
            if path:
                self.select_prefix(path)
            else:
                self.prefix_combo.blockSignals(True)
                self.prefix_combo.setCurrentIndex(self.prefix_prev_index)
                self.prefix_combo.blockSignals(False)
        self.prefix_prev_index = self.prefix_combo.currentIndex()
        self.on_setting_changed()

    def current_prefix(self):
        """The selected game's effective prefix (shared prefix when no game is selected)."""
        return self.effective_prefix(self.game)[0] if self.game else P.shared_prefix

    def auto_prefix_of(self, exe):
        """The game's own prefix: stored in its profile once created, so moving the game keeps it."""
        prof = self.profiles["games"].get(str(exe)) if exe else None
        return prof.get("auto_prefix") if isinstance(prof, dict) else None

    def dedicated_prefix_of(self, exe):
        if not exe:
            return None
        stored = self.auto_prefix_of(exe)
        return Path(stored) if stored else dedicated_prefix(exe)

    def effective_prefix(self, exe):
        """(prefix, overridden_by_launch_options)"""
        return core.effective_prefix(self.prefix_combo.currentData(), exe, self.options_edit.text(),
                                     self.runtime_combo.currentData(), shared=P.shared_prefix,
                                     dedicated=dedicated_prefix, auto_prefix=self.auto_prefix_of(exe))


CRASH_LOG = CACHE_DIR / "crash.log"


def enable_crash_log():
    """Python tracebacks for hard crashes (segfaults) and uncaught errors go to CRASH_LOG."""
    import faulthandler
    import traceback
    CRASH_LOG.parent.mkdir(parents=True, exist_ok=True)
    try:
        if CRASH_LOG.stat().st_size > 2 * 1024 * 1024:       # keep one old copy, start a new one
            CRASH_LOG.replace(CRASH_LOG.with_suffix(".old.log"))
    except OSError:
        pass
    log = open(CRASH_LOG, "a", encoding="utf-8", buffering=1)
    log.write("\n=== start {now:%Y-%m-%d %H:%M:%S} pid {getpid}\n".format(now=datetime.now(), getpid=os.getpid()))
    faulthandler.enable(file=log, all_threads=True)

    def hook(kind, value, tb):
        log.write(f"--- uncaught {datetime.now():%H:%M:%S}\n")
        traceback.print_exception(kind, value, tb, file=log)
        sys.__excepthook__(kind, value, tb)

    sys.excepthook = hook
    threading.excepthook = lambda args: hook(args.exc_type, args.exc_value, args.exc_traceback)
    return log


def running_appimage():
    from chira_update import running_appimage as find
    return find()


def main():
    # KDE Wayland does not let apps place their own window, so the saved position/monitor would be
    # ignored. Through XWayland it is restored exactly (sharp at 100 % scale; fractional scaling may blur).
    # Set QT_QPA_PLATFORM=wayland to opt out.
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    win.release_dll_folder()
    if WINDOWS:                      # its own taskbar button and icon, not Python's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("malnon-labs.chira")
        ctypes.windll.kernel32.CreateMutexW(None, False, r"Global\ChiraLauncherRunning")  # chira.iss waits for it
    crash_log = enable_crash_log()   # noqa: F841  (kept open for faulthandler)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName(APP_ID)        # Wayland/taskbar match the window to <APP_ID>.desktop and its icon
    if logo_file():                                  # the title-bar icon when started without the .desktop file
        app.setWindowIcon(QIcon(str(logo_file())))
    theme.install(app)
    i18n.install(app)
    set_bridge(Bridge())
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(CONFIG_DIR / "launcher.lock"))     # two windows would overwrite each other's saves
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        QMessageBox.information(None, APP_NAME, tr("{app_name} is already running.").format(app_name=APP_NAME))
        sys.exit(0)
    window = Launcher()
    import chira_nav
    window.nav = chira_nav.Navigator(app, window)      # arrow keys everywhere; the controller
    window.nav.use_pads(window.profiles.get("ui", {}).get("gamepad", True))
    lib.ON_SAVE_ERROR = lambda path, error: window.set_status(
        tr("⚠ Could not save {name}: {error}").format(name=Path(path).name, error=error), "bad")
    window.show()
    QTimer.singleShot(300, window.storage_warning)
    code = app.exec()
    if window.restart_into:                 # an update was installed, or Restart now was pressed
        lock.unlock()                       # or the new one would say "already running"
        subprocess.Popen(window.restart_into, env=child_env({"PYINSTALLER_RESET_ENVIRONMENT": "1"}), start_new_session=True)
    sys.exit(code)


if __name__ == "__main__":
    main()

