"""Game engine detection from the files next to a Windows game exe.

detect(exe) -> {"engine": str, "known": bool, "notes": [str]}
Only file-layout signatures that are reliable are used; anything else is
reported as "Unknown engine" with the notable DLLs found as a hint.
"""

import struct
from pathlib import Path


def architecture(exe):
    try:
        with open(exe, "rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            f.seek(int.from_bytes(f.read(4), "little"))
            if f.read(4) != b"PE\0\0":
                return None
            machine = int.from_bytes(f.read(2), "little")
    except OSError:
        return None
    return {0x014C: "x86", 0x8664: "x64"}.get(machine)


def _asar_has(asar, needle):
    """Electron app.asar starts with a JSON file index; look for a path in it."""
    try:
        with open(asar, "rb") as f:
            head = f.read(16)
            size = struct.unpack("<I", head[12:16])[0]
            if size > 50_000_000:
                return False
            return needle in f.read(size)
    except (OSError, struct.error):
        return False


def _tail(path, n=4):
    try:
        with open(path, "rb") as f:
            f.seek(-n, 2)
            return f.read(n)
    except OSError:
        return b""


def _godot_pck(folder):
    """A Godot data pack (starts with GDPC) next to the exe; Wwise sound banks are .pck too."""
    try:
        for f in Path(folder).iterdir():
            if f.suffix.lower() == ".pck" and f.is_file():
                with open(f, "rb") as handle:
                    if handle.read(4) == b"GDPC":
                        return True
    except OSError:
        pass
    return False


def _exe_contains(exe, needles, limit=40_000_000):
    try:
        if exe.stat().st_size > limit:
            return None
        data = exe.read_bytes()
    except OSError:
        return None
    for needle, label in needles:
        if needle in data:
            return label
    return None


NOTABLE_DLLS = {
    "sdl2.dll": "SDL2", "sdl.dll": "SDL", "openal32.dll": "OpenAL",
    "d3dx9_43.dll": "Direct3D 9", "qt5core.dll": "Qt5", "qt6core.dll": "Qt6",
    "lua51.dll": "Lua", "lua5.1.dll": "Lua", "python3.dll": "Python",
    "fmod.dll": "FMOD", "fmodex.dll": "FMOD", "bass.dll": "BASS audio",
    "dxlib.dll": "DXLib", "hsp3.dll": "HSP", "libcocos2d.dll": "cocos2d-x",
    "steam_api.dll": "Steam API", "steam_api64.dll": "Steam API",
}


def detect(exe):
    exe = Path(exe)
    root = exe.parent
    try:
        entries = {p.name.lower(): p for p in root.iterdir()}
    except OSError:
        return {"engine": "Unknown engine", "known": False, "notes": []}
    names = set(entries)
    suffixes = {Path(n).suffix for n in names}

    def has(*items):
        return any(i in names for i in items)

    def sub(*parts):
        return (root.joinpath(*parts)).exists()

    notes = []
    if has("mtool_game.exe", "injectpath"):
        notes.append("MTool files")

    engine = None

    # --- Unity ---
    data_dirs = [p for n, p in entries.items() if n.endswith("_data") and p.is_dir()]
    if has("unityplayer.dll") or any((d / "globalgamemanagers").exists()
                                     or (d / "Managed").is_dir() for d in data_dirs):
        il2cpp = has("gameassembly.dll") or any((d / "il2cpp_data").is_dir() for d in data_dirs)
        engine = "Unity IL2CPP" if il2cpp else "Unity Mono"
        if sub("BepInEx"):
            notes.append("BepInEx")
            plugins = root / "BepInEx" / "plugins"
            if any(plugins.glob("XUnity*")) or any(plugins.glob("*/XUnity*")):
                notes.append("XUnity")

    # --- Unreal ---
    elif sub("Engine") and (any(n.startswith("manifest_") for n in names)
                            or any(root.glob("*/Binaries/Win64"))):
        engine = "Unreal Engine"
    elif exe.stem.lower().endswith("-win64-shipping"):
        engine = "Unreal Engine"

    # --- RPG Maker family ---
    elif sub("js", "rmmz_core.js") or sub("www", "js", "rmmz_core.js"):
        engine = "RPG Maker MZ"
    elif sub("www", "js", "rpg_core.js") or sub("js", "rpg_core.js"):
        engine = "RPG Maker MV"
    elif ".rgss3a" in suffixes or any(root.glob("Data/*.rvdata2")):
        engine = "RPG Maker VX Ace"
    elif ".rgss2a" in suffixes or any(root.glob("Data/*.rvdata")):
        engine = "RPG Maker VX"
    elif ".rgssad" in suffixes or any(root.glob("Data/*.rxdata")):
        engine = "RPG Maker XP"
    elif has("rpg_rt.exe", "rpg_rt.ldb", "rpg_rt.lmt"):
        engine = "RPG Maker 2000/2003"

    # --- Wolf RPG ---
    elif has("data.wolf", "gurugurusmf4.dll") \
            or sub("Data", "BasicData") or any(root.glob("Data/*.wolf")):
        engine = "Wolf RPG Editor" + (" Pro" if "pro" in exe.stem.lower() else "")

    # --- TyranoBuilder / TyranoScript ---
    elif sub("tyrano") or sub("resources", "app", "tyrano") \
            or (sub("resources", "app.asar") and _asar_has(root / "resources" / "app.asar", b"tyrano")):
        engine = "TyranoScript / TyranoBuilder"

    # --- Visual novel engines ---
    elif ".xp3" in suffixes:
        engine = "KiriKiri (krkr2/krkrZ)"
    elif sub("renpy") or (sub("game") and any(root.glob("lib/py*"))):
        engine = "Ren'Py"
    elif has("scene.pck") and has("gameexe.dat"):
        engine = "SiglusEngine"
    elif has("seen.txt") and has("gameexe.ini"):
        engine = "RealLive"
    elif has("nscript.dat") or ".nsa" in suffixes or ".ns2" in suffixes:
        engine = "NScripter"
    elif ".pfs" in suffixes:
        engine = "Artemis"
    elif ".ypf" in suffixes:
        engine = "YU-RIS"
    elif has("sysprg.arc", "bgi.gdb"):
        engine = "BGI / Ethornell"
    elif ".int" in suffixes and has("cs2.conf", "cs2.exe"):
        engine = "CatSystem2"

    # --- Other makers / engines ---
    elif has("data.dts") and has("runtime.rts"):
        engine = "SRPG Studio"
    elif has("libcocos2d.dll") and any(n.startswith("mozjs") for n in names):
        engine = "Pixel Game Maker MV"
    elif has("data.win"):
        engine = "GameMaker"
    elif _godot_pck(root) or has("godot_thirdparty_copyright.txt") or _tail(exe) == b"GDPC":
        engine = "Godot"   # .pck next to the exe, or embedded (exe ends with GDPC)
    elif has("bakinplayer.exe") or sub("data", "bakinplayer.exe"):
        engine = "RPG Developer Bakin"
    elif sub("www", "c2runtime.js") or sub("c2runtime.js"):
        engine = "Construct 2"
    elif sub("www", "c3runtime.js") or sub("c3runtime.js") or sub("scripts", "c3runtime.js"):
        engine = "Construct 3"
    elif has("love.dll"):
        engine = "LÖVE"
    elif has("monogame.framework.dll"):
        engine = "MonoGame"
    elif has("fna.dll"):
        engine = "FNA"
    elif any(n.startswith("microsoft.xna") for n in names):
        engine = "XNA"
    elif has("nw.dll", "package.nw"):
        engine = "NW.js (HTML5)"
    elif sub("resources", "app.asar"):
        engine = "Electron (HTML5)"

    # --- Last resort: strings inside the exe ---
    if engine is None:
        engine = _exe_contains(exe, [
            (b"TVP(KIRIKIRI)", "KiriKiri (krkr2/krkrZ)"),
            (b"GDPC", "Godot"),
            (b"RGSS3", "RPG Maker VX Ace"),
            (b"Ren'Py", "Ren'Py"),
            (b"WOLF RPG", "Wolf RPG Editor"),
            (b"mscoree.dll", ".NET game"),
        ])

    known = engine is not None
    if not known:
        hints = sorted({label for n, label in NOTABLE_DLLS.items() if n in names})
        engine = "Unknown engine" + (f" ({', '.join(hints)})" if hints else "")

    arch = architecture(exe)
    if arch:
        notes.insert(0, arch)
    return {"engine": engine, "known": known, "notes": notes}


def label(info):
    return " · ".join([info["engine"]] + info["notes"])


if __name__ == "__main__":
    import sys
    for arg in sys.argv[1:]:
        print(f"{label(detect(arg)):55}  {arg}")
