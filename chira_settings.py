"""Where things are: the launcher's folders and optional tools, from the user's settings file.

Nothing personal is hard-coded: a new user gets folders under the launcher's own data folder, and the
optional features (OpenVR / OpenXR runtimes for the VR tab) stay hidden
until they are set or found. Values are read live (`P.shared_prefix`), so Settings can change them without
a restart. No Qt here.
"""
import json
import os
import shutil
import time
import uuid
from pathlib import Path

from chira_platform import WINDOWS

APP_ID = "chira"                  # folder names under ~/.config, ~/.local/share, ~/.cache; desktop file chira.desktop
APP_NAME = "Chira Launcher"
APP_VERSION = "0.5.2"
OLD_IDS = ()   # earlier folder ids, newest first, moved to APP_ID once at start-up (none since the public release)
HOME = Path.home()


def app_dirs(app_id):
    if WINDOWS:          # settings roam with the user; covers, downloads and logs stay on this PC
        roaming = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
        return {"config": roaming / app_id, "data": local / app_id, "cache": local / app_id / "cache"}
    return {"config": HOME / ".config" / app_id, "data": HOME / ".local" / "share" / app_id,
            "cache": HOME / ".cache" / app_id}


_DIRS = app_dirs(APP_ID)
CONFIG_DIR, DATA_DIR, CACHE_DIR = _DIRS["config"], _DIRS["data"], _DIRS["cache"]
SETTINGS_FILE = CONFIG_DIR / "settings-v2.json"


def _lock_held(config_dir):
    """True when a running launcher still holds the lock in config_dir (QLockFile: pid on the first line)."""
    try:
        pid = int((config_dir / "launcher.lock").read_text(encoding="utf-8").split()[0])
        if WINDOWS:                 # there os.kill(pid, 0) would end the program
            import chira_win
            return pid in chira_win.processes()
        os.kill(pid, 0)
        return pid != os.getpid()
    except (OSError, ValueError, IndexError):
        return False


def migrate_folders(old_ids=OLD_IDS, new_id=APP_ID):
    """Move the folders of an older app id to the current one, once (only while the new config folder doesn't
    exist yet). A rename is instant and keeps the 1 GB of launch logs out of a copy. Paths inside the JSON files
    that pointed into the old folders are rewritten. Returns the moved old id, or None."""
    new = app_dirs(new_id)
    if new["config"].exists():
        return None
    for old_id in old_ids:
        old = app_dirs(old_id)
        if not old["config"].is_dir() or _lock_held(old["config"]):
            continue
        for kind in ("data", "cache", "config"):         # config last: its existence marks "done"
            if old[kind].exists() and not new[kind].exists():
                new[kind].parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old[kind]), str(new[kind]))
        for file in new["config"].glob("*.json"):
            text = file.read_text(encoding="utf-8")
            fixed = text
            for kind in ("config", "data", "cache"):
                fixed = fixed.replace(json.dumps(str(old[kind]))[1:-1], json.dumps(str(new[kind]))[1:-1])
            if fixed != text:
                file.write_text(fixed, encoding="utf-8")
        (new["config"] / "launcher.lock").unlink(missing_ok=True)
        return old_id
    return None

DEFAULTS = {
    "games_dirs": [],                                     # folders with games (scan, library groups)
    "shared_prefix": str(DATA_DIR / "prefixes" / "shared"),
    "prefix_dir": str(DATA_DIR / "prefixes"),             # per-game and named prefixes live here
    "unity_tools_dir": str(DATA_DIR / "unity-tools"),     # BepInEx / XUnity packages
    "openvr_runtime": "",          # VR tab "OpenVR game" mode: an OpenVR runtime folder (xrizer, OpenComposite)
    "openxr_runtime_json": "",     # VR tab "OpenXR game" modes: an OpenXR runtime .json (e.g. a WiVRn build)
    "locale_emulator": "",         # Windows: LEProc.exe of Locale Emulator, for the Japanese locale checkbox
    "setup_done": False,           # the first-run wizard has run
}


