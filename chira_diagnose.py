"""Why didn't a game start / why did it crash?

Collects the logs one launch produced (launcher log, Proton log, engine logs
inside the game folder or the prefix), matches them against a table of known
problems and pulls out the error lines worth searching the web for.

Runnable on its own:  python3 chira_diagnose.py <game.exe> <prefix-dir> [engine]
"""

import os
import functools
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import chira_win as win
import chira_windiag as windiag
from chira_i18n import QT_TR_NOOP  # noqa: E402
from chira_platform import WINDOWS
from chira_settings import APP_ID, CACHE_DIR, DATA_DIR, P  # noqa: E402,F401

HOME = Path.home()
LOG_DIR = CACHE_DIR / "logs"

HEAD_BYTES = 1_000_000
TAIL_BYTES = 16_000_000

# ----------------------------------------------------------
# Known problems: (regex, title, advice, certainty)
# certainty: "known" = this line reliably means this; "possible" = a common cause.
# Extend this table whenever a launch problem gets solved.
# ----------------------------------------------------------

DLL_ADVICE = [
    (r"d3dx9_\d+|d3dx10_\d+|d3dx11_\d+", QT_TR_NOOP("winetricks d3dx9 (or d3dx10 / d3dx11_43) into this prefix.")),
    (r"d3dcompiler_\d+", QT_TR_NOOP("winetricks d3dcompiler_47 (and d3dcompiler_43).")),
    (r"xinput1_\d|xinput9_1_0", QT_TR_NOOP("winetricks xinput.")),
    (r"x3daudio|xaudio2_\d|xapofx", QT_TR_NOOP("winetricks xact (older games) or xaudio2_7.")),
    (r"mfc42", QT_TR_NOOP("Visual C++ 6 runtime missing: winetricks mfc42 (vcrun6 has it too).")),     # not in vcrun2022
    (r"msvcp60", QT_TR_NOOP("Visual C++ 6 runtime missing: winetricks vcrun6.")),
    (r"msvcp\d+|msvcr\d+|vcruntime\d+|vcomp\d+|concrt\d+|mfc\d+|ucrtbase|api-ms-win-crt",
     QT_TR_NOOP("Visual C++ runtime missing: winetricks vcrun2022 (or the year the game needs, e.g. vcrun2010).")),
    (r"mscoree|mscorlib|clr", QT_TR_NOOP(".NET Framework missing: winetricks dotnet48 (or the version the game asks for).")),
    (r"msvbvm\d+", QT_TR_NOOP("Visual Basic 6 runtime: winetricks vb6run.")),
    (r"physxloader|physxcore|physx3", QT_TR_NOOP("winetricks physx.")),
    (r"d3d12|dxgi|d3d11", (QT_TR_NOOP("Graphics DLL failed: make sure DXVK/VKD3D are active (use a Proton build, not "
                             "plain Wine)."))),
    (r"steam_api(64)?", (QT_TR_NOOP("The game's own steam_api DLL is missing or blocked. Check the game folder is complete "
                            "(antivirus or extraction may have removed it)."))),
    (r"quartz|qedit|wmvcore|mfplat|mf\.dll|mfreadwrite", (QT_TR_NOOP("Video/media components: try GE-Proton (better "
                                                            "codecs), or winetricks quartz / mf."))),
]

# Unity and Unreal have their own flag for DirectX 11: general advice names both, and for_engine() picks the right one
DEVICE_LOST = QT_TR_NOOP("Try DX11 instead of DX12 (launch options, Unity: '-force-d3d11', Unreal: '-dx11'), lower "
                         "settings, or another Proton.")
NO_DX12 = QT_TR_NOOP("Try DirectX 11 in launch options (Unity: '-force-d3d11', Unreal: '-dx11').")
BY_ENGINE = {               # general advice: (for Unity, for Unreal)
    windiag.GPU: (windiag.GPU_UNITY, windiag.GPU_UNREAL),
    DEVICE_LOST: (QT_TR_NOOP("Try DX11 instead of DX12 ('-force-d3d11' in launch options), lower settings, or another "
                             "Proton."),
                  QT_TR_NOOP("Try DX11 instead of DX12 ('-dx11' in launch options), lower settings, or another Proton.")),
    NO_DX12: (QT_TR_NOOP("Try '-force-d3d11' in launch options."),
              QT_TR_NOOP("Try '-dx11' (or '-d3d11') in launch options.")),
}


def for_engine(advice, engine):
    unity, unreal = BY_ENGINE.get(advice, (advice, advice))
    return unity if engine.startswith("Unity") else unreal if engine.startswith("Unreal") else advice


