"""Shared constants, helpers and imports of Chira Launcher (chira_* modules).

Other modules use `from chira_common import *`.

Helper modules next to this file:
  chira_engines.py  engine detection
  chira_library.py  library storage, folder scan, display names
  chira_covers.py   cover search (Steam, DLsite, VNDB)
"""

import atexit
import base64
import csv
import hashlib
from html import escape as html_escape
from urllib.parse import quote
import json
import xml.etree.ElementTree as ET
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chira_i18n import QT_TR_NOOP, tr  # noqa: E402
import chira_covers as covers      # noqa: E402
import chira_i18n as i18n          # noqa: E402
import chira_engines as engines    # noqa: E402
import chira_library as lib        # noqa: E402
import chira_diagnose as diag      # noqa: E402
import chira_opencode as ocsetup   # noqa: E402
import chira_protondl as protondl   # noqa: E402
import chira_theme as theme        # noqa: E402
import chira_launchcore as core    # noqa: E402
import chira_saves as saves        # noqa: E402
import chira_saveinstall as sv    # noqa: E402
import chira_savepaths as savepaths  # noqa: E402
import chira_savebulk as bulk     # noqa: E402
import chira_dupes as dupes       # noqa: E402
import chira_mtool as mtool      # noqa: E402
from chira_launchcore import parse_launch_options, latest_ge, wine_dir, expand_template, windows_path  # noqa: E402,F401
from chira_theme import set_role   # noqa: E402
from chira_log import note_error  # noqa: E402
from chira_platform import WINDOWS  # noqa: E402
import chira_win as win  # noqa: E402

import shiboken6
from PySide6.QtCore import Qt, QBuffer, QByteArray, QEvent, QFile, QIODevice, QItemSelectionModel, QLockFile, QObject, QPoint, QRectF, QSize, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QImage, QImageReader, QKeySequence, QLinearGradient, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QLineEdit, QPushButton, QToolButton, QComboBox, QCheckBox, QFileDialog,
    QMessageBox, QTabWidget, QListWidget, QListWidgetItem, QMenu, QDialog,
    QDialogButtonBox, QInputDialog, QSlider, QButtonGroup, QTextBrowser, QProgressBar,
    QSpinBox, QColorDialog, QGraphicsScene, QGraphicsPixmapItem, QGraphicsBlurEffect, QFontComboBox,
    QPlainTextEdit, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QFrame, QScrollArea,
    QRadioButton, QStackedWidget,
)
if WINDOWS:
    class QFileDialog(QFileDialog):
        """Qt gives C:/Games/x; everything here compares and shows C:\\Games\\x."""
        @staticmethod
        def getExistingDirectory(*args, **kwargs):
            return _native(_FileDialog.getExistingDirectory(*args, **kwargs))

        @staticmethod
        def getOpenFileName(*args, **kwargs):
            path, chosen = _FileDialog.getOpenFileName(*args, **kwargs)
            return _native(path), chosen

        @staticmethod
        def getSaveFileName(*args, **kwargs):
            path, chosen = _FileDialog.getSaveFileName(*args, **kwargs)
            return _native(path), chosen

    _FileDialog = QFileDialog.__base__

    def _native(path):
        return path and str(Path(path))