def replace_file(tmp, path):
    """os.replace; on Windows tried again for a moment while a virus scanner or the search index holds the file."""
    for wait in (0.05, 0.1, 0.2, 0.4) if WINDOWS else ():
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, path)


def _write(path, text):
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:6]}")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class Settings:
    """The settings file as attributes; paths come back as Path objects (None when unset)."""

    def __init__(self):
        self.data = dict(DEFAULTS)
        self.recovered, self.unreadable = set(), set()          # damaged files: read from the .bak, or not at all
        self.load()

    def load(self, path=None):
        path = Path(path or SETTINGS_FILE)
        copy = path.with_name(path.name + ".bak")               # always the last settings that were saved
        raw = self._read(path)
        if raw is not None:
            if not copy.exists():                               # settings from before 0.5.1
                try:
                    _write(copy, path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pass
        elif path.exists():
            raw = self._read(copy)
            (self.unreadable if raw is None else self.recovered).add(str(path))
        raw = raw or {}
        self.data = dict(DEFAULTS)
        for key, default in DEFAULTS.items():
            if key in raw and isinstance(raw[key], type(default)):
                self.data[key] = raw[key]
        self.data["games_dirs"] = [d for d in self.data["games_dirs"] if isinstance(d, str) and d]
        return self

    @staticmethod
    def _read(path):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return raw if isinstance(raw, dict) else None

    def save(self, path=None):
        """False for a file that could not be read this run: it is left as it is (the user was told at the start)."""
        path = Path(path or SETTINGS_FILE)
        if str(path) in self.unreadable:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.data, indent=2, ensure_ascii=False)
        _write(path, text)
        try:
            _write(path.with_name(path.name + ".bak"), text)
        except OSError:                                 # the settings themselves are saved
            pass
        return True

    def set(self, **values):
        for key, value in values.items():
            if key not in DEFAULTS:
                raise KeyError(key)
            self.data[key] = value

    @staticmethod
    def _path(text):
        return Path(os.path.expanduser(text)) if text else None

    # --- folders ---
    @property
    def games_dirs(self):
        return [Path(os.path.expanduser(d)) for d in self.data["games_dirs"]]

    @property
    def games_root(self):
        """Where file dialogs start: the first games folder, else ~/Games, else home."""
        for d in self.games_dirs:
            if d.is_dir():
                return d
        return HOME / "Games" if (HOME / "Games").is_dir() else HOME

    @property
    def shared_prefix(self):
        return self._path(self.data["shared_prefix"])

    @property
    def prefix_dir(self):
        return self._path(self.data["prefix_dir"])

    @property
    def unity_tools_dir(self):
        return self._path(self.data["unity_tools_dir"])

    # --- optional tools ---
    @property
    def openvr_runtime(self):
        p = self._path(self.data["openvr_runtime"])
        return p if p and p.is_dir() else None

    @property
    def openxr_runtime_json(self):
        p = self._path(self.data["openxr_runtime_json"])
        return p if p and p.is_file() else None

    @property
    def locale_emulator(self):
        p = self._path(self.data["locale_emulator"])
        return p if p and p.is_file() else None


def _use_old_folders():
    """Moving failed or the old launcher is running: work in the old folders this time (the single-instance
    lock then says "already running"), so nothing starts empty; the move is tried again next start."""
    global CONFIG_DIR, DATA_DIR, CACHE_DIR, SETTINGS_FILE
    if _DIRS["config"].exists():
        return
    for old_id in OLD_IDS:
        old = app_dirs(old_id)
        if old["config"].is_dir():       # per folder: one that was already moved is used where it is now
            CONFIG_DIR = old["config"]
            DATA_DIR = _DIRS["data"] if _DIRS["data"].exists() and not old["data"].exists() else old["data"]
            CACHE_DIR = _DIRS["cache"] if _DIRS["cache"].exists() and not old["cache"].exists() else old["cache"]
            SETTINGS_FILE = CONFIG_DIR / "settings-v2.json"
            return


try:
    MIGRATED_FROM = migrate_folders()      # before anything reads the folders
except OSError as error:
    MIGRATED_FROM = None
    print(f"Could not move the old settings folders: {error}")
_use_old_folders()
P = Settings()