PATTERNS = [
    # ---- Wine / Proton ----
    (r"Library (\S+) \(which is needed by [^)]*\) not found", QT_TR_NOOP("Missing DLL: {0}"), None, "known"),
    (r"c0000135|STATUS_DLL_NOT_FOUND", QT_TR_NOOP("A required DLL was not found (c0000135)"),
     QT_TR_NOOP("Look for 'Library … not found' lines above it to see which one."), "known"),
    (r"c06d007e", QT_TR_NOOP("A delay-loaded DLL is missing (c06d007e)"),
     QT_TR_NOOP("Often a VC++ runtime or a DLL the game ships but was not extracted. Try a newer Proton too."), "possible"),
    (r"err:fsync:fsync_init Server is running with WINEFSYNC but this process is not",
     QT_TR_NOOP("Two different Wine/Proton versions are using the same prefix"),
     (QT_TR_NOOP("Something else (another game or tool) is running in this prefix with another runtime. "
        "Stop the prefix and launch again.")), "known"),
    (r"Wine Mono is not installed|mscoree.*not found|Could not load wine-mono",
     QT_TR_NOOP(".NET game but Wine Mono / .NET is missing"), QT_TR_NOOP("winetricks dotnet48, or let Proton install wine-mono."), "known"),
    (r"Unhandled exception: page fault on read access to 0x0+\b|Unhandled page fault on read access to 0+ ",
     QT_TR_NOOP("Crash: null pointer read"), (QT_TR_NOOP("Usually a missing component or an unsupported feature, not a broken game. "
        "Try another Proton (GE vs Experimental vs 9), 'PROTON_USE_WINED3D=1 %command%' for old DirectX games, "
        "and the JP locale for Japanese games.")), "possible"),
    (r"Unhandled exception: (illegal|privileged) instruction",
     QT_TR_NOOP("Crash: illegal instruction"), QT_TR_NOOP("Often DRM, an anti-tamper or a CPU feature check. Try another Proton build."),
     "possible"),
    ("(stack overflow|c00000fd)", QT_TR_NOOP("Crash: stack overflow"), (QT_TR_NOOP("Try another Proton build; sometimes a mod or "
                                                               "injector.")),
     "possible"),
    (r"c0000409|STATUS_STACK_BUFFER_OVERRUN", QT_TR_NOOP("The game aborted itself (c0000409, fail-fast)"),
     QT_TR_NOOP("Usually raised by the C++ runtime on a fatal error: check engine logs, try winetricks vcrun2022."),
     "possible"),
    (r"VK_ERROR_DEVICE_LOST|DXVK: Device lost|vkd3d.*[Dd]evice lost|Lost device",
     QT_TR_NOOP("GPU device lost (graphics driver crash)"), DEVICE_LOST, "known"),
    (r"vkCreateInstance failed|DXVK: Failed to create Vulkan instance|No Vulkan (devices|adapters)",
     QT_TR_NOOP("Vulkan is not working"), QT_TR_NOOP("Check the NVIDIA driver / 32-bit Vulkan libraries (vulkan-loader.i686)."), "known"),
    (r"D3D12CreateDevice failed|DXGI_ERROR_UNSUPPORTED|vkd3d.*Failed to create device",
     QT_TR_NOOP("DirectX 12 could not start"), NO_DX12, "known"),
    (r"EasyAntiCheat|EAC.*(failed|error|not installed)|BattlEye|BEService",
     QT_TR_NOOP("Anti-cheat in the game"), (QT_TR_NOOP("Online anti-cheat usually blocks Linux. Look for an offline / no-EAC launch "
        "option or start the game's non-EAC exe.")), "possible"),
    (r"err:ntdll:RtlpWaitForCriticalSection .* wait timed out",
     QT_TR_NOOP("Threads stuck waiting on each other (hang)"), (QT_TR_NOOP("Try another Proton; for old games try "
                                                      "'WINE_CPU_TOPOLOGY=4:0' or PROTON_NO_ESYNC=1 "
                                                      "PROTON_NO_FSYNC=1.")), "possible"),
    (r"wine: could not load kernel32\.dll|Bad EXE format|not a valid Win32 application",
     QT_TR_NOOP("Wine could not load the program"), QT_TR_NOOP("Broken/incomplete exe, or a mismatched prefix. Try a fresh prefix."),
     "possible"),
    (r"SteamAPI_Init failed|SteamAPI_RestartAppIfNecessary",
     QT_TR_NOOP("Game wanted Steam and could not reach it"), (QT_TR_NOOP("Harmless for most games. If the game quits right after it, "
        "it needs Steam running (or its own steam_emu config).")), "possible"),
    (r"err:(quartz|winegstreamer|mfplat)|Failed to create media source|gstreamer.*(missing|failed)",
     QT_TR_NOOP("Video / media playback failed"), QT_TR_NOOP("Intro videos or cutscenes may hang. Try GE-Proton."), "possible"),
    (r"(out of memory|Out of video memory|E_OUTOFMEMORY|Failed to allocate)",
     QT_TR_NOOP("Out of memory"), QT_TR_NOOP("Close other heavy programs; for 32-bit games try 'PROTON_FORCE_LARGE_ADDRESS_AWARE=1'."),
     "possible"),
    (r"wglCreateContext failed|Failed to create (an )?OpenGL context|OpenGL.*not supported",
     QT_TR_NOOP("OpenGL could not start"), QT_TR_NOOP("Old OpenGL game: try System Wine or 'PROTON_USE_WINED3D=1'."), "possible"),

    (r"(?m)err:steam:run_process Failed to create process .*: 2\s*$",
     QT_TR_NOOP("The exe could not be found"), (QT_TR_NOOP("Wrong path or working folder, or the exe was deleted (antivirus, "
        "incomplete extraction). Pick the exe again.")), "known"),
    (r"(?m)err:steam:run_process Failed to create process .*: 193\s*$",
     QT_TR_NOOP("Not a valid Windows program (error 193)"), QT_TR_NOOP("Wrong file picked, or a broken/incomplete exe."), "known"),

    (r"wstring_convert::(to_bytes|from_bytes)|std::range_error",
     QT_TR_NOOP("Native code crashed converting text (wstring_convert)"),
     (QT_TR_NOOP("Usually non-ASCII (e.g. Japanese) characters in a path or name reaching Linux-side code. "
        "Test with an ASCII-only path: make a symlink like ~/Games/<short-name> to the game folder "
        "and launch the exe through it.")), "possible"),
    (r"\[OC\] Config|OpenComposite", QT_TR_NOOP("The VR layer (OpenComposite) was loaded"),
     (QT_TR_NOOP("Normal for VR games. For a flat-screen game it comes from your session (XR_RUNTIME_JSON, "
        "~/.config/openvr/openvrpaths.vrpath) and can crash the launch. Block it with "
        "'VR_OVERRIDE=/nonexistent XR_RUNTIME_JSON= %command%'.")), "possible"),

    # ---- Unreal Engine ----
    (r"A D3D11-compatible GPU \(Feature Level 11\.0, Shader Model 5\.0\) is required",
     QT_TR_NOOP("Unreal: no Direct3D 11 GPU found"), (QT_TR_NOOP("DXVK is not being used. Launch with Proton (not plain Wine), "
        "and do not set PROTON_USE_WINED3D.")), "known"),
    (r"DX12 is not supported on your system|DirectX 12 is not supported",
     QT_TR_NOOP("Unreal: DX12 not supported"), QT_TR_NOOP("Add '-dx11' to launch options."), "known"),
    (r"Unreal Engine is exiting due to D3D device being lost|D3D device being lost",
     QT_TR_NOOP("Unreal: GPU device lost"), QT_TR_NOOP("Try '-dx11', lower settings, or another Proton."), "known"),
    (r"LowLevelFatalError|Fatal error!|Assertion failed:", QT_TR_NOOP("Unreal: fatal error"),
     QT_TR_NOOP("Read the line itself (search it). Shader cache or a missing .pak file are common."), "possible"),
    (r"D3D12(Util|Viewport)\.cpp|PresentInternal\(SyncInterval\) failed|D3D12RHI.*(failed|Fatal)",
     QT_TR_NOOP("Unreal: DirectX 12 crash"), (QT_TR_NOOP("Add '-dx11' to launch options. If the game has no DX11 mode, try another "
        "Proton / VKD3D version.")), "known"),
    (r"Failed to (find|open|mount) .*\.pak|Pak file .* (not found|corrupt)", QT_TR_NOOP("Unreal: game data (.pak) problem"),
     QT_TR_NOOP("Incomplete download/extraction. Re-extract the game."), "known"),
    (r"The global shader cache file .* is missing", QT_TR_NOOP("Unreal: shader cache missing"),
     QT_TR_NOOP("Engine/Shaders files are missing: re-extract the game fully."), "known"),

    # ---- Unity ----
    (r"Failed to initialize (player|graphics device)|GfxDevice: creating device client; threaded=.*\n.*failed",
     QT_TR_NOOP("Unity: graphics device failed"), (QT_TR_NOOP("Try '-force-d3d11' or '-force-vulkan' in game arguments "
        "(e.g. '%command% -force-d3d11').")), "possible"),
    (r"Crash!!!", QT_TR_NOOP("Unity: the player crashed"), QT_TR_NOOP("See the exception lines above 'Crash!!!' in Player.log."),
     "known"),
    (r"Mono path\[0\]|Fallback handler could not load library", None, None, None),     # info only
    (r"BepInEx.*(Error|Exception)|Doorstop.*(failed|error)", QT_TR_NOOP("BepInEx / mod loader error"),
     QT_TR_NOOP("Disable the mods (rename winhttp.dll) to see whether the game starts without them."), "possible"),

    # ---- RPG Maker MV/MZ / NW.js ----
    (r"(Failed to load|Cannot find).*\.(png|ogg|m4a|json|rpgmvp|png_)", QT_TR_NOOP("Game file missing (RPG Maker / HTML5)"),
     QT_TR_NOOP("A data file is missing or misnamed: re-extract, check case of file names."), "possible"),
]

