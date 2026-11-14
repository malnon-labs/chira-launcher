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
from chira_common import *  # noqa: E402,F401,F403
from chira_dialogs import *  # noqa: E402,F401,F403
from chira_ui_theme import THEME_DEFAULTS, ThemeMixin  # noqa: E402
from chira_ui_library import LibraryMixin  # noqa: E402
from chira_launch import LaunchMixin  # noqa: E402



THIRD_PARTY_HTML = """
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
</ul>
<p><b>Programs it uses if you have them</b> (not included): Proton / GE-Proton, Wine, winetricks, Gamescope,
Steam. Each has its own licence.</p>
<p><b>Bundled in the AppImage:</b> Python (PSF licence) and Qt 6 through PySide6 (LGPL-3.0), plus the
PyInstaller bootloader (GPL-2.0 with an exception for the programs it packs). Their licence texts are
available from their projects.</p>
<p>Chira itself is distributed under the GNU General Public License v3.0 or later, without any warranty.</p>
"""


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


class Launcher(LibraryMixin, ThemeMixin, LaunchMixin, QWidget):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)

        self.protons = find_protons()
        self.profiles = load_profiles()
        self.library = lib.Library()
        self.icons = {}
        self.game = None
        self.loading = False
        self.prefix_prev_index = 0
        self.loading_view = False
        self.running = {}
        self.play_now = {}           # exe path -> last time it was seen running
        self.play_saved = 0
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
        PRIVATE_BROWSER[0] = bool(self.profiles.get("ui", {}).get("private_browser", True))
        lib.NAME_RULES[:] = self.profiles.get("ui", {}).get("name_rules", [])
        self.show_hidden = False                 # Filter → Show hidden games (not remembered)
        if core.migrate_tools(self.profiles.setdefault("ui", {})):     # the old single Translator button
            write_json(PROFILES_FILE, self.profiles)
        self.migrate_library()
        self.theme_cfg = {**THEME_DEFAULTS, **self.profiles.get("ui", {}).get("theme", {})}
        self.system_font = QFont(QApplication.font())
        self.bg_source = QPixmap()
        self.bg_cache = None
        self.bg_key = None
        self.bg_shift = (0.0, 0.0)
        self.parallax_timer = QTimer(self)
        self.parallax_timer.setInterval(33)
        self.parallax_timer.timeout.connect(self.parallax_tick)

        self.build_ui()
        self.apply_theme(self.theme_cfg)
        self.fill_runtime_combo()
        self.fill_prefix_combo()
        last = self.profiles.get("ui", {}).get("last_game")
        self.game = Path(last) if last and Path(last).is_file() else None
        self.fill_game_combo()
        self.on_game_changed()
        self.loading_done = True
        self.refresh_library()
        self.set_status(f"Ready · {len(self.protons)} Proton versions found", "ok")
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
        if not P.data["setup_done"]:
            self.run_setup()
        elif "nsfw_sources" not in ui:
            ui["nsfw_sources"] = False
            write_json(PROFILES_FILE, self.profiles)
        self.auto_covers()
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
            self.set_status("Adult sites on: looking up covers, names and tags again…", "info")
            if self.cover_job:
                self.cover_restart = True      # cover_all_done starts it once the old fetch has stopped
            else:
                self.auto_covers(force=True)
        else:
            self.set_status("Adult sites off: only Steam, GOG, Epic, itch.io, Lutris and VNDB are used", "info")

    def storage_warning(self):
        bad, fixed = sorted(lib.UNREADABLE), sorted(lib.RECOVERED)
        if fixed:
            self.set_status(f"Recovered {', '.join(Path(p).name for p in fixed)} from its backup (.bak)", "warn")
        if bad:
            QMessageBox.warning(self, "Settings file damaged",
                                "These files exist but could not be read:\n\n" + "\n".join(bad) +
                                "\n\nThey are NOT overwritten while the launcher runs, so nothing is lost. "
                                "Changes you make now to that data will not be saved. Fix or restore the "
                                "file (a .bak copy may be next to it), then restart the launcher.")

    def closeEvent(self, event):
        """Remember window size and position for the next start."""
        ui = self.profiles.setdefault("ui", {})
        ui["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        self.save_notes()                 # notes typed in the last 0.7 s
        self.library.save()               # play time since the last minute save
        write_json(PROFILES_FILE, self.profiles)
        if getattr(self, "cover_cancel", None):
            self.cover_cancel.set()
        super().closeEvent(event)

    def migrate_library(self):
        """Put games known from recent/profiles into the library once."""
        changed = False
        ui = self.profiles.setdefault("ui", {})
        for path in load_recent() + [Path(p) for p in self.profiles["games"]]:
            if str(path) in self.library.removed:
                continue                  # removed by the user: stays removed
            if path.is_file() and self.library.get(path) is None:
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
        # Names the user never set follow the current name-cleaning rules.
        changed = self.rederive_names() or changed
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
        link = theme.color("accent")
        self.about_title.setText(
            f"<h2>{APP_NAME}</h2>Version {APP_VERSION} · free software, GPL-3.0-or-later<br>"
            f"<a style='color:{link}' href='https://github.com/malnon-labs/chira-launcher'>"
            "github.com/malnon-labs/chira-launcher</a>")
        self.about_text.document().setDefaultStyleSheet(f"a {{ color: {link}; }}")
        self.about_text.setHtml(THIRD_PARTY_HTML)
    def build_ui(self):
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        root.addWidget(self.tabs)

        # --- Game tab ---
        page = QWidget()
        grid = QGridLayout(page)
        grid.setColumnStretch(1, 1)

        self.game_combo = QComboBox()
        self.game_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.game_combo.setMinimumContentsLength(16)
        self.game_combo.setToolTip("Your library, most recently played first. Drop an .exe anywhere on the "
                                   "window to add a game.")
        self.game_combo.setMaxVisibleItems(20)
        self.game_combo.currentIndexChanged.connect(self.on_game_combo_changed)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse_game)

        self.game_path_label = WrapLabel(grey=True)
        self.engine_label = WrapLabel()

        self.runtime_combo = QComboBox()
        self.runtime_combo.currentIndexChanged.connect(self.on_setting_changed)

        self.prefix_combo = QComboBox()
        self.prefix_combo.currentIndexChanged.connect(self.on_prefix_changed)
        open_prefix = QToolButton()
        open_prefix.setText("📂")
        open_prefix.setToolTip("Open this prefix's AppData folder (saves, configs)")
        open_prefix.clicked.connect(self.open_prefix_appdata)

        self.prefix_label = WrapLabel(grey=True)

        def form_label(text):
            label = QLabel(text)
            label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            return label

        grid.addWidget(form_label("Game"), 0, 0)
        grid.addWidget(self.game_combo, 0, 1)
        grid.addWidget(browse, 0, 2, 1, 2)
        grid.addWidget(self.game_path_label, 1, 1, 1, 3)
        grid.addWidget(form_label("Engine"), 2, 0)
        grid.addWidget(self.engine_label, 2, 1, 1, 3)
        grid.addWidget(form_label("Runtime"), 3, 0)
        grid.addWidget(self.runtime_combo, 3, 1, 1, 3)
        grid.addWidget(form_label("Prefix"), 4, 0)
        grid.addWidget(self.prefix_combo, 4, 1, 1, 2)
        grid.addWidget(open_prefix, 4, 3)
        self.options_edit = QLineEdit()
        self.options_edit.setPlaceholderText("PROTON_LOG=1 %command% -windowed")
        self.options_edit.setToolTip("Steam style: KEY=value sets environment variables · a wrapper before "
                                     "%command% · game arguments after it.\n/path/to/proton run overrides "
                                     "Runtime · STEAM_COMPAT_DATA_PATH (Proton) or WINEPREFIX (System Wine) "
                                     "overrides Prefix.\nKEY=value here wins over the checkboxes and the VR tab.")
        self.options_edit.textChanged.connect(self.on_setting_changed)
        options_hint = set_role(QLabel("KEY=value sets env vars · wrapper %command% args"), "hint")
        options_hint.setToolTip(self.options_edit.toolTip())
        self.jp_cb = QCheckBox("Japanese locale (ja_JP.UTF-8)")
        self.jp_cb.setToolTip("Fixes garbled text and start crashes in many Japanese games")
        self.protonlog_cb = QCheckBox("Proton log")
        self.protonlog_cb.setToolTip("PROTON_LOG=1, saved in the logs folder")
        self.gamescope_cb = QCheckBox("Gamescope (fullscreen)")
        self.gamescope_cb.setToolTip("gamescope -f at the size of the screen the launcher is on "
                                     "(Settings → Gamescope to change). Skipped when the launch options "
                                     "already start gamescope.")
        self.nvapi_cb = QCheckBox("Disable NVAPI")
        self.nvapi_cb.setToolTip("For diagnosing D3D12 / NVAPI crashes")
        # Options block: one widget, so the compact layout can move it into a drop-down panel.
        self.options_panel = QWidget()
        panel = QGridLayout(self.options_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.addWidget(self.options_edit, 0, 0, 1, 2)
        panel.addWidget(options_hint, 1, 0, 1, 2)
        for n, cb in enumerate((self.jp_cb, self.protonlog_cb, self.gamescope_cb, self.nvapi_cb)):
            cb.toggled.connect(self.on_setting_changed)
            panel.addWidget(cb, 2 + n // 2, n % 2)
        self.options_panel.setMinimumHeight(1)       # the window may shrink below it (compact layout)
        self.options_button = set_role(QPushButton(), "secondary")
        self.options_button.setToolTip("Options are folded because the window is short: click to edit")
        self.options_button.clicked.connect(self.show_options_popup)
        self.options_button.hide()
        self.options_popup = QFrame(self, Qt.Popup)
        self.options_popup.setFrameShape(QFrame.StyledPanel)
        QVBoxLayout(self.options_popup).setContentsMargins(10, 10, 10, 10)

        grid.addWidget(self.prefix_label, 5, 1, 1, 3)
        grid.setRowMinimumHeight(6, 8)
        self.options_label = form_label("Options")
        self.options_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.options_label.setContentsMargins(0, 5, 0, 0)
        grid.addWidget(self.options_label, 7, 0)
        grid.addWidget(self.options_panel, 7, 1, 1, 3)
        grid.addWidget(self.options_button, 7, 1, 1, 3)
        grid.setRowMinimumHeight(10, 8)
        self.stars = StarRating()
        self.stars.changed.connect(self.set_rating)
        self.play_info = set_role(QLabel(), "muted")
        self.play_info.setWordWrap(True)
        self.rating_row = QWidget()
        row = QHBoxLayout(self.rating_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.stars)
        row.addSpacing(10)
        row.addWidget(self.play_info, 1)
        self.rating_row.setMinimumHeight(1)
        self.rating_label = form_label("Rating")
        grid.addWidget(self.rating_label, 11, 0)
        grid.addWidget(self.rating_row, 11, 1, 1, 3)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Notes / review: what you thought, routes, fixes that worked… "
                                           "(saved automatically; Library ⋯ → Export reviews)")
        self.notes_edit.setTabChangesFocus(True)
        self.notes_edit.textChanged.connect(self.notes_changed)
        self.notes_timer = QTimer(self)
        self.notes_timer.setSingleShot(True)
        self.notes_timer.setInterval(700)
        self.notes_timer.timeout.connect(self.save_notes)
        self.notes_label = form_label("Notes")
        self.notes_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.notes_edit.setMinimumHeight(1)
        grid.addWidget(self.notes_label, 12, 0)
        grid.addWidget(self.notes_edit, 12, 1, 1, 3)
        grid.setRowStretch(12, 1)
        self.game_grid = grid
        self.game_page = page
        self.game_mode = "full"
        page.installEventFilter(self)
        self.game_page_ref = page
        self.tabs.addTab(page, "Game")

        # --- Library tab ---
        page = QWidget()
        box = QVBoxLayout(page)
        row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search library (name, folder, engine, tag)…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.refresh_library)
        add_folder = QPushButton("Add folder…")
        add_folder.setToolTip("Scan a folder (e.g. one of your dated folders) for games")
        add_folder.clicked.connect(self.add_folder)
        more = QToolButton()
        more.setText("⋯")
        more.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(more)
        menu.addAction("Fetch missing covers + site tags now",
                        lambda: self.auto_covers(force=True))
        menu.addAction("Stop cover / site-tag fetch", self.stop_covers)
        menu.addAction("English names with AI (romaji / machine-translated)", lambda: self.ai_names(manual=True))
        menu.addSeparator()
        self.undo_action = menu.addAction("Undo remove", self.undo_remove)
        self.undo_action.setEnabled(bool(self.library.undo))
        menu.addAction("Export reviews && ratings…", self.export_reviews_dialog)
        menu.addAction("Play report…", self.play_report)
        menu.addSeparator()
        menu.addAction("Re-detect engines", self.redetect_engines)
        menu.addAction("Remove games whose exe is gone", self.prune_library)
        more.setMenu(menu)
        row.addWidget(self.search_edit, 1)
        row.addWidget(add_folder)
        row.addWidget(more)
        box.addLayout(row)

        ui = self.profiles.setdefault("ui", {})
        row = QHBoxLayout()
        self.view_group = QButtonGroup(self)
        for key, text, tip in (("list", "☰", "List view"), ("cards", "▦", "Card view")):
            button = QToolButton()
            button.setText(text)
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
        self.size_slider.setToolTip("Cover / card size")
        self.size_slider.setMaximumWidth(140)
        self.size_slider.valueChanged.connect(self.on_view_changed)
        row.addWidget(QLabel("Size"))
        row.addWidget(self.size_slider)
        self.sort_combo = QComboBox()
        for key, text in (("folder", "By folder"), ("engine", "By engine"), ("tag", "By tag"),
                          ("played", "Last played"), ("time", "Most played"), ("name", "Name"),
                          ("added", "By date"), ("rating", "Rating")):
            self.sort_combo.addItem(text, key)
        self.sort_combo.setCurrentIndex(max(self.sort_combo.findData(ui.get("sort", "folder")), 0))
        self.sort_combo.setToolTip("Sort / group the library")
        self.sort_combo.currentIndexChanged.connect(self.on_view_changed)
        self.tag_combo = QComboBox()
        self.tag_combo.setToolTip("Show only games with this tag")
        self.tag_combo.currentIndexChanged.connect(self.on_view_changed)
        self.filter_button = QToolButton()
        self.filter_button.setText("Filter")
        self.filter_button.setPopupMode(QToolButton.InstantPopup)
        self.filter_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.filter_menu = QMenu(self.filter_button)
        self.filter_menu.aboutToShow.connect(self.build_filter_menu)
        self.filter_button.setMenu(self.filter_menu)
        self.filter_button.setToolTip("Show only some games: played / unplayed, engine, rated, notes, missing…")
        dice = QToolButton()
        dice.setText("🎲")
        dice.setToolTip("Pick a random game from the games shown")
        dice.clicked.connect(self.random_game)
        row.addWidget(self.sort_combo)
        row.addWidget(self.tag_combo, 1)
        row.addWidget(self.filter_button)
        row.addWidget(dice)
        box.addLayout(row)

        self.library_list = QListWidget()
        self.library_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.library_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.library_list.setTextElideMode(Qt.ElideRight)
        self.library_list.setUniformItemSizes(False)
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
        self.tabs.addTab(page, "Library")

        # --- Tools tab ---
        page, tool_section, tool, _ = self.button_page()
        tool_section("This game")
        tool("Unity Translator", self.install_unity_translator,
             "Install / update BepInEx + XUnity AutoTranslator (with backup)")
        tool("Undo Unity Translator…", self.restore_unity_translator,
             "Put back the game files from before an install (each install keeps a backup)")
        tool("Game folder", self.open_game_folder, "Open the selected game's folder")
        tool("Find save game…", lambda: self.find_saves(), "Full / 100 % saves from save-sharing sites, "
             "and this game's save folder")
        install = tool("Install into prefix ▾", lambda: None,
                       "Visual C++, Japanese fonts, RPG Maker RTP into this game's prefix")
        self.install_menu = QMenu(install)
        self.install_menu.aboutToShow.connect(self.build_install_menu)
        install.setMenu(self.install_menu)
        tool_section("Folders")
        tool("Shared prefix AppData", self.open_shared_appdata, "Saves and settings of games in the shared prefix")
        tool("Logs", lambda: (LOG_DIR.mkdir(parents=True, exist_ok=True), open_path(LOG_DIR)),
             "Launcher and Proton logs of every game")
        self.tabs.addTab(self.scrolled(page), "Tools")

        # --- VR tab ---
        page = QWidget()
        box = QVBoxLayout(page)
        self.vr_combo = QComboBox()
        for key, label in vr_modes():
            self.vr_combo.addItem(label, key)
        self.vr_combo.currentIndexChanged.connect(self.on_setting_changed)
        self.wow64_cb = QCheckBox("WoW64 mode (needed for 32-bit VR games)")
        self.wow64_cb.setToolTip("PROTON_USE_WOW64=1. Use a per-game prefix: "
                                 "a prefix keeps the mode it was created with.")
        self.wow64_cb.toggled.connect(self.on_setting_changed)
        row = QHBoxLayout()
        row.addWidget(QLabel("Mode"))
        row.addWidget(self.vr_combo, 1)
        box.addLayout(row)
        box.addWidget(self.wow64_cb)
        self.vr_hint = set_role(QLabel("Pick a VR mode first."), "hint")
        box.addWidget(self.vr_hint)
        box.addSpacing(8)
        hint = QLabel("Per-launch only, nothing global changes. Off hides your desktop VR setup "
                      "(WiVRn / OpenComposite) from the game; Session default passes it through. "
                      "Big VR titles: use the Universal VR Launcher.")
        set_role(hint, "muted")
        hint.setWordWrap(True)
        box.addWidget(hint)
        box.addStretch(1)
        self.vr_page = page
        self.tabs.addTab(page, "VR")

        # --- Settings tab ---
        page, section, tool, widget = self.button_page()
        section("Look")
        tool("Theme…", self.edit_theme, "Background image, blur, tint, parallax and colours")
        section("Proton")
        tool("Download Proton…", self.download_proton,
             "Get GE-Proton or UMU-Proton from GitHub (about 500 MB, no admin rights)")
        section("Folders")
        tool("Folders && tools…", self.edit_folders,
             "Games folders, prefixes, Unity packages, VR runtimes")
        tool("Run setup again…", self.run_setup, "The first-start questions")
        section("New games")
        tool("New-game defaults…", self.edit_defaults,
             "Runtime, prefix and options a game gets the first time you open it")
        section("Library")
        self.nsfw_cb = QCheckBox("Adult (18+) sites for covers, names, tags")
        self.nsfw_cb.setChecked(bool(self.profiles.get("ui", {}).get("nsfw_sources", False)))
        self.nsfw_cb.setToolTip(NSFW_HELP)
        self.nsfw_cb.toggled.connect(self.set_nsfw)
        widget(self.nsfw_cb)
        self.private_cb = QCheckBox("Open web pages in a private (incognito) window")
        self.private_cb.setChecked(PRIVATE_BROWSER[0])
        self.private_cb.setToolTip("Searches from Diagnose, Find cover and Find save game open in a private "
                                   "window, so they stay out of your browser history")
        self.private_cb.toggled.connect(self.set_private_browser)
        widget(self.private_cb)
        engine_row = QWidget()
        er = QHBoxLayout(engine_row)
        er.setContentsMargins(0, 0, 0, 0)
        self.engine_combo = QComboBox()
        self.engine_combo.addItems(saves.ENGINE_NAMES)
        self.engine_combo.setCurrentIndex(max(self.engine_combo.findText(
            self.profiles.get("ui", {}).get("search_engine", "Google")), 0))
        self.engine_combo.currentTextChanged.connect(self.set_search_engine)
        er.addWidget(QLabel("Default search engine"))
        er.addWidget(self.engine_combo)
        er.addWidget(set_role(QLabel("for Find save game → Search in browser"), "hint"), 1)
        widget(engine_row)
        tool("Tag preferences…", self.edit_tag_prefs, "Liked ♥ and disliked ✕ tags (tint in the library, filter)")
        tool("Name cleanup rules…", self.edit_name_rules, "Your own find → replace rules for game names")
        section("Tool buttons")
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
        for key, text, slot, tip in (("add", "Add…", self.add_tool, ""), ("edit", "Edit…", self.edit_tool, ""),
                                     ("remove", "Remove", self.remove_tool, ""),
                                     ("up", "▲", lambda: self.move_tool(-1), "Move up (first = the button's tool)"),
                                     ("down", "▼", lambda: self.move_tool(1), "Move down")):
            button = set_role(QPushButton(text), "secondary")
            button.clicked.connect(slot)
            button.setToolTip(tip)
            (moves if key in ("up", "down") else column).addWidget(button)
            self.tool_actions[key] = button
        column.addLayout(moves)
        column.addStretch(1)
        grid.addLayout(column, 0, 1)
        self.tools_list.setFixedHeight(column.sizeHint().height())
        hint = set_role(QLabel("Programs you start next to your games: MTool, Textractor, LunaTranslator… One tool "
                               "gets its own button by Launch; several share a Tools ▾ menu."), "hint")
        hint.setWordWrap(True)
        grid.addWidget(hint, 1, 0, 1, 2)
        widget(box)
        section("Gamescope")
        self.gs_args = QLineEdit(self.profiles.get("ui", {}).get("gamescope_args", ""))
        self.gs_args.setPlaceholderText("empty = -f -W <screen width> -H <screen height>")
        self.gs_args.setToolTip("Arguments for the Gamescope checkbox, e.g.  -f -W 2560 -H 1440 -r 144")
        self.gs_args.editingFinished.connect(self.save_gamescope_args)
        widget(self.gs_args)
        section("Ask AI")
        tool("Remove helper…", self.remove_ai_helper,
             "Delete the opencode copy this launcher downloaded (yours is kept)", role="danger")
        self.tabs.addTab(self.scrolled(page), "Settings")
        self.tabs.addTab(self.build_about_tab(), "About")

        # --- Always visible: launch row + status ---
        row = QHBoxLayout()
        self.launch_button = QPushButton("▶  Launch Game")
        self.launch_button.setMinimumHeight(40)
        self.launch_button.setDefault(True)
        set_role(self.launch_button, "launch")
        self.launch_button.clicked.connect(self.launch_game)
        self.stop_button = QPushButton("■  Stop")
        self.stop_button.setMinimumHeight(40)
        self.stop_button.setEnabled(False)
        set_role(self.stop_button, "danger")
        self.stop_button.setToolTip("Stop everything running in this game's prefix")
        self.stop_button.clicked.connect(self.stop_game)
        self.diag_button = QPushButton("Diagnose")
        self.diag_button.setMinimumHeight(40)
        set_role(self.diag_button, "secondary")
        self.diag_button.setToolTip("Why didn't it start / why did it crash? Reads the last launch's logs.")
        self.diag_button.clicked.connect(self.diagnose)
        self.tools_button = QPushButton("Tools")
        self.tools_button.setMinimumHeight(40)
        set_role(self.tools_button, "secondary")
        self.tools_button.clicked.connect(self.run_first_tool)
        row.addWidget(self.launch_button, 3)
        row.addWidget(self.diag_button, 1)
        row.addWidget(self.tools_button, 1)
        row.addSpacing(12)
        row.addWidget(self.stop_button, 1)
        root.addLayout(row)
        self.update_tools()

        row = QHBoxLayout()
        self.status = WrapLabel(grey=True)
        self.run_label = QLabel()
        row.addWidget(self.status, 1)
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

    @staticmethod
    def button_page():
        """A tab page of sections and button + description rows (Tools, Settings)."""
        page = QWidget()
        box = QVBoxLayout(page)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        box.addStretch(1)
        row = 0

        def section(text):
            nonlocal row
            if row:
                grid.setRowMinimumHeight(row, 12)
                row += 1
            grid.addWidget(set_role(QLabel(text), "section"), row, 0, 1, 2)
            row += 1

        def tool(text, slot, description, role="secondary"):
            nonlocal row
            button = set_role(QPushButton(text), role)
            button.clicked.connect(slot)
            grid.addWidget(button, row, 0)
            grid.addWidget(set_role(QLabel(description), "hint"), row, 1)
            row += 1
            return button

        def widget(w):
            nonlocal row
            grid.addWidget(w, row, 0, 1, 2)
            row += 1
            return w

        return page, section, tool, widget

    @staticmethod
    def tint_selection(view):
        """Darker selection fill so white text stays readable (Breeze #3daee9 + white = 2.49:1)."""
        pal = view.palette()
        pal.setColor(QPalette.Highlight, QColor(theme.color("primary")))
        pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        view.setPalette(pal)

    def remove_ai_helper(self):
        if not ocsetup.own_binary():
            self.set_status("This launcher has not installed an Ask AI helper"
                            + (" (an opencode you installed yourself is used)." if ocsetup.find() else "."), "info")
            return
        box = QMessageBox(QMessageBox.Question, "Remove Ask AI helper",
                          "Remove the opencode copy downloaded by this launcher?\n"
                          "You can set it up again from Diagnose → Ask AI.", parent=self)
        remove = set_role(box.addButton("Remove", QMessageBox.DestructiveRole), "danger")
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is remove:
            ocsetup.uninstall()
            self.set_status("Ask AI helper removed", "ok")

    def set_status(self, text, kind="info"):
        """Status line; kind = info | ok | warn | bad sets its colour."""
        set_role(self.status, "status", kind=kind)
        self.status.setText(text)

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
        self.set_status(f"{len(self.protons)} Proton versions found", "ok")

    def download_proton(self):
        dialog = ProtonSetupDialog(self)
        done = dialog.exec() == QDialog.Accepted
        name = dialog.installed
        dialog.deleteLater()
        if done and name:
            self.refresh_protons()
            self.set_status(f"{name} is ready: pick it on the Game tab", "ok")

    def fill_runtime_combo(self):
        self.runtime_combo.blockSignals(True)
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
        c.addItem("Per-game (created automatically)", "auto")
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
        c.addItem("Other folder…", "__browse__")
        c.blockSignals(False)

    def game_title(self, path):
        entry = self.library.get(path)
        return entry["name"] if entry else path.stem

    def game_order(self):
        """Library games whose exe exists, most recently played first, then newest folders."""
        games = [e for e in self.library.games.values() if Path(e["path"]).is_file()]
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
            c.addItem("No game yet — Browse…, Library, or drop an .exe here", None)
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
        if s["runtime"] == GE_LATEST:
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
        dialog = SetupWizard(self, self.protons)
        ui = self.profiles.setdefault("ui", {})
        dialog.nsfw.setChecked(bool(ui.get("nsfw_sources", False)))
        dialog.private.setChecked(bool(ui.get("private_browser", True)))
        accepted = dialog.exec() == QDialog.Accepted
        v = dialog.values()
        dialog.deleteLater()
        if not accepted:
            self.apply_theme(self.theme_cfg)       # the wizard previewed a look; back to the saved one
            if "nsfw_sources" not in ui:
                ui["nsfw_sources"] = False
                write_json(PROFILES_FILE, self.profiles)
            return
        P.set(games_dirs=v["games_dirs"], prefix_dir=v["prefix_dir"], setup_done=True)
        # the shared prefix follows the prefixes folder only while it is still the untouched default
        if P.data["shared_prefix"] == DEFAULTS_SETTINGS["shared_prefix"] and not P.shared_prefix.exists():
            P.set(shared_prefix=v["shared_prefix"])
        P.save()
        self.profiles.setdefault("defaults", {})["prefix"] = v["new_game_prefix"]
        self.nsfw_cb.setChecked(v["nsfw"])            # set_nsfw saves and refreshes
        ui["nsfw_sources"] = v["nsfw"]
        self.private_cb.setChecked(v["private"])
        if v["look"]:
            self.apply_theme({**self.theme_cfg, **theme.preset_theme(v["look"])})
            ui["theme"] = self.theme_cfg
        write_json(PROFILES_FILE, self.profiles)
        self.settings_changed()
        if v["ai"]:     # before the scan: its results window would open on top of this one
            self.setup_ai()
        dirs = [Path(d) for d in v["games_dirs"] if Path(d).is_dir()]
        if v["scan"] and dirs:
            self.scan_and_add(dirs)

    def setup_ai(self):
        """The wizard's "Set up Ask AI": shows what it is and waits for the "Set it up for me" button."""
        dialog = AISetupDialog(self, ready_text="Ready! Ask AI is on the Diagnose window.")
        path = dialog.run()
        dialog.deleteLater()
        return path

    def edit_folders(self):
        dialog = FoldersDialog(self)
        if dialog.exec() == QDialog.Accepted:
            P.set(**dialog.values())
            P.save()
            self.settings_changed()
            self.set_status("Folders & tools saved", "ok")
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

    def set_private_browser(self, on):
        PRIVATE_BROWSER[0] = bool(on)
        self.profiles.setdefault("ui", {})["private_browser"] = bool(on)
        write_json(PROFILES_FILE, self.profiles)

    def set_search_engine(self, name):
        self.profiles.setdefault("ui", {})["search_engine"] = name
        write_json(PROFILES_FILE, self.profiles)

    def save_gamescope_args(self):
        self.profiles.setdefault("ui", {})["gamescope_args"] = self.gs_args.text().strip()
        write_json(PROFILES_FILE, self.profiles)

    def on_setting_changed(self, *_):
        self.update_options_summary()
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
        vr_index = self.tabs.indexOf(self.vr_page)
        self.tabs.setTabText(vr_index, "VR ●" if vr_on else "VR")
        self.tabs.tabBar().setTabTextColor(vr_index, QColor(theme.color("warning_text")) if vr_on
                                           else self.palette().windowText().color())
        prefix_now = self.effective_prefix(self.game)[0] if self.game else None
        if vr_on and self.runtime_combo.currentData() == "wine":
            self.vr_hint.setText("⚠ VR modes need Proton: System Wine has no VR bridge.")
            set_role(self.vr_hint, "status", kind="warn")
        elif vr_on and self.wow64_cb.isChecked() and prefix_now is not None \
                and prefix_now != self.dedicated_prefix_of(self.game):
            self.vr_hint.setText("⚠ WoW64 in a shared or named prefix: a prefix keeps the mode it was "
                                 "created with, and other games in it don't use WoW64. "
                                 "Use a per-game prefix (Game tab → Prefix).")
            set_role(self.vr_hint, "status", kind="warn")
        elif vr_on:
            self.vr_hint.setText("")
        else:
            self.vr_hint.setText("Pick a VR mode to use one.")
            set_role(self.vr_hint, "hint")
        self.vr_hint.setVisible(bool(self.vr_hint.text()))

        if self.game:
            self.game_path_label.setText(short_path(self.game))
            self.game_path_label.setToolTip(str(self.game))
        else:
            self.game_path_label.setText("")

        prefix, overridden = self.effective_prefix(self.game)
        if prefix is None:
            text = "Select a game to see its prefix"
        else:
            text = short_path(prefix)
            if overridden:
                text = f"⚠ overridden by launch options → {text}"
            elif not prefix.exists():
                text += "   (new, created on first launch)"
            elif prefix == P.shared_prefix:
                text += "   (shared with other games)"
        warn = prefix is not None and overridden
        if prefix is not None:
            ver = core.prefix_version(prefix)
            backend = self.runtime_combo.currentData()
            if ver:
                text += f"\nLast run with {ver}"
                runtime_ver = core.runtime_version(self.protons[backend]) if backend in self.protons else None
                if backend == "wine":
                    text += "  ⚠ System Wine on a Proton prefix"
                    warn = True
                elif core.is_older(runtime_ver, ver):
                    text += f"  ⚠ {runtime_ver} is older"
                    warn = True
        missing = self.runtime_missing
        if missing and missing[0] == self.game:
            text += f"\n⚠ Saved runtime {missing[1]} is not installed; {missing[2]} will be used"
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
            self.set_status(f"{self.runtime_missing[1]} is not installed: {self.runtime_missing[2]} is "
                            "selected for now (saved only when you launch or pick one)", "warn")
        self.update_engine_label()
        self.update_game_cover()
        self.load_review()

    # ------------------------------------------------------
    # Game tab adapts to the window height:
    #   full    : options + rating + notes
    #   no-notes: options only (rating and notes hidden)
    #   compact : options folded into one button that opens them in a drop-down panel
    # ------------------------------------------------------

    NOTES_MIN = 70           # px of notes worth showing

    def eventFilter(self, obj, event):
        if obj is getattr(self, "game_page_ref", None) and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.update_game_layout)
        elif hasattr(self, "library_list") and obj is self.library_list.viewport() \
                and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.fit_card_headers)
            QTimer.singleShot(0, self.update_sticky_header)
        return super().eventFilter(obj, event)

    def update_game_layout(self):
        grid, page = self.game_grid, self.game_page
        top = grid.cellRect(5, 1).bottom()
        if top <= 0:
            return
        m = grid.contentsMargins()
        sp = max(grid.verticalSpacing(), 0)
        options_h = self.options_panel.sizeHint().height()
        rating_h = self.rating_row.sizeHint().height()
        need_mid = top + 8 + sp + options_h + m.bottom() + sp
        need_full = need_mid + 8 + sp + rating_h + sp + self.NOTES_MIN
        h = page.height()
        mode = "full" if h >= need_full else "no-notes" if h >= need_mid else "compact"
        if mode == self.game_mode and (mode == "compact" or self.options_panel.parent() is page):
            return
        self.game_mode = mode
        for w in (self.rating_label, self.rating_row, self.notes_label, self.notes_edit):
            w.setVisible(mode == "full")
        compact = mode == "compact"
        self.options_label.setAlignment(Qt.AlignRight | (Qt.AlignVCenter if compact else Qt.AlignTop))
        self.options_label.setContentsMargins(0, 0 if compact else 5, 0, 0)
        if compact:
            self.options_panel.hide()
            self.options_button.show()
            self.update_options_summary()
        else:
            if self.options_panel.parent() is not page:
                self.options_popup.hide()
                self.options_popup.layout().removeWidget(self.options_panel)
                self.options_panel.setParent(page)
                grid.addWidget(self.options_panel, 7, 1, 1, 3)
            self.options_panel.show()
            self.options_button.hide()

    def update_options_summary(self):
        if not hasattr(self, "options_button"):
            return
        parts = []
        text = self.options_edit.text().strip()
        if text:
            parts.append(text if len(text) <= 40 else text[:38] + "…")
        for cb, short in ((self.jp_cb, "JP locale"), (self.protonlog_cb, "Proton log"),
                          (self.gamescope_cb, "Gamescope"), (self.nvapi_cb, "NVAPI off")):
            if cb.isChecked():
                parts.append(short)
        self.options_button.setText((" · ".join(parts) if parts else "none") + "   ▾")

    def show_options_popup(self):
        pop = self.options_popup
        if self.options_panel.parent() is not pop:
            self.game_grid.removeWidget(self.options_panel)
            pop.layout().addWidget(self.options_panel)
        self.options_panel.show()
        width = max(self.options_button.width(), 420)
        pop.setFixedWidth(width)
        pop.adjustSize()
        pos = self.options_button.mapToGlobal(QPoint(0, self.options_button.height()))
        pop.move(pos)
        pop.show()
        self.options_edit.setFocus()

    def new_game_settings(self, exe=None):
        old = exe is not None and str(exe) in self.profiles.get("ui", {}).get("vr_session_games", [])
        s = {**NEW_GAME_DEFAULTS, **self.profiles.get("defaults", {}), "vr_mode": "session" if old else "off"}
        if s["runtime"] == GE_LATEST:
            s["runtime"] = default_runtime(self.protons)
        return s

    def edit_defaults(self):
        current = self.current_settings() if self.game else None
        dialog = DefaultsDialog(self, list(self.protons), self.profiles.get("defaults", {}), current)
        if dialog.exec() == QDialog.Accepted:
            self.profiles["defaults"] = dialog.values()
            write_json(PROFILES_FILE, self.profiles)
            self.set_status("New-game defaults saved", "ok")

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
        if not self.game or not self.game.is_file():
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
                text += "   (Unity Translator: Tools tab)"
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

    def select_game(self, path, bump=None):
        """Make path the current game (added to the library if it is new). `bump` is ignored: the dropdown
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
            self, "Select Windows game", str(start),
            "Windows executables (*.exe);;All files (*)")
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
                self, "Select prefix folder (the one containing pfx/)", str(P.prefix_dir))
            problem = core.check_prefix_folder(path) if path else None
            if problem:
                message, suggestion = problem
                if suggestion and QMessageBox.question(
                        self, "Prefix folder", f"{message}\n\nUse {suggestion} instead?") == QMessageBox.Yes:
                    path = str(suggestion)
                else:
                    if not suggestion:
                        QMessageBox.warning(self, "Prefix folder", message)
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

    def chosen_prefix(self, exe):
        return self.effective_prefix(exe)[0]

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
    log = open(CRASH_LOG, "a", buffering=1)
    log.write(f"\n=== start {datetime.now():%Y-%m-%d %H:%M:%S} pid {os.getpid()}\n")
    faulthandler.enable(file=log, all_threads=True)

    def hook(kind, value, tb):
        log.write(f"--- uncaught {datetime.now():%H:%M:%S}\n")
        traceback.print_exception(kind, value, tb, file=log)
        sys.__excepthook__(kind, value, tb)

    sys.excepthook = hook
    threading.excepthook = lambda args: hook(args.exc_type, args.exc_value, args.exc_traceback)
    return log


def main():
    # KDE Wayland does not let apps place their own window, so the saved position/monitor would be
    # ignored. Through XWayland it is restored exactly (sharp at 100 % scale; fractional scaling may blur).
    # Set QT_QPA_PLATFORM=wayland to opt out.
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" and os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    crash_log = enable_crash_log()   # noqa: F841  (kept open for faulthandler)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName(APP_ID)        # Wayland/taskbar match the window to <APP_ID>.desktop and its icon
    if logo_file():                                  # the title-bar icon when started without the .desktop file
        app.setWindowIcon(QIcon(str(logo_file())))
    theme.install(app)
    set_bridge(Bridge())
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(CONFIG_DIR / "launcher.lock"))     # two windows would overwrite each other's saves
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already running.")
        sys.exit(0)
    window = Launcher()
    lib.ON_SAVE_ERROR = lambda path, error: window.set_status(
        f"⚠ Could not save {Path(path).name}: {error}", "bad")
    window.show()
    QTimer.singleShot(300, window.storage_warning)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