from chira_settings import P, HOME, APP_ID, APP_NAME, APP_VERSION, CONFIG_DIR, DATA_DIR, CACHE_DIR  # noqa: E402,F401  (folders: Settings)
from chira_settings import DEFAULTS as DEFAULTS_SETTINGS  # noqa: E402,F401
STEAM_CANDIDATES = [HOME / ".local" / "share" / "Steam", HOME / ".steam" / "steam", HOME / ".steam" / "root",
                    HOME / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
                    HOME / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam"]
# STEAM_COMPAT_CLIENT_INSTALL_PATH: the first Steam install that exists (Proton only needs it to exist)
STEAM_DIR = next((d for d in STEAM_CANDIDATES if (d / "steamapps").is_dir()), STEAM_CANDIDATES[0])

RECENT_FILE = CONFIG_DIR / "recent.json"
PROFILES_FILE = CONFIG_DIR / "profiles-v2.json"
LOG_DIR = CACHE_DIR / "logs"


def vr_modes():
    """VR tab choices. The runtime modes appear only when their runtime is set in Settings → Folders."""
    if WINDOWS:
        return [("session", tr("On, if the game uses it")), ("off", tr("Off (VR hidden from the game)"))]
    modes = [("off", tr("Off (VR hidden from the game)")),
             ("session", tr("Session default (your desktop VR setup)"))]
    if P.openvr_runtime:
        modes.append(("xrizer", tr("OpenVR game via {name}").format(name=P.openvr_runtime.name)))
    if P.openxr_runtime_json:
        name = P.openxr_runtime_json.stem
        modes.append(("openxr", tr("OpenXR game via {name}").format(name=name)))
        modes.append(("openxr_oculus", tr("OpenXR game via {name}, reported as \"Oculus\" (Meta OVR games)"
                                       ).format(name=name)))
    return modes


def shared_label():
    name = P.shared_prefix.name
    return tr("Shared prefix") if name.lower() in ("shared", "pfx") else tr("Shared prefix — {name}"
                                                                     ).format(name=name)


# Unity Translator packages (Settings → Folders): BepInEx/<mono-x64|mono-x86|il2cpp-x64>, XUnity, XUnity-IL2CPP
def bepinex_dir():
    return P.unity_tools_dir / "BepInEx"


def xunity_dir(il2cpp=False):
    return P.unity_tools_dir / ("XUnity-IL2CPP" if il2cpp else "XUnity")


DEFAULTS = {
    "runtime": "ge-latest",           # Proton folder name, "wine", or ge-latest (newest GE-Proton)
    "prefix": "shared",               # "shared", "auto" or an absolute path
    "launch_options": "",
    "gamescope": False,
    "nvapi_off": False,
    "jp_locale": False,
    "proton_log": False,
    "vr_mode": "off",
    "vr_wow64": True,
}

# What a game gets the first time it is opened (editable: Tools → New-game defaults…).
# Stored in profiles-v2.json under "defaults"; games that already have a profile keep it.
GE_LATEST = "ge-latest"           # resolved to the newest installed GE-Proton when a game is added
NEW_GAME_DEFAULTS = {**DEFAULTS, "runtime": GE_LATEST}


def default_runtime(protons):
    if WINDOWS:
        return "windows"
    """For a game whose runtime is unknown: newest GE-Proton, else the newest other Proton, else Wine."""
    return latest_ge(protons) or (sorted(protons)[-1] if protons else "wine")


# Colours: chira_theme tokens and roles (set_role); nothing is hard-coded here.

COVER_SIZE = QSize(96, 54)


# ----------------------------------------------------------
# Storage
# ----------------------------------------------------------

def read_json(path, default, expect=None):
    return lib.load_json(path, default, expect)


def write_json(path, data):
    return lib.save_json(path, data)


def load_profiles():
    data = read_json(PROFILES_FILE, None, dict)
    if isinstance(data, dict):
        data.pop("last", None)        # old behaviour: new games copied the last game's settings
        if not isinstance(data.get("games"), dict):
            data["games"] = {}
        data["games"] = {k: v for k, v in data["games"].items() if isinstance(v, dict)}
        for key in ("defaults", "ui"):                # a hand-edited file must not stop the start
            if not isinstance(data.get(key), dict):
                data[key] = {}
        if not isinstance(data["ui"].get("theme", {}), dict):
            del data["ui"]["theme"]
        return data
    return {"games": {}, "defaults": {}}


def load_recent():
    return [Path(p) for p in read_json(RECENT_FILE, [], list) if isinstance(p, str) and os.path.isfile(p)]


# ----------------------------------------------------------
# Helpers
# ----------------------------------------------------------

def steam_libraries():
    """steamapps folders of every Steam install and every extra library (libraryfolders.vdf)."""
    found = []
    for steam in STEAM_CANDIDATES:
        apps = steam / "steamapps"
        if apps.is_dir():
            found.append(apps)
        try:
            vdf = (apps / "libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for path in re.findall(r'"path"\s+"([^"]+)"', vdf):
            extra = Path(path.replace("\\\\", "\\")) / "steamapps"
            if extra.is_dir():
                found.append(extra)
    return found


def find_protons():
    """Proton folders by name: custom builds (compatibilitytools.d) and Steam-installed ones in any
    Steam library, also Flatpak Steam."""
    if WINDOWS:
        return {}
    roots = [steam / "compatibilitytools.d" for steam in STEAM_CANDIDATES]
    roots += [apps / "common" for apps in steam_libraries()]
    seen = {}
    for root in roots:
        try:
            dirs = list(root.iterdir())
        except OSError:
            continue
        for d in dirs:
            proton = d / "proton"
            if proton.is_file() and os.access(proton, os.X_OK):
                seen.setdefault(str(proton.resolve()), d)
    return {d.name: d for d in sorted(seen.values(), key=lambda p: p.name.lower())}


def safe_id(exe):
    exe = Path(exe).expanduser()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", exe.stem).strip("-") or "game"
    digest = hashlib.sha256(str(exe.resolve()).encode("utf-8")).hexdigest()[:8]
    return f"{name}-{digest}"


def dedicated_prefix(exe):
    return P.prefix_dir / safe_id(exe)


def log_file(exe):
    return LOG_DIR / f"{safe_id(exe)}.log"


def is_auto_prefix(name, auto_names=None):
    """A per-game prefix made by the launcher. With auto_names (the per-game prefix names of the library's
    games), only those count, so a user folder like "backup-20261110" still shows as a named prefix."""
    if auto_names is not None:
        return name in auto_names
    return re.search(r"-[0-9a-f]{8}$", name) is not None


def short_path(path):
    path = Path(path)
    try:
        root = lib.games_dir_of(path)
        if root is not None and path != root:     # the games folder itself would shorten to "."
            return str(path.relative_to(root))
    except ValueError:
        pass
    try:
        return "~" + os.sep + str(path.relative_to(HOME))
    except ValueError:
        return str(path)


def child_env(extra=None):
    """os.environ for programs the launcher starts, without the launcher's own QT_QPA_PLATFORM."""
    env = os.environ.copy()
    if core.ORIGINAL_QT_QPA is None:
        env.pop("QT_QPA_PLATFORM", None)
    else:
        env["QT_QPA_PLATFORM"] = core.ORIGINAL_QT_QPA
    env.update(extra or {})
    return env


def open_path(path):
    if WINDOWS:
        try:
            os.startfile(str(path))
        except OSError as error:          # nothing is set to open this kind of file
            note_error(error)
        return
    track(subprocess.Popen(["xdg-open", str(path)], env=child_env()))


PRIVATE_BROWSER = [True]     # Settings → "Open web pages in a private (incognito) window"; set at start


def open_private(url):
    """Open url in the default browser: in a private/incognito window when that setting is on.
    Web addresses only: links come from web sites, and a browser reads "--…" as one of its own switches."""
    if not str(url).lower().startswith(("http://", "https://")):
        note_error(ValueError("not a web address, not opened: {value}".format(value=str(url)[:80])))
        return
    if not PRIVATE_BROWSER[0]:
        open_path(url)
        return
    if WINDOWS:
        exe = win.browser_exe()
        name = exe.stem.lower() if exe else ""
        flag = private_flag("chromium" if name == "browser" else name)          # browser.exe: Yandex Browser
        if flag:
            track(subprocess.Popen([str(exe), flag, url], env=child_env()))
        else:
            open_path(url)
        return
    try:
        desktop = subprocess.run(["xdg-settings", "get", "default-web-browser"],
                                 capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        desktop = ""
    app_id = desktop.removesuffix(".desktop")              # a Flatpak id is case-sensitive
    app = app_id.lower()
    flag = private_flag(app)
    if flag and app.count(".") >= 2:
        flatpak = shutil.which("flatpak")
        if flatpak and subprocess.run(["flatpak", "info", app_id], capture_output=True).returncode == 0:
            track(subprocess.Popen([flatpak, "run", app_id, flag, url]))
            return
    names = [app.split(".")[-1], app, app.split("_")[-1]] if flag else []          # snap: chromium_chromium
    for binary in names + ["firefox", "chromium-browser", "chromium", "google-chrome"]:
        if shutil.which(binary) and private_flag(binary):     # the switch of the program really started
            track(subprocess.Popen([shutil.which(binary), private_flag(binary), url]))
            return
    open_path(url)


def private_flag(browser):
    """The private-window switch of a browser named like that, or None."""
    for flag, names in (("--private-window", ("firefox", "librewolf", "waterfox", "floorp", "zen")),
                        ("--inprivate", ("edge",)),
                        ("--incognito", ("chrom", "brave", "vivaldi", "opera"))):
        if any(n in browser for n in names):
            return flag
    return None


def plain_tip(text):
    """Tooltip text with parts from websites: shown as written, never as HTML (which could load a picture)."""
    return f"<qt>{html_escape(text)}</qt>".replace("\n", "<br>") if "<" in text else text


class QuietBrowser(QTextBrowser):
    """Shows text from websites and models; never loads anything it names (a picture, a file, a network share)."""

    def loadResource(self, kind, url):
        if getattr(kind, "value", kind) != 2:              # QTextDocument.ImageResource
            return None
        empty = QImage(1, 1, QImage.Format_ARGB32)         # for None, Qt opens the file with that name itself
        empty.fill(Qt.transparent)
        return empty


class WrapLabel(QLabel):
    """Label that wraps long paths instead of widening the window."""

    def __init__(self, text="", grey=False):
        super().__init__()
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if grey:
            self.setProperty("role", "muted")
        self.setText(text)

    def setText(self, text):
        # zero-width spaces give Qt places to break inside long paths; text() and Copy leave them out
        self.plain = text or ""
        super().setText(re.sub(r"([/_\-.,·])", "\\1\u200b", self.plain))

    def text(self):
        return self.plain

    def selection(self):
        return (self.selectedText() or self.plain).replace("\u200b", "")

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            QApplication.clipboard().setText(self.selection())
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction(tr("Copy"), lambda: QApplication.clipboard().setText(self.selection()))
        menu.exec(event.globalPos())
        menu.deleteLater()


# ----------------------------------------------------------
# Running games: processes whose environment names a prefix
# ----------------------------------------------------------

win.games_folders = lambda: P.games_dirs
SEEN = [win.Running()]          # Windows: the last look at what runs, for process_name() and the others below
PREFIX_VARS = (b"WINEPREFIX=", b"STEAM_COMPAT_DATA_PATH=")


def running_prefixes():
    """{prefix dir (the one holding pfx/): [pids]} for this user's Wine/Proton processes. On Windows the same
    question by game folder (chira_win.Running)."""
    if WINDOWS:
        SEEN[0] = win.running()
        return SEEN[0]
    result = {}
    uid = os.getuid()
    own = os.getpid()
    for name in os.listdir("/proc"):
        if not name.isdigit() or int(name) == own:
            continue
        try:
            if os.stat(f"/proc/{name}").st_uid != uid:
                continue
            with open(f"/proc/{name}/environ", "rb") as f:
                env = f.read()
        except OSError:
            continue
        for var in env.split(b"\0"):
            if var.startswith(PREFIX_VARS):
                value = var.split(b"=", 1)[1].decode(errors="ignore").rstrip("/")
                if value.endswith("/pfx"):
                    value = value[:-4]
                result.setdefault(value, set()).add(int(name))
    return result


def duration_text(seconds, say=tr):
    minutes = int(seconds // 60)
    if minutes < 60:
        return say(QT_TR_NOOP("{minutes} min") if minutes else QT_TR_NOOP("<1 min")).format(minutes=minutes)
    hours, minutes = divmod(minutes, 60)
    text = QT_TR_NOOP("{hours} h {minutes:02d} min") if hours < 100 else QT_TR_NOOP("{hours} h")
    return say(text).format(hours=hours, minutes=minutes)


def play_stats(entry, long=False):
    count = entry.get("play_count") or 0
    time_text = duration_text(entry.get("play_seconds") or 0)
    if long:
        return tr("played {time_text} in {count} session{s}"
               ).format(time_text=time_text, count=count, s='s' if count != 1 else '')
    return f"{time_text} · {count}×"


def wine_cmdlines(running):
    """{pid: lower-case command line with / separators} for the running Wine processes. On Windows the program's
    path: that already says which game it is."""
    if WINDOWS:
        return {pid: p.path.replace("\\", "/").lower() for pid, p in running.procs.items() if p.path}
    result = {}
    for pids in running.values():
        for pid in pids:
            try:
                raw = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                continue
            result[pid] = raw.replace(b"\0", b" ").decode(errors="ignore").replace("\\", "/").lower()
    return result


def process_start(pid):
    """Process start time (seconds since boot; on Windows since 1970, like uptime() there), or None."""
    if WINDOWS:
        proc = SEEN[0].procs.get(pid)
        return proc.created if proc else None
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        return int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, IndexError, ValueError):
        return None


def uptime():
    if WINDOWS:
        return time.time()
    try:
        return float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError):
        return None


def process_name(pid):
    if WINDOWS:
        proc = SEEN[0].procs.get(pid)
        return proc.name if proc else ""
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def process_exe(pid):
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return ""


def process_sid(pid):
    try:
        return os.getsid(pid)
    except OSError:
        return None


def is_wine_process(pid, sessions=()):
    """True for Wine/Proton processes (and anything in a session the launcher started); False for
    unrelated programs that merely have WINEPREFIX in their environment (a terminal, an editor…)."""
    if sessions and process_sid(pid) in sessions:
        return True
    exe = process_exe(pid)
    name = process_name(pid).lower()
    base = os.path.basename(exe).lower()
    if name.endswith(".exe") or base.startswith(("wine", "wineserver")) or "-preloader" in base:
        return True
    return "/files/bin/" in exe or "/files/lib" in exe or "/dist/bin/" in exe


def prefix_wineserver(pids):
    """The /proc/<pid>/exe of the wineserver among pids, or None."""
    for pid in pids:
        if process_name(pid).startswith("wineserver"):
            exe = process_exe(pid)
            if exe:
                return exe
    return None


# ----------------------------------------------------------
# Background work (results come back on the GUI thread)
# ----------------------------------------------------------

class Bridge(QObject):
    """The only object background threads talk to. It lives as long as the app,
    so a result can never arrive at a Qt object that was already deleted."""

    done = Signal(object, object)
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.done.connect(lambda callback, value: callback(value))
        self.call.connect(lambda function: function())

    def post(self, function):
        """Run function() on the GUI thread (safe to call from any thread)."""
        try:
            self.call.emit(function)
        except RuntimeError:               # the app is shutting down: nobody is left to tell
            pass

    def run(self, work, callback):
        def body():
            try:
                value = work()
            except Exception as error:     # surfaced to the callback
                value = error
            try:
                self.done.emit(callback, value)
            except RuntimeError:           # the app is shutting down: nobody is left to tell
                pass
        threading.Thread(target=body, daemon=True).start()


_BRIDGE = []


def bridge():
    """The app's single Bridge (set in main())."""
    return _BRIDGE[0]


def set_bridge(b):
    _BRIDGE[:] = [b]


def placeholder_icon(text, size=COVER_SIZE):
    """A cover for a game without one: a soft diagonal gradient in a muted colour picked from the name, with
    its initials."""
    name = (text or "?").strip() or "?"
    hue = int(hashlib.md5(name.encode("utf-8", "replace")).hexdigest()[:4], 16) % 360
    pixmap = QPixmap(size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    grad = QLinearGradient(0, 0, size.width(), size.height())
    grad.setColorAt(0, QColor.fromHsl(hue, 60, 70))
    grad.setColorAt(1, QColor.fromHsl((hue + 40) % 360, 50, 34))
    painter.setBrush(grad)
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(pixmap.rect().adjusted(1, 1, -1, -1), 6, 6)
    words = [w for w in re.split(r"[\s_\-:]+", name) if w]
    initials = "".join(w[0] for w in words[:2]).upper() if len(words) > 1 else name[:1].upper()
    font = QFont()
    font.setPixelSize(max(10, int(size.height() * 0.32)))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255, 110))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, initials)
    painter.end()
    return QIcon(pixmap)


def load_image(source, size, mode=Qt.KeepAspectRatio):
    """An image file or its bytes, scaled to size (as mode says) while it is decoded: a JPEG cover is then
    never held, or worked through, at full size. A null QImage when it is not an image."""
    if isinstance(source, (bytes, bytearray)):
        buffer = QBuffer()
        buffer.setData(bytes(source))
        buffer.open(QBuffer.ReadOnly)
        reader = QImageReader(buffer)
    else:
        reader = QImageReader(str(source))
    reader.setDecideFormatFromContent(True)
    full = reader.size()
    if full.isValid():
        reader.setScaledSize(full.scaled(size, mode))
        return reader.read()
    image = reader.read()                  # a format that says its size only once read (ICNS)
    return image if image.isNull() else image.scaled(size, mode, Qt.SmoothTransformation)


def cover_icon(source, size=COVER_SIZE):
    """Cover scaled to fit size, centred on a transparent canvas."""
    scaled = QPixmap.fromImage(load_image(source, size))
    if scaled.isNull():
        return None
    canvas = QPixmap(size)
    canvas.fill(QColor(0, 0, 0, 0))
    painter = QPainter(canvas)
    painter.drawPixmap((size.width() - scaled.width()) // 2,
                       (size.height() - scaled.height()) // 2, scaled)
    painter.end()
    return QIcon(canvas)


def cover_fill_icon(source, size, max_crop=0.25):
    """Cover that fills size (a card): cropped in the middle when that cuts at most max_crop of the image,
    otherwise shown whole on a blurred, darker copy of itself (no empty bars)."""
    filled = QPixmap.fromImage(load_image(source, size, Qt.KeepAspectRatioByExpanding))
    if filled.isNull():
        return None
    target = size.width() / size.height()
    aspect = filled.width() / filled.height()
    crop = 1 - min(aspect, target) / max(aspect, target)
    canvas = QPixmap(size)
    canvas.fill(QColor(0, 0, 0, 0))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    if crop <= max_crop:
        painter.drawPixmap((size.width() - filled.width()) // 2, (size.height() - filled.height()) // 2, filled)
    else:
        tiny = filled.scaled(max(1, filled.width() // 16), max(1, filled.height() // 16),
                             Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        blurred = tiny.scaled(filled.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        painter.drawPixmap((size.width() - blurred.width()) // 2, (size.height() - blurred.height()) // 2,
                           blurred)
        painter.fillRect(canvas.rect(), QColor(0, 0, 0, 120))
        fitted = filled.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        painter.drawPixmap((size.width() - fitted.width()) // 2, (size.height() - fitted.height()) // 2, fitted)
    painter.end()
    return QIcon(canvas)


class WheelGuard(QObject):
    """The mouse wheel never changes a dropdown, a tab row or a slider (nor a number box that is not being
    edited): it scrolls the page around them instead, or does nothing."""

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Wheel or not isinstance(obj, QWidget):
            return False
        from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QScrollBar, QTabBar
        if isinstance(obj, QScrollBar):
            return False
        if isinstance(obj, (QComboBox, QTabBar, QSlider)) or (isinstance(obj, QAbstractSpinBox)
                                                               and not obj.hasFocus()):
            parent = obj.parentWidget()
            while parent is not None:
                if isinstance(parent, QAbstractScrollArea) and not isinstance(parent, QComboBox):
                    bar = parent.verticalScrollBar()
                    if bar.isVisible():
                        QApplication.sendEvent(bar, event)
                    break
                parent = parent.parentWidget()
            return True
        return False


_WHEEL_GUARD = []


CHILDREN = []          # programs the launcher started and nobody waits for: polled so they don't stay zombies


def track(proc):
    """Remember a started process so reap_children() collects its exit status when it ends."""
    CHILDREN.append(proc)
    return proc


def reap_children():
    """Collect finished children (called every 2 s by the running check). A finished Proton/wineserver or
    xdg-open stayed a zombie until the launcher quit, because nothing waited for it. A child with an `on_exit`
    gets it called with the exit code."""
    done = [p for p in CHILDREN if p.poll() is not None]
    CHILDREN[:] = [p for p in CHILDREN if p not in done]
    for proc in done:
        if getattr(proc, "on_exit", None):
            proc.on_exit(proc.returncode)


def guard_wheel(root):
    """Under root: every dropdown, tab row, slider and number box gets the WheelGuard (one shared filter on
    those widgets only, so other events never pass through Python), and buttons, dropdowns and tab rows take
    focus from Tab only, so the focus ring shows for keyboard use and not after a mouse click."""
    from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QTabBar
    if not _WHEEL_GUARD:
        _WHEEL_GUARD.append(WheelGuard(QApplication.instance()))
    for w in root.findChildren(QWidget):
        if isinstance(w, (QComboBox, QTabBar, QSlider, QAbstractSpinBox)) and not w.property("wheel_guarded"):
            w.setProperty("wheel_guarded", True)
            w.installEventFilter(_WHEEL_GUARD[0])
        if isinstance(w, (QAbstractButton, QComboBox, QTabBar)) and w.focusPolicy() == Qt.StrongFocus:
            w.setFocusPolicy(Qt.TabFocus)


def scroll_body(dialog):
    """A dialog whose content scrolls while its last row (the buttons) stays visible. Returns (body, outer):
    add the content to body and the button row to outer. Use fit_to_screen after the content is built."""
    outer = QVBoxLayout(dialog)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    inner = QWidget()
    inner.setAutoFillBackground(False)
    area.viewport().setAutoFillBackground(False)
    body = QVBoxLayout(inner)
    body.setContentsMargins(0, 0, 0, 0)
    area.setWidget(inner)
    outer.addWidget(area, 1)
    dialog._scroll_area = area
    return body, outer


def fit_to_screen(dialog, margin=48):
    """Size a scroll_body dialog to its content, but never taller or wider than the screen's free area
    (taskbar and panels excluded), so the button row is always on screen and clickable."""
    area = getattr(dialog, "_scroll_area", None)
    parent = dialog.parentWidget()
    screen = (parent.window() if parent else dialog).screen() or QApplication.primaryScreen()
    free = screen.availableGeometry() if screen else None
    if area is not None:
        inner = area.widget()
        need = inner.sizeHint()
        bar = area.verticalScrollBar().sizeHint().width()
        area.setMinimumWidth(need.width() + bar)
        hint = dialog.sizeHint()
        height = hint.height() - area.sizeHint().height() + need.height() + 4
    else:
        hint = dialog.sizeHint()
        height = hint.height()
    width = hint.width()
    if free is not None:
        height = min(height, free.height() - margin)
        width = min(width, free.width() - margin)
        if area is not None:
            area.setMinimumWidth(min(area.minimumWidth(), width - 24))
    dialog.resize(width, height)
    if free is not None:
        geo = dialog.frameGeometry()
        geo.moveCenter((parent.window().frameGeometry() if parent else free).center())
        geo.moveTop(max(free.top(), min(geo.top(), free.bottom() - geo.height())))
        geo.moveLeft(max(free.left(), min(geo.left(), free.right() - geo.width())))
        dialog.move(geo.topLeft())


def alive(widget):
    """True while a dialog is open and its Qt object still exists."""
    return getattr(widget, "is_open", False) and shiboken6.isValid(widget)


# ----------------------------------------------------------
# Main window
# ----------------------------------------------------------

# Ask AI runs opencode sealed off from the user's own opencode setup: its own HOME (no global
# ~/.config/opencode with MCP servers, agents, skills or permissions), a private server (--standalone, not
# the user's background service) and a working folder outside the home folder (opencode also loads every
# .opencode/ folder above the working folder, e.g. ~/.opencode).
AI_HOME = DATA_DIR / "ai-home"
_ai_tmp = []     # the folder made for this run when there is no XDG_RUNTIME_DIR


def ai_dir():
    """The working folder: in the user's own runtime folder, else a new private one under /tmp (a fixed
    name there could be made first by someone else on the machine)."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / f"{APP_ID}-ai"
    if not _ai_tmp:
        _ai_tmp.append(Path(tempfile.mkdtemp(prefix=f"{APP_ID}-ai-")))
        atexit.register(shutil.rmtree, _ai_tmp[0], True)
    return _ai_tmp[0]


AI_DEFAULT_MODEL = "opencode/deepseek-v4.1-flash-free"
# Tools stay listed (the free tier refuses requests with tools removed, as "Free usage limit reached") but
# everything except web search and fetch is "ask" ("*" also covers tools newer opencode adds, e.g. execute),
# which a non-interactive `opencode run` always rejects. "websearch": without a provider chosen, opencode
# asks "Allow OpenCode to search the web?" on first use, which `run` cancels ("Web search cancelled").
AI_CONFIG = {
    "$schema": "https://opencode.ai/config.json",
    "mcp": {},
    "permission": {"*": "ask", **{t: "ask" for t in ("bash", "edit", "read", "glob", "grep", "list", "task",
                                                     "todowrite", "external_directory", "skill")},
                   "webfetch": "allow", "websearch": "allow"},
    "websearch": {"provider": "random"},
}


def ai_env():
    """Environment for `opencode run`: the launcher's own opencode home, nothing from the user's setup."""
    env = child_env()
    for key in [k for k in env if k.startswith("OPENCODE_")]:
        env.pop(key)
    if WINDOWS:
        env.update(USERPROFILE=str(AI_HOME))
    env.update(HOME=str(AI_HOME), XDG_CONFIG_HOME=str(AI_HOME / ".config"),
               XDG_DATA_HOME=str(AI_HOME / ".local" / "share"), XDG_STATE_HOME=str(AI_HOME / ".local" / "state"),
               XDG_CACHE_HOME=str(AI_HOME / ".cache"), OPENCODE_DISABLE_CLAUDE_CODE="1",
               PWD=str(ai_dir()),   # opencode takes its folder from PWD, not the real cwd: without this it loads
                                    # the opencode.json/.opencode/AGENTS.md of wherever the launcher was started
               OPENCODE_DISABLE_CLAUDE_CODE_SKILLS="1", OPENCODE_DISABLE_AUTOUPDATE="1")
    return env


def prepare_ai_dir(webfetch=True):
    """Write the locked-down opencode.json into the AI working folder; returns the folder."""
    folder = ai_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    AI_HOME.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(json.dumps(AI_CONFIG))
    if not webfetch:
        cfg["permission"]["webfetch"] = "ask"
    (folder / "opencode.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return folder
AI_PROMPT = """A Windows game fails to start or crashes on Linux when launched \
through Proton/Wine from a custom launcher (not Steam: Steam paths like ~/steam-<appid>.log or \
compatdata/<appid> do not apply; the launcher already collected the logs below). Search the web (WineHQ, ProtonDB, GitHub issues, \
Reddit, PCGamingWiki, forums) for these errors and this game, then answer.

Answer in this format, short, in Markdown:
**Most likely cause:** one or two sentences, and say how sure you are.
**Try in this order:** numbered steps. For each give the exact thing to change: a launch-options string \
in Steam style (e.g. `PROTON_USE_WINED3D=1 %command% -dx11`), a winetricks verb, another Proton build, \
or a file to fix.
**Sources:** the links you actually used.
Do not invent fixes; if the evidence is thin, say so.

How this launcher works (write your steps in terms of these controls, not generic Wine commands):
- "Launch options" field, saved per game, Steam style: `KEY=value ... %command% -game -args`. Env vars set \
there apply to this game only. To keep an existing override, repeat it in the same string.
- "Runtime" dropdown: the Proton builds installed on this PC, or System Wine.
- "Prefix" dropdown: the shared prefix, or a separate prefix just for this game. Use this to give a game its \
own prefix. Do not tell the user to set WINEPREFIX or STEAM_COMPAT_DATA_PATH by hand.
- Checkboxes: Japanese locale, Proton log, Gamescope, Disable NVAPI. A VR tab sets VR modes per game.
- Diagnose re-reads the logs after each launch, so "launch again and check the log" is easy.
Rules: prefer per-game changes. Do not suggest system-wide changes that affect other games or programs \
(global env vars, shell profiles, files under ~/.config such as openvr/openvrpaths.vrpath, system packages, \
deleting shared prefixes) unless every per-game option failed, and then mark it clearly as system-wide \
with how to undo it. The user's PC may differ from common guides; use only the facts given below.

{context}

Diagnosis from the logs:
{report}
"""

if WINDOWS:
    AI_PROMPT = """A Windows game fails to start or crashes on Windows when started from a custom launcher (not \
Steam). Search the web (PCGamingWiki, GitHub issues, Reddit, Steam discussions, forums) for these errors and this \
game, then answer.

Answer in this format, short, in Markdown:
**Most likely cause:** one or two sentences, and say how sure you are.
**Try in this order:** numbered steps. For each give the exact thing to change: a launch-options string in Steam \
style (e.g. `%command% -dx11`), a runtime from Microsoft to install, a compatibility setting, or a file to fix.
**Sources:** the links you actually used.
Do not invent fixes; if the evidence is thin, say so.

How this launcher works (write your steps in terms of these controls):
- "Launch options" field, saved per game, Steam style: `KEY=value ... %command% -game -args`.
- A "Japanese locale" checkbox, which starts the game through Locale Emulator. A VR choice per game.
- Saves & tools > Install runtimes: Microsoft's pages for Visual C++, DirectX 9 and .NET, and the RPG Maker RTPs.
- Diagnose re-reads the logs after each launch, so "launch again and check the log" is easy.
Rules: prefer changes to this game only. Never suggest turning off antivirus or User Account Control, downloading \
single DLL files, or editing the registry. Use only the facts given below.

{context}

Diagnosis from the logs:
{report}
"""

ANSI_RX = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

TITLE_VERSION = 2       # bump to look titles up again (2: DLsite page titles, AI for romaji)
STORE_SOURCES = ("Steam", "GOG", "Epic", "F95zone", "itch.io", "Lutris")   # titles already English


def visible_site_tags(entry):
    """Site tags, without the adult sites' tags while those sites are switched off."""
    return {source: tags for source, tags in (entry.get("site_tags") or {}).items()
            if covers.allowed(source)}
AI_TITLE_PROMPT = """Give the best {language} title for each of these Japanese games. Each item has \
the Japanese title (DLsite may hide words with ○) and titles from other sites in Latin letters, \
which may be romaji or an English title. If one of those is already a title in {language}, use it \
(fix only its capitalization). Otherwise translate the meaning into a natural {language} title; romaji \
must be translated, not kept. Keep character names and made-up words. Do not search the web. \
Reply ONLY with one JSON object mapping each item's "id" to its {language} title.
"""


def _ai_json(opencode, model, run_title, prompt, items, timeout):
    """Run one `opencode run` that answers with a JSON object keyed by the items' ids. Raises on failure."""
    folder = prepare_ai_dir(webfetch=False)   # titles need no page reads: less for a prompt injection to use
    prompt += json.dumps(items, ensure_ascii=False, indent=0)
    try:
        proc = subprocess.run([opencode, "run", *ocsetup.run_flags(opencode), "--title", run_title,
                               "-m", model, prompt], cwd=str(folder), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                              env=ai_env(), **win.no_window())
    except subprocess.TimeoutExpired:          # its own message holds the whole command, titles included
        raise RuntimeError(tr("no answer after {timeout} s").format(timeout=timeout)) from None
    out = ANSI_RX.sub("", proc.stdout)
    match = re.search(r"\{.*\}", out, re.S)
    if not match:
        raise RuntimeError((out.strip().splitlines() or [tr("no answer")])[-1][:200])
    ids = {str(t["id"]) for t in items}
    return {str(k): v for k, v in json.loads(match.group(0)).items() if str(k) in ids}


def ai_translate_titles(opencode, model, titles, timeout=300):
    """[{"id", "japanese", "site_titles"}] -> {id: english}."""
    language = i18n.LANGUAGES.get(covers.LANGUAGE, ("", "English", ""))[1]
    prompt = AI_TITLE_PROMPT.replace("{language}", language)
    data = _ai_json(opencode, model, "translate titles", prompt, titles, timeout)
    return {k: v.strip() for k, v in data.items() if isinstance(v, str) and v.strip()}


AI_WORDS_PROMPT = """These are PC games in a library search box. For each one, list up to 10 short extra \
words someone might type to find it: nicknames, abbreviations, the series name, and genre or theme words \
("farming", "dungeon crawler"). Only for what you know or can tell from the title; an empty list is fine. \
Do not repeat the title. Do not search the web. Reply ONLY with one JSON object mapping each item's "id" \
to a list of strings.
"""


def ai_search_words(opencode, model, titles, timeout=300):
    """[{"id", "titles"}] -> {id: [search words]}."""
    out = {}
    for key, words in _ai_json(opencode, model, "search words", AI_WORDS_PROMPT, titles, timeout).items():
        if isinstance(words, list):
            clean = (w.strip() for w in words if isinstance(w, str))
            out[key] = list(dict.fromkeys(w for w in clean if 0 < len(w) <= 40))[:10]
    return out


NSFW_HELP = (tr("Covers, names and tags come from Steam, GOG, Epic Games, itch.io, Lutris and VNDB "
                "(safe-for-work images only). Adult sites add DLsite, F95zone, Ryuugames, Otomi Games "
                "and Kimochi: they know most Japanese doujin and 18+ games (RJ codes), but show adult "
                "covers and tags."))


# ----------------------------------------------------------
# Reviews, tags, play time, prefix helpers
# ----------------------------------------------------------

def game_tags(entry):
    """User tags + visible site tags, de-duplicated (case-insensitive), in order."""
    seen, out = set(), []
    for t in list(entry.get("tags", [])) + [t for ts in visible_site_tags(entry).values() for t in ts]:
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def date_text(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d") if timestamp else ""


def review_rows(entries):
    rows = []
    for e in entries:
        rows.append({
            "name": e["name"], "rating": int(e.get("rating") or 0), "notes": (e.get("notes") or "").strip(),
            "engine": e.get("engine", ""), "play_time": duration_text(e.get("play_seconds") or 0, say=str),     # files stay English
            "play_seconds": int(e.get("play_seconds") or 0), "sessions": int(e.get("play_count") or 0),
            "first_played": date_text(e.get("first_played")), "last_played": date_text(e.get("last_played")),
            "tags": e.get("tags", []), "path": e["path"],
        })
    rows.sort(key=lambda r: (-r["rating"], r["name"].lower()))
    return rows


_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_text(value):
    """Text XML 1.0 allows (notes pasted from a terminal can hold ANSI escape codes)."""
    return _XML_BAD.sub("", str(value))


def export_reviews(path, entries, title="Game reviews"):
    """Write the games with their reviews and ratings; the format follows the file extension (.md .txt .json .csv .xml .html)."""
    rows = review_rows(entries)
    ext = Path(path).suffix.lower()
    stars = lambda n: "★" * n + "☆" * (5 - n)          # noqa: E731
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if ext == ".json":
        text = json.dumps({"exported": stamp, "games": rows}, indent=2, ensure_ascii=False)
    elif ext == ".csv":
        import io
        buf = io.StringIO()
        fields = ["name", "rating", "notes", "engine", "play_time", "sessions", "first_played", "last_played",
                  "tags", "path"]
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "tags": ", ".join(r["tags"])})
        text = buf.getvalue()
    elif ext == ".xml":
        root = ET.Element("reviews", exported=stamp)
        for r in rows:
            g = ET.SubElement(root, "game", rating=str(r["rating"]))
            for key in ("name", "notes", "engine", "play_time", "sessions", "first_played", "last_played", "path"):
                ET.SubElement(g, key).text = xml_text(r[key])
            tags = ET.SubElement(g, "tags")
            for t in r["tags"]:
                ET.SubElement(tags, "tag").text = xml_text(t)
        ET.indent(root)
        text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    elif ext in (".html", ".htm"):
        parts = [f"<!doctype html><meta charset='utf-8'><title>{title}</title>"
                 f"<style>body{{font-family:sans-serif;max-width:760px;margin:2em auto;padding:0 1em}}"
                 f".s{{color:#c98a00}}.m{{color:#777;font-size:.9em}}</style><h1>{title}</h1>"
                 f"<p class=m>{len(rows)} game{'s' * (len(rows) != 1)} · exported {stamp}</p>"]
        for r in rows:
            notes = html_escape(r["notes"]).replace("\n", "<br>")
            parts.append(f"<h2>{html_escape(r['name'])} <span class=s>{stars(r['rating']) if r['rating'] else ''}</span></h2>"
                         f"<p class=m>{html_escape(r['engine'])} · {r['play_time']} · {r['sessions']} session{'s' * (r['sessions'] != 1)}"
                         f"{' · last ' + r['last_played'] if r['last_played'] else ''}</p><p>{notes}</p>")
        text = "\n".join(parts)
    elif ext == ".txt":
        lines = [f"{title} — {len(rows)} games — exported {stamp}", ""]
        for r in rows:
            unrated = "(no rating)"
            lines.append(f"{r['name']}  {stars(r['rating']) if r['rating'] else unrated}")
            lines.append(f"  {r['engine']} · {r['play_time']} · {r['sessions']} session{'s' * (r['sessions'] != 1)}"
                         + (" · last played {last_played}".format(last_played=r['last_played']) if r["last_played"] else ""))
            for line in (r["notes"] or "").splitlines():
                lines.append("  " + line)
            lines.append("")
        text = "\n".join(lines)
    else:                                                  # Markdown (default)
        lines = [f"# {title}", "", f"{len(rows)} game{'s' * (len(rows) != 1)} · exported {stamp}", ""]
        for r in rows:
            lines.append(f"## {r['name']}" + (f"  {stars(r['rating'])}" if r["rating"] else ""))
            meta = [r["engine"], r["play_time"], f"{r['sessions']} session{'s' * (r['sessions'] != 1)}"]
            if r["last_played"]:
                meta.append("last played {last_played}".format(last_played=r['last_played']))
            if r["tags"]:
                meta.append(" ".join("#" + t for t in r["tags"]))
            lines += [f"*{' · '.join(m for m in meta if m)}*", ""]
            if r["notes"]:
                lines += [r["notes"], ""]
        text = "\n".join(lines)
    Path(path).write_text(text, encoding="utf-8")
    return len(rows)


# RPG Maker Run Time Packages (official English downloads, rpgmakerweb.com/run-time-package)
RTP_DOWNLOADS = {
    "vxace": ("RPG Maker VX Ace RTP", "https://assets.rpgmakerweb.com/RPGVXAce_RTP.zip"),
    "vx": ("RPG Maker VX RTP", "https://assets.rpgmakerweb.com/vx_rtp102e.zip"),
    "xp": ("RPG Maker XP RTP", "https://assets.rpgmakerweb.com/xp_rtp104e.exe"),
    "2003": ("RPG Maker 2003 RTP", "https://assets.rpgmakerweb.com/rpg2003_rtp_installer.zip"),
    "2000": ("RPG Maker 2000 RTP", "https://assets.rpgmakerweb.com/rpg2000_rtp_installer.exe"),
}
# (size, SHA-256) of the official files, checked 2026-11-11. A changed file on the server is refused.
RTP_CHECKSUMS = {
    "vxace": (194690591, "7e93d0ead93a686218b7c671bf099ef42f09f536083bd0b2f0fa6423a39fc19b"),
    "vx": (36797892, "8c82c02c876391d9585934454a629748d71b421c4957ada1dff8dc4b013ce403"),
    "xp": (22994937, "b3bd20ad7f413b40ac233aafd2e061de1dc429c2eadb59d0b3157ba3c47f16b2"),
    "2003": (13268108, "ddd519b50a22a2a95beeb831d29f7d7d92ae6263f953491163b446b808b66863"),
    "2000": (10609639, "ec82b92da65ca6fdb2d3df25dfbcd7f2bb716e4fe63a079e8e5e396e91fa5e29"),
}
RTP_FOR_ENGINE = {"RPG Maker VX Ace": ["vxace"], "RPG Maker VX": ["vx"], "RPG Maker XP": ["xp"],
                  "RPG Maker 2000/2003": ["2000", "2003"]}
RTP_CACHE = CACHE_DIR / "rtp"
WINETRICKS_SETS = {
    "vc_new": ("Visual C++ 2015–2022", ["vcrun2022"]),
    "vc_old": ("Visual C++ 2005–2013", ["vcrun2005", "vcrun2008", "vcrun2010", "vcrun2012", "vcrun2013"]),
    "jpfonts": (QT_TR_NOOP("Japanese / CJK fonts"), ["cjkfonts"]),
}


# Windows: Microsoft's own pages for what old and new games ask for
RUNTIME_PAGES = (("Visual C++ 2005–2022", "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"),
                 ("DirectX 9 (d3dx9, xinput, xaudio)", "https://www.microsoft.com/download/details.aspx?id=8109"),
                 (".NET Framework 3.5 / 4.8", "https://dotnet.microsoft.com/download/dotnet-framework"))


def download_rtp(key):
    """Download (cached, size + SHA-256 checked) and unpack one RTP; returns the installer .exe path.
    Runs in a worker thread."""
    name, url = RTP_DOWNLOADS[key]
    size, sha = RTP_CHECKSUMS.get(key, (None, None))
    RTP_CACHE.mkdir(parents=True, exist_ok=True)
    file = core.download_checked(url, RTP_CACHE / url.rsplit("/", 1)[1], sha256=sha, size=size)
    if file.suffix.lower() == ".exe":
        return file
    try:
        target = core.extract_once(file, RTP_CACHE / key)
    except zipfile.BadZipFile:
        file.unlink(missing_ok=True)
        raise RuntimeError(tr("{name} is damaged; it was deleted, try again").format(name=file.name))
    exes = [p for p in target.rglob("*") if p.suffix.lower() == ".exe"]
    setup = [p for p in exes if p.stem.lower() == "setup"] or exes
    if not setup:
        raise RuntimeError(tr("No installer found in {name}").format(name=file.name))
    return sorted(setup, key=lambda p: len(p.parts))[0]


# Processes that are not the game itself (Wine services, Proton/runtime wrappers).
NOT_THE_GAME = {
    "wineserver", "services.exe", "winedevice.exe", "plugplay.exe", "svchost.exe", "rpcss.exe",
    "explorer.exe", "conhost.exe", "tabtip.exe", "winedbg", "winedbg.exe", "start.exe", "rundll32.exe",
    "steam.exe", "python3", "python", "reaper", "bwrap", "srt-bwrap", "pv-adverb", "pressure-vessel",
    "pressure-vessel-", "steam-runtime-l", "umu-run", "sh", "bash", "gamescope", "wine", "wine64",
    "wine-preloader", "wine64-preloade", "xalia.exe", "tasklist.exe", "cmd.exe",
    "lsass.exe", "wineboot.exe", "winemenubuilder", "winemenubuilder.exe", "rundll32", "iexplore.exe",
    "gamescopereaper", "gamescope-wl", "gamescope_xway", "Xwayland", "winetricks",
}