# Lines that look like errors but are harmless on Linux (never offered as search terms).
NOISE = [
    r":fixme:", r"^fixme:", r"err:steamclient", r"Failed to connect to Steam", r"vrclient",
    r"VR init failed", r"initialize_vr_data", r"err:hid:", r"err:service:device_notify_proc",
    r"get_projection_matrix", r"ProtonFixes", r"ntsync", r"kernel write watches", r"err:winediag",
    r"err:ole:", r"err:dbghelp", r"err:setupapi", r"err:wineusb", r"err:xrandr", r"err:winediag",
    r"err:systray", r"err:ntoskrnl", r"err:mmdevapi", r"err:wgl:", r"err:menubuilder",
    r"err:module:load_so_dll", r"err:virtual:virtual_setup_exception", r"err:sync:",
    r"err:dxgi:dxgi_get_output_from_window", r"err:vulkan:", r"Fossilize", r"pressure-vessel",
    r"trace:", r"warn:", r"^\s*$", r"steamwebhelper", r"gameoverlayrenderer", r"err:winhttp:",
    r"err:wininet", r"err:dnsapi", r"err:winsock", r"err:secur32", r"err:crypt",
    r"err:combase:", r"err:rpc:", r"err:clusapi", r"err:cfgmgr", r"err:xinput", r"err:dinput",
    r"err:x11drv", r"err:winex11", r"err:waylanddrv", r"err:wineserver", r"err:cursor",
    r"err:font:", r"err:explorer", r"^info:", r"info:dxvk", r"gamemodeauto", r"^\s*[0-9a-f]{8}\s",
    r"CrashpadMainThread", r"err:mscoree:LoadLibraryShim error reading registry key",
    r"err:openxr:get_vulkan_extensions", r"err:apphelp", r"err:shell", r"err:imm:", r"err:msvcrt:",
]
NOISE_RX = re.compile("|".join(NOISE))

ERROR_RX = re.compile(
    r"(Unhandled exception|Unhandled page fault|import_dll|not found|\berr:|"
    r"Fatal error|LowLevelFatalError|Assertion failed|Error:|\bError\b|ERROR|Exception\b|exception:|"
    r"\bfailed\b|\bFailed\b|Crash|crash)")


# ----------------------------------------------------------
# Skipping regexes that cannot match
# ----------------------------------------------------------
# Python's re scans the whole text for each pattern (about 0.1 s for 16 MB). A substring test is some 20 times
# faster, so the literal text a pattern can't match without is read from the pattern itself and looked for first.

def _required(tree):
    """Literals of which every match of a parsed pattern holds at least one, or None."""
    choices, run = [], ""
    for op, value in [*tree, (None, None)]:
        name = str(op)
        if name == "LITERAL":
            run += chr(value)
            continue
        if run:
            choices.append((run,))
            run = ""
        if name == "SUBPATTERN" and not value[1]:            # a group without flags of its own
            choices.append(_required(value[3]))
        elif name in ("MAX_REPEAT", "MIN_REPEAT") and value[0]:
            choices.append(_required(value[2]))
        elif name == "BRANCH":
            branches = [_required(branch) for branch in value[1]]
            if all(branches):
                choices.append(tuple(dict.fromkeys(n for b in branches for n in b)))
    # the most telling choice: the one whose shortest literal is longest
    return max((c for c in choices if c), key=lambda c: min(map(len, c)), default=None)


@functools.lru_cache(maxsize=None)
def needles(rx):
    """_required() for a regex string; None when it promises nothing (then the regex is always run)."""
    try:
        from re import _parser          # private: without it there is just no shortcut
        compiled = re.compile(rx)
        if compiled.flags & re.IGNORECASE:
            return None
        return _required(_parser.parse(rx))
    except Exception:                  # another Python's parser: no shortcut, same results
        return None


def might_match(rx, text):
    need = needles(rx)
    if need is None:
        return True
    for literal in need:          # a plain loop: this runs for every line, and any() would double its cost
        if literal in text:
            return True
    return False


# ----------------------------------------------------------
# Finding logs
# ----------------------------------------------------------

