"""Set MTool's "last game" to a game, so MTool patches and starts it itself.

MTool (the Windows translation tool) patches a game folder itself when you press Start Game or
"re-Launch Last Game". The patch files are built per game by MTool, so they are not copied here. What this
module does is what dragging the exe into MTool does before that: it writes the game's launch recipe into
MTool's own game library (`gameLib/<md5 of the lower-case Windows path>.gljson`) and makes it the last
launched game (`lastPath`, `lastLaunchKey`, `lastLaunchLibConfig` in `fakeLocalStorage.json`). One click on
"re-Launch Last Game" in MTool then patches and starts the game. Checked with MTool 2026-11 on a Wolf RPG
game: the folder got its injectPath, winmm.dll, version.dll and MTool_Game.exe and MTool reported
"Translate Loaded".

No Qt here. MTool must be closed while this runs: it keeps its settings in memory and writes them on exit.
"""
import copy
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

# (engine label start, architecture) -> (hook DLL in MTool's loaders folder, is 64-bit). Only combinations
# seen in a real MTool game library; anything else is left to MTool's own window.
HOOKS = [
    ("RPG Maker MV", "x64", "mzHook.dll"),
    ("RPG Maker MV", "x86", "mzHook32.dll"),
    ("RPG Maker MZ", "x64", "mzHook.dll"),
    ("RPG Maker MZ", "x86", "mzHook32.dll"),
    ("Wolf RPG Editor", "x86", "wolfHook3.dll"),
    ("Ren'Py", "x64", "PythonHook64.dll"),
    ("Pixel Game Maker MV", "x86", "AgtkHook.dll"),
    ("KiriKiri (krkr2/krkrZ)", "x86", "krkr2Hook.dll"),
]

DEFAULT_ENTRY = {
    "injectAtOEP": True, "makeLaunchBat": True, "noGameBat": False, "lazyInject": False,
    "injectOnTheFly": False, "waitExternalInject": False, "packageRelease": False, "selfNWStart": False,
    "largeAddressAware": False, "argAppend": "", "forceStartGameOnly": False, "relaunchVia": None,
    "constArgs": {"gameExe": "", "dllPath": "", "is64Bit": False, "needEnglishPath": False,
                  "needEnglishExe": False, "engPathRegxp": None, "envAppend": {}},
    "libConf": {"path": "", "libConfKey": "", "added": "0", "lastLaunchInLib": "0", "engine": "",
                "title": "", "titleTrs": "", "titleUser": "", "icon": "", "pic": "", "comment": ""},
}


def hook_for(engine, arch):
    """The loaders\\<dll> MTool uses for this engine and architecture, or None."""
    for label, machine, dll in HOOKS:
        if (engine or "").startswith(label) and arch == machine:
            return dll
    return None


def windows_path(path):
    return "Z:" + str(path).replace("/", "\\")


def lib_key(win_path):
    """MTool's key for a game: md5 of its lower-case Windows path (also the .gljson file name)."""
    return hashlib.md5(win_path.lower().encode("utf-8")).hexdigest()


def is_patched(game_dir):
    """MTool writes injectPath into a game folder when it patches it."""
    return (Path(game_dir) / "injectPath").is_file()


def is_tool_dir(tool_dir):
    tool_dir = Path(tool_dir)
    return (tool_dir / "gameLib").is_dir() and (tool_dir / "loaders").is_dir()


def _read_entry(path):
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return entry if isinstance(entry, dict) else None


def _template(tool_dir, dll_path):
    """The built-in default plus the fields it doesn't know, taken from an entry MTool itself wrote for the
    same hook (newer MTool versions). The other game's own settings are not copied."""
    template = copy.deepcopy(DEFAULT_ENTRY)
    for f in sorted((Path(tool_dir) / "gameLib").glob("*.gljson")):
        sample = _read_entry(f)
        if sample and (sample.get("constArgs") or {}).get("dllPath") == dll_path:
            parts = [(sample, template)] + [(sample.get(k) or {}, template[k]) for k in ("constArgs", "libConf")]
            for part, into in parts:
                for field, value in part.items():
                    into.setdefault(field, value)
            break
    return template


def build_entry(tool_dir, exe, hook, is64, title, now_ms=None):
    """(key, entry) for the game at exe. An entry this game already has keeps its settings and names."""
    win = windows_path(exe)
    dll_path = "loaders\\" + hook
    now = str(now_ms if now_ms is not None else int(time.time() * 1000))
    key = lib_key(win)
    entry = _read_entry(Path(tool_dir) / "gameLib" / f"{key}.gljson")
    new = entry is None or not all(isinstance(entry.get(k, {}), dict) for k in ("constArgs", "libConf"))
    if new:
        entry = _template(tool_dir, dll_path)
    entry.setdefault("constArgs", {}).update(gameExe=win, dllPath=dll_path, is64Bit=bool(is64))
    conf = entry.setdefault("libConf", {})
    if new:
        conf.update(added=now, title=title, titleTrs="", titleUser="", pic="", icon="")
    conf.update(path=win, libConfKey=key, lastLaunchInLib=now)
    return key, entry


def _write_json(path, data):
    tmp = Path(str(path) + ".chira-tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def register_game(tool_dir, exe, hook, is64, title):
    """Write the library entry and make it MTool's last game. Returns the key.
    Raises OSError / ValueError when MTool's files can't be read or written."""
    tool_dir = Path(tool_dir)
    if not is_tool_dir(tool_dir):
        raise ValueError(f"{tool_dir} does not look like MTool's folder (no gameLib and loaders)")
    if not (tool_dir / "loaders" / hook).is_file():
        raise ValueError(f"MTool has no loaders/{hook}")
    key, entry = build_entry(tool_dir, exe, hook, is64, title)
    storage = tool_dir / "fakeLocalStorage.json"
    data = json.loads(storage.read_text(encoding="utf-8")) if storage.is_file() else {}
    if storage.is_file() and not (tool_dir / "fakeLocalStorage.json.chira-bak").exists():
        shutil.copy2(storage, tool_dir / "fakeLocalStorage.json.chira-bak")      # once: the user's own settings
    _write_json(tool_dir / "gameLib" / f"{key}.gljson", entry)
    data.update(lastPath=entry["libConf"]["path"], lastLaunchKey=key,
                lastLaunchLibConfig=json.dumps(entry, ensure_ascii=False))
    _write_json(storage, data)
    return key