def launch_time(game_log):
    """Start time written in the launcher's log header, else its mtime."""
    try:
        with open(game_log, encoding="utf-8", errors="ignore") as f:
            first = f.readline()
        m = re.match(r"# (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", first)
        if m:
            return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
        return game_log.stat().st_mtime
    except (OSError, ValueError):
        return None


def _newer(paths, since, limit=4):
    found = []
    for p in paths:
        try:
            if p.is_file() and (since is None or p.stat().st_mtime >= since - 5):
                found.append(p)
        except OSError:
            pass
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[:limit]


def _users(prefix):
    if WINDOWS:
        return [HOME]
    users = Path(prefix) / "pfx" / "drive_c" / "users"
    try:
        return [u for u in users.iterdir() if u.is_dir() and u.name != "Public"]
    except OSError:
        return []


def proton_log_dir(game_log):
    """Each game's Proton log lives in its own folder (Proton always names it steam-<id>.log)."""
    game_log = Path(game_log)
    return game_log.parent / re.sub(r"(\.prev)?\.log$", "", game_log.name)


def _plain(name):
    """A program's or folder's name without spaces, signs, Unreal's build suffix or a version, for comparing."""
    name = re.sub(r"[-_ ](win(32|64)|shipping|x64|x86)\b.*", "", name, flags=re.I)
    name = re.sub(r"[-_ ]+(v\d[\d.]*|\d+(\.\d+)+)\b.*", "", name, flags=re.I) or name
    return "".join(c for c in name.lower() if c.isalnum())


COMMON_NAMES = {"game", "games", "bin", "binaries", "win32", "win64", "windows", "launcher", "start", "nw", "x64", "x86",
                "downloads", "desktop", "documents", "programs", "common", "steamapps", "programfiles", "temp"}


def own_logs(paths, data, exe):
    """Windows: those logs in the user's AppData that are this game's. There every program has its logs, so the
    folder must carry the game's name: its exe, its own folders or what Unity's app.info says."""
    exe = Path(exe)
    names = {_plain(exe.stem)}
    for parent in list(exe.parents)[:4]:
        if parent == HOME or parent == parent.parent or parent in P.games_dirs or win._wide(parent):
            break
        names.add(_plain(parent.name))
    try:
        info = (exe.parent / f"{exe.stem}_Data" / "app.info").read_text(encoding="utf-8", errors="replace")
        names.update(_plain(x) for x in info.splitlines()[1:2])
    except OSError:
        pass
    names -= COMMON_NAMES | {""}

    def same(folder):
        folder = _plain(folder)
        return any(folder == n or (min(len(folder), len(n)) >= 5 and folder not in COMMON_NAMES
                                   and (folder in n or n in folder)) for n in names)
    # LocalLow/<company>/<product>/…, Roaming/Godot/app_userdata/<name>/…, Local/<name>/…
    place = {"LocalLow": 2, "Roaming": 3, "Local": 1}
    out = []
    for path in paths:
        parts = path.relative_to(data).parts
        if len(parts) > place[parts[0]] and same(parts[place[parts[0]]]):
            out.append(path)
    return out


def names_folder(log, exe):
    """Does the head of the log name this game's folder? (Unity writes where it loads the game from.)"""
    try:
        with open(log, "rb") as f:
            head = f.read(65536).decode("utf-8", errors="replace").replace("\\", "/")
    except OSError:
        return False
    # right in a games folder: that one holds the other games too
    below = f"/{exe.stem}_Data/" if exe.parent in P.games_dirs else "/"
    return any(f.as_posix() + below in head for f in (exe.parent, exe.parent.resolve()))


def find_logs(exe, prefix, game_log, shared=False):
    """[(label, path)] of logs written by the last launch. shared: other games use this prefix too."""
    exe = Path(exe)
    since = launch_time(game_log) if game_log.is_file() else None
    logs = []
    if game_log.is_file():
        logs.append(("Launcher log", game_log))
    own = _newer(proton_log_dir(game_log).glob("steam-*.log"), None, 1)
    if own:
        logs.append(("Proton log", own[0]))        # may be from an earlier launch; analyze() says so
    else:
        for p in _newer(LOG_DIR.glob("steam-*.log"), since, 1):
            logs.append(("Proton log", p))

    # Logs inside the game folder (custom engines, UE Saved/Logs, Godot, RPG Maker).
    roots = [exe.parent]
    for parent in list(exe.parents)[1:4]:
        if parent == HOME or parent == parent.parent:
            break
        roots.append(parent)
    local = []
    for root in roots:
        for pattern in ("*.log", "*log*.txt", "*error*.txt", "*crash*.txt",
                        "Saved/Logs/*.log", "*/Saved/Logs/*.log"):
            try:
                local.extend(root.glob(pattern))
            except OSError:
                pass
    for p in _newer(set(local), since, 3):
        logs.append(("Game log", p))

    # Logs inside the prefix: Unity Player.log, UE Saved/Logs + crash context, Godot.
    found, mine = [], []
    for user in _users(prefix):
        data = user / "AppData"
        for pattern in ("LocalLow/*/*/Player.log", "LocalLow/*/*/output_log.txt",
                        "Local/*/Saved/Logs/*.log", "Local/*/Saved/Crashes/*/CrashContext.runtime-xml",
                        "Roaming/Godot/app_userdata/*/logs/*.log", "Local/*/*.log"):
            try:
                paths = list(data.glob(pattern))
                found.extend(own_logs(paths, data, exe) if WINDOWS else paths)
                if not WINDOWS and shared:
                    mine += [p for p in paths if names_folder(p, exe) or p in own_logs([p], data, exe)]
            except OSError:
                pass
    if not WINDOWS and shared:                # the other games' logs say nothing about this one
        found = mine
    for p in _newer(found, since, 4):
        logs.append(("Engine log", p))
    return logs


def read_log(path):
    """Head + tail of big logs (Proton logs can be gigabytes)."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            if size <= HEAD_BYTES + TAIL_BYTES:
                data = f.read()
            else:
                head = f.read(HEAD_BYTES)
                f.seek(size - TAIL_BYTES)
                data = head + b"\n[...]\n" + f.read()
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


# ----------------------------------------------------------
# Cleaning lines into search terms
# ----------------------------------------------------------

CODE_RX = re.compile(r"(0x)?[cC]0[0-9a-fA-F]{6}|(0x)?80[0-9a-fA-F]{6}")      # error codes stay
CLEANING = [(re.compile(rx), by) for rx, by in (
    (r"^\[\d{4}\.\d\d\.\d\d-[\d.:]+\]\[\s*\d+\]", ""),            # UE timestamp
    (r"^[\d.]+:[0-9a-f]{4}:[0-9a-f]{4}:", ""),                        # Proton log time:pid:tid
    (r"^[0-9a-f]{4}:(?=(err|warn|fixme|trace):)", ""),               # tid
    (r"^\d\d:\d\d:\d\d(\.\d+)?\s*", ""),
    (r"L?\"[^\"]*[\\/][^\"]*\"", ""),                                   # quoted paths
    (r"[A-Za-z]:\\[^\s,)]*\\([^\\\s,)]+)", r"\1"),                          # C:\...\file -> file
    (r"(/[^\s/,)]+)+/([^\s/,)]+)", r"\2"),                             # /a/b/file -> file
    (r"\b0x[0-9a-fA-F]{5,}\b|\b[0-9a-fA-F]{8,16}\b",                   # addresses
     lambda m: m.group(0) if CODE_RX.fullmatch(m.group(0)) else ""),
    (r"\(thread [0-9a-f]+\)|\btid=\w+|\bpid \d+", ""),
    (r"\b\d{5,}\b", ""),
    (r"[,;:]?\s*starting debugger\.*", ""),
    (r"\"\"", ""),                                                     # in this order: removing "" can leave ''
    (r"''", ""),
    (r"\s{2,}", " "))]
DIGITS_RX = re.compile(r"\d+")


def clean_line(line):
    """Strip what is specific to this machine/run, keep what a forum post would contain."""
    s = line.strip()
    for rx, by in CLEANING:
        s = rx.sub(by, s)
    return s.strip(" .,:;-")[:140]


# ----------------------------------------------------------
# Whole-file scan: first fatal event + context, repeating loops
# ----------------------------------------------------------

FATAL_GREP = ((r"terminate called after throwing|what\(\):|Unhandled exception|Unhandled page fault|"
                 r"import_dll Library .* not found|Failed to create process|Assertion failed|LowLevelFatalError|"
                 r"Fatal error|Crash!!!|Segmentation fault|SIGSEGV|abort\(\)|c0000135|c0000409|"
                 r"Exception 0x80000101|stack overflow"))
CONTEXT_DROP = re.compile(r":trace:|:fixme:|^fixme:|:warn:(?!seh:dispatch_exception backtrace: ---)|^\s*$")


def debug_message(line):
    """Engines print fatal messages with OutputDebugString; Wine logs them as warn: lines."""
    m = re.search(r'OutputDebugString[AW] L?"(.*)', line)
    if not m or not re.search(r"Fatal|Error|Exception|Assert|failed", m.group(1)):
        return None
    msg = re.sub(r"\[File:[^\]]*\]|\[Line: ?\d+\]", "", m.group(1))
    return "Debug message: " + msg.split("\\n at ")[0].replace("\\n", " ").rstrip('"')


def _scan_events(path, limit):
    """grep_events without grep (Windows): the same lines, read by Python."""
    events, offset, rx = [], 0, re.compile(FATAL_GREP.encode())
    try:
        with open(path, "rb") as f:
            for number, line in enumerate(f, 1):
                if rx.search(line):
                    events.append((number, offset, line.decode("utf-8", "replace").rstrip("\r\n")))
                    if len(events) >= limit:
                        break
                offset += len(line)
    except OSError:
        pass
    return events


def grep_events(path, limit=200):
    """[(line_no, byte_offset, text)] of fatal-looking lines in the whole file (grep: ~1 s per GB)."""
    if not shutil.which("grep"):
        return _scan_events(path, limit)
    try:
        out = subprocess.run(["grep", "-a", "-n", "-b", "-E", "-m", str(limit), "-e", FATAL_GREP, "--", str(path)],
                             capture_output=True, timeout=180).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    events = []
    for line in out.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            events.append((int(parts[0]), int(parts[1]), parts[2]))
    return events


def context_around(path, offset, before=22, after=8):
    """Readable lines (no trace/fixme spam) before and after the byte offset."""
    try:
        with open(path, "rb") as f:
            start = max(0, offset - 400_000)
            f.seek(start)
            data = f.read(offset - start + 120_000)
    except OSError:
        return [], "", []
    # cut by bytes, then decode: a broken character decodes to a longer one, which moves every offset after it
    head = data[: offset - start].decode("utf-8", "replace")
    rest = data[offset - start:].decode("utf-8", "replace")
    line, _, tail = rest.partition("\n")
    def keep(lines):
        out = []
        for x in lines:
            if CONTEXT_DROP.search(x) or "Exception 0xc0000005" in x or "Exception 0x40" in x:
                continue
            k = re.sub(r"^[\d.]+:[0-9a-f]+:[0-9a-f]+:", "", x)
            if out and out[-1][0] == k:
                out[-1][1] += 1
            else:
                out.append([k, 1, x])
        return [x if n == 1 else f"{x}   (×{n})" for _, n, x in out]
    prev = keep(head.splitlines()[1:])[-before:] if start else keep(head.splitlines())[-before:]
    nxt = keep(tail.splitlines()[:-1])[:after]
    return prev, line, nxt


def find_loop(text, file_path, tag=re.compile(r"(trace|warn|err|fixme):[\w:]+").search,
              numbers=re.compile(r"[0-9a-fA-F]{3,}|\d+").sub):
    """If the log ends in one message repeated over and over, describe it."""
    lines = text.splitlines()[-200_000:]
    if len(lines) < 2000:
        return None

    def key(x):
        m = tag(x)
        return m.group(0) if m else numbers("#", x)
    counts = Counter(key(x) for x in lines)
    top, n = counts.most_common(1)[0]
    if n < len(lines) * 0.4:
        return None
    sample = next(x for x in reversed(lines) if key(x) == top)
    total = None
    if ":" in top and shutil.which("grep"):
        try:
            total = int(subprocess.run(["grep", "-a", "-c", "-F", "-e", top, "--", str(file_path)],
                                       capture_output=True, text=True, timeout=180).stdout.strip() or 0)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            total = None
    return {"line": clean_line(sample), "share": n / len(lines), "total": total, "key": top}


# ----------------------------------------------------------
# Analysis
# ----------------------------------------------------------

def _dll_advice(name):
    low = name.lower()
    for rx, advice in DLL_ADVICE:
        if re.search(rx, low):
            return advice
    return QT_TR_NOOP("Find which package provides it (search the DLL name + winetricks), or copy it from the "
                      "game's redist folder.")


FIX_QUOTE = re.compile(r"'([^']+)'")
FIX_ENV = re.compile(r"^[A-Z][A-Z0-9_]*=\S*$")


def fixes(advice):
    """Launch options quoted in an advice text ("try 'PROTON_USE_WINED3D=1 %command%'"), for Apply: a quote
    counts when it holds %command% or only KEY=value words. Read from the English text, so translations
    can't change what is applied."""
    found = []
    for m in FIX_QUOTE.finditer(advice or ""):
        text = m.group(1).strip()
        try:
            tokens = shlex.split(text)
        except ValueError:
            continue
        if tokens and ("%command%" in tokens or all(FIX_ENV.match(t) for t in tokens)):
            found.append(text)
    return found


EXIT_LINE = re.compile(r"# exit code 0x[0-9A-F]{8}\s*")


def launcher_lines(text):
    """How many lines at the top of a launcher log are the launcher's own (up to the first empty one). What a game
    prints itself may start with "# " too: Java reports its crashes that way."""
    if not re.match(r"# \d{4}-\d\d-\d\d ", text):
        return 0
    count = 0
    for line in text.splitlines():
        if not line.startswith("# "):
            break
        count += 1
    return count


def analyze(exe, prefix, engine="", game_log=None, windows=WINDOWS, shared=False):
    """Returns {"logs": [(label, path, size)], "findings": [...], "errors": [...], "notes": [...]}."""
    exe = Path(exe)
    game_log = Path(game_log) if game_log else None
    logs = find_logs(exe, prefix, game_log or Path("/nonexistent"), shared)
    findings, seen = [], set()
    errors = {}     # key -> dict(line, clean, source, count, order)
    order = 0
    texts = {}
    events, loops = [], []
    for label, path in logs:
        text = read_log(path)
        texts[path] = text
        own = launcher_lines(text) if path == game_log else 0
        header = {x.strip() for x in text.splitlines()[:own]}
        if not path.name.endswith("runtime-xml"):
            first = None
            for line_no, offset, line in grep_events(path):
                if path == game_log and (line_no <= own or EXIT_LINE.fullmatch(line)):
                    continue                     # the launcher's own header: a game may be called "Crash…"
                if "OutputDebugString" in line:
                    line = debug_message(line)
                    if not line:
                        continue
                elif NOISE_RX.search(line) and "Exception 0x80000101" not in line:
                    continue
                first = (line_no, offset, line)
                break
            if first:
                before, line, after = context_around(path, first[1])
                if "OutputDebugString" in (line or ""):
                    line = first[2]
                events.append({"source": label, "path": path, "line_no": first[0],
                               "line": clean_line(line or first[2]),
                               "before": [c for x in before if (c := clean_line(x))],
                               "after": [c for x in after if (c := clean_line(x))]})
                # Known-problem rules also see the context (it may sit outside head/tail).
                text = text + "\n" + "\n".join(before + [line] + after)
            loop = find_loop(text, path) if path.stat().st_size > 5_000_000 else None
            if loop:
                loop["source"] = label
                loops.append(loop)
        if path.name.endswith("runtime-xml"):
            m = re.search(r"<ErrorMessage>(.*?)</ErrorMessage>", text, re.S)
            if m and m.group(1).strip():
                text = "Fatal error: " + m.group(1).strip()
                texts[path] = text
        if path == game_log:
            text = "\n".join(x for x in text.splitlines()      # the context added above may hold some again
                             if x.strip() not in header and not EXIT_LINE.fullmatch(x))
        for rx, title, advice, certainty in PATTERNS:
            if title is None or not might_match(rx, text):
                continue
            if windows:
                use, advice = windiag.rule_advice(title, advice)
                if not use:
                    continue
            for m in re.finditer(rx, text):
                t = title.format(*m.groups()) if m.groups() else title
                dll = windiag.dll_advice if windows else _dll_advice
                a = advice or (dll(m.group(1)) if m.groups() else "")
                if (t, a) in seen:
                    continue
                seen.add((t, a))
                findings.append({"title": t, "template": title, "args": list(m.groups()), "advice": a,
                                 "certainty": certainty,
                                 "source": label, "line": clean_line(m.group(0))})
                if not m.groups():
                    break
        for line in text.splitlines():
            if "OutputDebugString" in line:
                line = debug_message(line)
                if not line:
                    continue
            elif (len(line) > 600 or not might_match(ERROR_RX.pattern, line) or not ERROR_RX.search(line)
                  or NOISE_RX.search(line)):
                continue
            clean = clean_line(line)
            if len(clean) < 8:
                continue
            k = DIGITS_RX.sub("#", clean.lower())
            order += 1
            if k in errors:
                errors[k]["count"] += 1
                errors[k]["order"] = order
            else:
                errors[k] = {"line": line.strip()[:300], "clean": clean, "source": label,
                             "count": 1, "order": order}

    if windows:
        since = launch_time(game_log) if game_log and game_log.is_file() else None
        findings = windiag.findings(exe, read_log(game_log) if since else "", since) + findings
    for f in findings:
        f["advice"] = for_engine(f["advice"], engine)

    def score(e):
        c = e["clean"]
        s = 0
        if re.search(r"Unhandled|import_dll|not found|Fatal|Assertion|Crash!!!|ErrorMessage|"
                     r"Failed to create process|Debug message", c):
            s += 100
        if re.search(r"\berr:", c):
            s += 20
        if re.search(r"Exception|Error", c):
            s += 30
        if e["source"] in ("Engine log", "Game log"):
            s += 25
        s -= min(e["count"], 50) // 5          # spam is rarely the cause
        return s, e["order"]                    # later lines win ties
    ranked = sorted(errors.values(), key=score, reverse=True)[:25]

    notes = []
    labels = {label for label, _ in logs}
    since = launch_time(game_log) if game_log and game_log.is_file() else None
    for label, path in logs:
        if label == "Proton log" and since and path.stat().st_mtime < since - 5:
            notes.append(("The Proton log is from an earlier launch ({fromtimestamp:%Y-%m-%d %H:%M}); the "
                            "last launch ran without Proton log.").format(fromtimestamp=datetime.fromtimestamp(path.stat().st_mtime)))
    if "Proton log" not in labels and not windows:
        notes.append(("No detailed Proton log for this launch (the launcher log only has what Proton prints by "
                        "default). Use 'Relaunch with Proton log' for the full log."))
    if not logs:
        notes.append("No logs from the last launch. Launch the game from this launcher first.")
    if game_log and game_log.is_file():
        since = launch_time(game_log)
        if since:
            notes.append("Last launch: {fromtimestamp:%Y-%m-%d %H:%M}".format(fromtimestamp=datetime.fromtimestamp(since)))
    low = engine.lower()
    if any(e in low for e in ("kirikiri", "nscripter", "siglus", "catsystem", "bgi", "reallive", "wolf",
                              "rpg maker 2000", "rpg maker xp", "rpg maker vx", "srpg", "artemis")):
        notes.append(("{engine}: Japanese games of this engine often need the JP locale option (garbled "
                        "text, crash at start, missing files with Japanese names).").format(engine=engine))
    if "unreal" in low:
        notes.append(("Unreal Engine: if the window never appears, try '-dx11' in launch options; "
                        "crash details are in the Engine log (AppData/Local/<game>/Saved)."))
    if "nw.js" in low or "rpg maker mv" in low or "rpg maker mz" in low:
        notes.append(("{engine}: black screen / instant close is often the bundled NW.js; try "
                        "'--in-process-gpu' as a game argument{more}.").format(
                            engine=engine, more="" if windows else ", or another Proton"))
    return {"logs": [(label, path, path.stat().st_size if path.exists() else 0) for label, path in logs],
            "findings": findings, "errors": ranked, "notes": notes, "events": events, "loops": loops}


# ----------------------------------------------------------
# Optional facts (opt-in): launch environment, system, prefix
# ----------------------------------------------------------

ENV_KEYS = re.compile(r"^(VR_OVERRIDE|XR_\w+|OPENXR\w*|PROTON_\w+|WINE\w*|DXVK_\w+|VKD3D_\w+|SteamGameId|"
                      r"LANG|LC_ALL|VK_\w+|__GL_\w+|__NV_\w+|__VK_\w+|DRI_PRIME|LD_PRELOAD|MANGOHUD\w*|"
                      r"ENABLE_VKBASALT|STEAM_COMPAT_\w+|PRESSURE_VESSEL\w*|SDL_\w+)$")


# C:\\one\\two\\three\\four, spaces included, ending before another drive's path in the same line
_PART = r"(?:(?![A-Za-z]:\\)[^\\/:*?\"<>|;,\r\n])+"
DRIVE_PATH = re.compile(rf"(?:(?<![A-Za-z])[A-Za-z]:|~)\\(?:{_PART}\\)*({_PART}\\{_PART})")


def strip_paths(text):
    text = DRIVE_PATH.sub(r"…\\\1", text)
    return re.sub(r"(/[^\s/:;,\"']+)*/([^\s/:;,\"']+/[^\s/:;,\"']+)", r"…/\2", text)


def names_only(options, windows=WINDOWS):
    """Launch options with every path cut down to its last name (folders can hold the user's name)."""
    if windows:
        options = DRIVE_PATH.sub(lambda m: m[0].rsplit("\\", 1)[1], options)
    return re.sub(r"(/[^\s/]+)+/([^\s/]+)", r"\2", options)


def _run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout,
                              **win.no_window()).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


# for the AI: one took the bare value as proof that VR was on
VR_SESSION = "Chira leaves the PC's own VR setup alone; this does not mean the game uses VR"


def env_facts(exe, game_log):
    """What the last launch actually got (recorded in the launcher log header)."""
    facts = []
    try:
        text = Path(game_log).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        text = ""
    header = [x for x in text.splitlines()[:80] if x.startswith("# env ")]
    settings = next((x[2:] for x in text.splitlines()[:5] if x.startswith("# settings ")), None)
    if header:
        facts += ["Env at launch: " + strip_paths(x[6:]) for x in header]
    elif not settings:
        facts.append("Env at launch: not recorded (launched before this feature); current session values:")
        facts += [f"  {k}={strip_paths(v)}" for k, v in sorted(os.environ.items()) if ENV_KEYS.match(k)]
    if settings:
        facts.append("Launcher " + settings + (f" (vr=session: {VR_SESSION})" if "vr=session" in settings.split() else ""))
    if WINDOWS:
        facts += windiag.launch_facts(text)
    env = {x[6:].split("=", 1)[0]: x[6:].split("=", 1)[1] for x in header if "=" in x}
    override = env.get("VR_OVERRIDE")
    vrpaths = windiag.openvr_paths() if WINDOWS else HOME / ".config" / "openvr" / "openvrpaths.vrpath"
    if override and override.startswith("/nonexistent"):
        facts.append("OpenVR: blocked for this launch (VR mode Off)")
    elif override:
        facts.append("OpenVR runtime: VR_OVERRIDE → " + strip_paths(override) + " (openvrpaths.vrpath not used)")
    else:
        try:
            facts.append("OpenVR runtime (openvrpaths.vrpath): " + strip_paths(
                " ".join(json_runtime(vrpaths.read_text(encoding="utf-8")))))
        except OSError:
            facts.append("OpenVR runtime: none registered")
    xr = env.get("XR_RUNTIME_JSON", "")
    if xr and not xr.startswith("/nonexistent"):
        facts += wivrn_build_facts(xr)
    path = str(exe)
    if any(ord(c) > 127 for c in path):
        facts.append("Game path contains non-ASCII characters (e.g. Japanese).")
    if " " in path:
        facts.append("Game path contains spaces.")
    return facts


def wivrn_build_facts(runtime_json):
    """A self-built WiVRn library older than the installed WiVRn package may not match it any more."""
    try:
        import json
        lib_path = Path(json.loads(Path(runtime_json).read_text(encoding="utf-8"))["runtime"]["library_path"])
        if not lib_path.is_absolute():
            lib_path = Path(runtime_json).parent / lib_path
        built = lib_path.stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        return []
    system = sorted(Path("/usr/lib64/wivrn").glob("libmonado_wivrn.so*")) + [Path("/usr/bin/wivrn-server")]
    newer = [p for p in system if p.exists() and p.stat().st_mtime > built + 60]
    if newer and not str(lib_path).startswith("/usr/"):
        return [("OpenXR runtime {strip_paths} was built before the installed WiVRn was updated ({name}); "
                   "rebuild it if VR fails to start.").format(strip_paths=strip_paths(str(lib_path)), name=newer[0].name)]
    return []


def json_runtime(text):
    import json
    try:
        return json.loads(text).get("runtime", [])
    except ValueError:
        return []


def system_facts():
    if WINDOWS:
        return windiag.system_facts()
    facts = []
    gpu = _run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]).strip()
    if gpu:
        facts.append("GPU: " + gpu)
    vk = _run(["vulkaninfo", "--summary"], 20)
    if vk:
        names = re.findall(r"deviceName\s*=\s*(.+)", vk)
        api = re.findall(r"apiVersion\s*=\s*(\S+)", vk)
        facts.append("Vulkan: " + ", ".join(f"{n.strip()} (API {a})" for n, a in zip(names, api)))
    elif shutil.which("vulkaninfo") is None:
        facts.append("Vulkan: vulkaninfo not installed (cannot check)")
    else:
        facts.append("Vulkan: vulkaninfo failed")
    if shutil.which("rpm"):
        pkgs = ["vulkan-loader.i686", "mesa-vulkan-drivers.i686", "xorg-x11-drv-nvidia-libs.i686",
                "mesa-dri-drivers.i686"]
        out = _run(["rpm", "-q"] + pkgs)
        for pkg, line in zip(pkgs, out.splitlines()):
            facts.append("32-bit package {pkg}: ".format(pkg=pkg) + ("missing" if "not installed" in line else "installed"))
    try:
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text(encoding="utf-8")).group(1)
        mem = int(re.search(r"MemTotal:\s*(\d+)", Path("/proc/meminfo").read_text(encoding="utf-8")).group(1)) / 1e6
        facts.append(f"CPU: {cpu}, RAM: {mem:.0f} GB")
    except (OSError, AttributeError):
        pass
    facts.append("Kernel: {release}, session: {get} / {get2}".format(release=os.uname().release, get=os.environ.get('XDG_SESSION_TYPE', '?'), get2=os.environ.get('XDG_CURRENT_DESKTOP', '?')))
    return facts


def prefix_facts(exe, prefix):
    return ([] if WINDOWS else _wine_facts(prefix)) + game_facts(exe)


def _wine_facts(prefix):
    facts = []
    pfx = Path(prefix) / "pfx"
    try:
        head = pfx.joinpath("system.reg").open(encoding="utf-8", errors="ignore").read(4000)
        arch = re.search(r"#arch=(\w+)", head)
        facts.append("Prefix architecture: " + (arch.group(1) if arch else "unknown"))
    except OSError:
        facts.append("Prefix: no system.reg (prefix not created yet?)")
    try:
        facts.append("Prefix made by: " + Path(prefix, "version").read_text(encoding="utf-8").strip()[:80])
    except OSError:
        pass
    try:
        verbs = sorted({x.strip() for x in pfx.joinpath("winetricks.log").read_text(encoding="utf-8").splitlines() if x.strip()})
        facts.append("winetricks verbs installed: " + (", ".join(verbs) or "none"))
    except OSError:
        facts.append("winetricks verbs installed: none recorded")
    return facts


def game_facts(exe):
    facts = []
    try:
        dlls = sorted(p.name for p in Path(exe).parent.iterdir() if p.suffix.lower() == ".dll")
        facts.append("DLLs next to the exe ({count}): ".format(count=len(dlls)) + (", ".join(dlls[:50]) or "none"))
    except OSError:
        pass
    try:
        size = Path(exe).stat().st_size
        with open(exe, "rb") as f:
            f.seek(0x3C)
            pe = int.from_bytes(f.read(4), "little")
            f.seek(pe + 4)
            machine = int.from_bytes(f.read(2), "little")
        bits = {0x14c: "32-bit", 0x8664: "64-bit"}.get(machine, f"machine 0x{machine:x}")
        facts.append("Exe: {bits}, {value:.1f} MB".format(bits=bits, value=size / 1e6))
    except (OSError, ValueError):
        pass
    return facts


def search_query(clean, engine=""):
    clean = re.sub(r"^Debug message:\s*", "", clean)
    eng = engine.split(" · ")[0].split(" (")[0]
    eng = "" if eng.startswith("Unknown") else eng
    if WINDOWS:
        return " ".join(x for x in (clean, eng) if x)
    return " ".join(x for x in (clean, "proton" if "err:" in clean or "wine" in clean.lower()
                                else "wine proton", eng) if x)


if __name__ == "__main__":
    exe, prefix = Path(sys.argv[1]), Path(sys.argv[2])
    engine = sys.argv[3] if len(sys.argv) > 3 else ""
    log = sys.argv[4] if len(sys.argv) > 4 else None
    t = time.time()
    r = analyze(exe, prefix, engine, log)
    for label, path, size in r["logs"]:
        print(f"[{label}] {path} ({size/1e6:.1f} MB)")
    for f in r["findings"]:
        print(f"FOUND [{f['certainty']}] {f['title']}\n   -> {f['advice']}\n   line: {f['line']}")
    print("Errors:")
    for e in r["errors"][:10]:
        print(f"  {e['count']:5}x [{e['source']}] {e['clean']}")
    for ev in r["events"]:
        print("FIRST FATAL [{source} line {line_no}]:".format(source=ev['source'], line_no=ev['line_no']))
        for x in ev["before"]:
            print("     ", x)
        print("  >>>", ev["line"])
        for x in ev["after"]:
            print("     ", x)
    for lp in r["loops"]:
        print("LOOP [{source}] {line}  ({share:.0%} of the tail, total {total})".format(source=lp['source'], line=lp['line'], share=lp['share'], total=lp['total']))
    for n in r["notes"]:
        print("NOTE:", n)
    print(f"({time.time() - t:.1f}s)")
