"""Pure launch logic of Chira Launcher (no Qt): command/env building, prefix rules,
runtime/prefix compatibility, Unity mod-loader install/restore and checked downloads.

Everything here takes its inputs as arguments so it can be unit-tested (tests/).
"""
import hashlib
from chira_engines import architecture
from chira_i18n import tr
import json
import os
import re
import shlex
import shutil
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

from chira_platform import WINDOWS

# The launcher sets QT_QPA_PLATFORM=xcb for itself (main()); games and helpers get the user's own value.
ORIGINAL_QT_QPA = os.environ.get("QT_QPA_PLATFORM")


def restore_library_path(environ, frozen):
    """The AppImage (PyInstaller) starts the launcher with LD_LIBRARY_PATH on its bundled libraries and keeps
    the user's own value in LD_LIBRARY_PATH_ORIG. Everything the launcher starts (games, Proton, xdg-open,
    the browser) must not get the bundled libstdc++/GLib: they are older than the system's (LibreOffice and
    Brave failed to start on Mint, and GPU drivers need the system's). The loader read the variable when
    the launcher started, so changing it now does not affect the launcher itself."""
    if not frozen:
        return
    original = environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if original is None:
        environ.pop("LD_LIBRARY_PATH", None)
    else:
        environ["LD_LIBRARY_PATH"] = original


restore_library_path(os.environ, getattr(sys, "frozen", False))

VR_BLOCK = {"VR_OVERRIDE": "/nonexistent/openvr", "XR_RUNTIME_JSON": "/nonexistent/openxr_runtime.json"}
TOOL_ENV = re.compile(r"^(WINE|PROTON_|DXVK_|VKD3D_|STEAM_COMPAT_DATA_PATH$|LANG$|LC_ALL$)")
ENV_TOKEN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


# ----------------------------------------------------------
# Launch options
# ----------------------------------------------------------

def split_words(text, windows=WINDOWS):
    """Words like a shell splits them. On Windows a \\ is part of a path, never an escape, and only "…" quotes."""
    if not windows:
        return shlex.split(text or "")
    lexer = shlex.shlex(text or "", posix=True, punctuation_chars=False)
    lexer.whitespace_split, lexer.commenters, lexer.escape, lexer.quotes = True, "", "", '"'
    return list(lexer)


def quote_word(word, windows=WINDOWS):
    """The reverse of split_words for one word."""
    if not windows:
        return shlex.quote(word)
    return f'"{word}"' if not word or re.search(r"\s", word) else word


def parse_launch_options(text):
    """Steam-style options -> (env, proton_override, wrapper_cmd, game_args). Raises ValueError."""
    env, rest = {}, []
    for token in split_words(text):
        if not rest and ENV_TOKEN.match(token):
            key, value = token.split("=", 1)
            env[key] = os.path.expanduser(value)
        else:
            rest.append(token)

    proton_override = None
    for i, token in enumerate(rest):
        if os.path.basename(token) == "proton" and rest[i + 1:i + 2] == ["run"]:
            proton_override = Path(os.path.expanduser(token))
            del rest[i:i + 2]
            break

    if "%command%" in rest:
        i = rest.index("%command%")
        return env, proton_override, rest[:i], rest[i + 1:]
    return env, proton_override, [], rest


def _quote(token):
    """One launch-option word for the text field: KEY=value keeps its name bare (X='a b', not 'X=a b')."""
    if ENV_TOKEN.match(token):
        key, value = token.split("=", 1)
        return f"{key}={quote_word(value) if value else ''}"
    return quote_word(token)


def merge_options(current, fix):
    """current launch options with fix added (Diagnose → Apply): fix's KEY=value replace the same key or join
    the others, and its game arguments (after %command%) are added once. Raises ValueError on bad quoting."""
    def split(text):
        tokens = split_words(text)
        n = 0
        while n < len(tokens) and ENV_TOKEN.match(tokens[n]):
            n += 1
        return tokens[:n], tokens[n:]
    env, rest = split(current)
    fix_env, fix_rest = split(fix)
    keys = [t.split("=", 1)[0] for t in env]
    for token in fix_env:
        key = token.split("=", 1)[0]
        if key in keys:
            env[keys.index(key)] = token
        else:
            env.append(token)
            keys.append(key)
    if "%command%" in fix_rest:              # a wrapper goes before %command%, game arguments after it
        at = fix_rest.index("%command%")
        wrapper, args = fix_rest[:at], fix_rest[at + 1:]
    else:
        wrapper, args = [], fix_rest
    if "%command%" not in rest and (wrapper or not rest and "%command%" in fix_rest):
        rest = ["%command%"] + rest          # options without %command% are all game arguments
    if wrapper:
        at = rest.index("%command%")
        if not any(rest[j:j + len(wrapper)] == wrapper for j in range(at)):
            rest = wrapper + rest
    if args and not any(rest[j:j + len(args)] == args for j in range(len(rest))):
        rest += args                         # as one piece: "-h 1280" keeps its value
    return " ".join(_quote(t) for t in env + rest)


def expand_template(template, values):
    """Split `template` like a shell would, then replace {name} inside each word.

    Quoting the placeholder ("{game}") works, and a path with spaces or quotes stays one argument.
    Raises ValueError on unbalanced quotes in the template itself."""
    out = []
    for token in split_words(template):
        for key, value in values.items():
            token = token.replace("{" + key + "}", value)
        out.append(token)
    return out


def windows_path(path):
    """Linux path -> the Z:\\ path Wine maps it to. On Windows a path is one already."""
    if WINDOWS:
        return str(path)
    return "Z:" + str(path).replace("/", "\\")


# ----------------------------------------------------------
# Prefixes
# ----------------------------------------------------------

def wine_dir(prefix):
    """The folder Wine uses (WINEPREFIX) for a launcher prefix.

    Normally <prefix>/pfx (Proton layout). A plain Wine prefix given directly (it holds system.reg or
    drive_c and no pfx/) is used as it is."""
    prefix = Path(prefix)
    made = (prefix / "pfx" / "drive_c").is_dir() or (prefix / "pfx" / "system.reg").is_file()   # not just empty
    if not made and ((prefix / "system.reg").is_file() or (prefix / "drive_c").is_dir()):
        return prefix
    return prefix / "pfx"


TOOL_PREFIXES = ("game", "shared", "custom")     # where a tool button's .exe runs: the selected game's prefix, the shared one, or a fixed folder (prefix_dir)


def clean_tool(tool):
    """One tool button as {name, path, args, prefix, delay}; None when it has no program.
    delay: seconds between the tool and the game when the game is launched with the tool.
    game_exe: a file in the game folder to start instead of the game's exe (MTool_Game.exe); dll_overrides:
    WINEDLLOVERRIDES for that start (winmm=n,b;version=n,b); prefix_dir: the prefix folder when prefix is
    "custom"; patched_file: a file in the game folder that exists once the tool has patched the game."""
    if not isinstance(tool, dict):
        return None
    path = str(tool.get("path") or "").strip()
    if not path:
        return None
    prefix = tool.get("prefix") if tool.get("prefix") in TOOL_PREFIXES else "game"
    try:
        delay = min(max(int(tool.get("delay", 5)), 0), 60)
    except (TypeError, ValueError):
        delay = 5
    return {"name": str(tool.get("name") or "").strip() or Path(path).stem, "path": path,
            "args": str(tool.get("args") or "").strip(), "prefix": prefix, "delay": delay,
            "game_exe": str(tool.get("game_exe") or "").strip(),
            "dll_overrides": str(tool.get("dll_overrides") or "").strip(),
            "prefix_dir": str(tool.get("prefix_dir") or "").strip(),
            "patched_file": str(tool.get("patched_file") or "").strip()}


def tool_defaults(path):
    """Suggested {args, game_exe, dll_overrides} for a tool program (MTool patches a game folder with its own
    MTool_Game.exe and loads through winmm/version DLLs; its generated StartWithTool.bat does just this)."""
    if Path(str(path)).name.lower().startswith("mtool") and str(path).lower().endswith(".exe"):
        return {"args": "{tooldir}", "game_exe": "MTool_Game.exe", "dll_overrides": "winmm=n,b;version=n,b",
                "patched_file": "injectPath"}
    return {}


def effective_tool(tool):
    """The tool with its program's suggested settings filled in where the saved button left them empty
    (a button saved before those settings existed still launches an MTool game the right way)."""
    out = dict(tool)
    for key, value in tool_defaults(tool.get("path", "")).items():
        if not out.get(key):
            out[key] = value
    return out


def migrate_tools(ui):
    """ui["tools"] (list of tool buttons) from the old single ui["translator"] button, once. True if changed."""
    if "tools" in ui and isinstance(ui["tools"], list):
        tools = [t for t in map(clean_tool, ui["tools"]) if t]
        changed = tools != ui["tools"]
    else:
        old = clean_tool(ui.get("translator"))
        tools, changed = ([old] if old else []), True
    changed = ui.pop("translator", None) is not None or changed
    ui["tools"] = tools
    return changed


def effective_prefix(mode, exe, options_text, backend, *, shared, dedicated, auto_prefix=None):
    """(prefix folder, overridden_by_launch_options).

    mode: "shared", "auto" or a folder. Launch options win: STEAM_COMPAT_DATA_PATH for Proton,
    WINEPREFIX for System Wine (a trailing /pfx is stripped). On Windows (backend "windows") the game's own
    folder stands in for the prefix: it tells which running programs are this game's."""
    if backend == "windows":
        return (Path(exe).parent if exe else None), False
    try:
        env = parse_launch_options(options_text)[0]
    except ValueError:
        env = {}
    if backend == "wine":
        if env.get("WINEPREFIX"):
            p = Path(env["WINEPREFIX"]).expanduser()
            return (p.parent if p.name == "pfx" else p), True
    elif env.get("STEAM_COMPAT_DATA_PATH"):
        return Path(env["STEAM_COMPAT_DATA_PATH"]).expanduser(), True
    if mode == "shared":
        return Path(shared), False
    if mode == "auto":
        if auto_prefix:
            return Path(auto_prefix), False
        return (dedicated(exe) if exe else None), False
    if not mode:
        return None, False
    return Path(mode), False


def check_prefix_folder(path):
    """Problem text for a folder chosen with "Other folder…", or None when it is usable.

    The folder must be the one that holds pfx/ (or will). Returns (message, suggested folder or None)."""
    path = Path(path)
    if (path / "system.reg").is_file() or (path / "drive_c").is_dir():
        if path.name == "pfx":
            return (tr("This is the inner pfx folder of a prefix. Pick the folder that contains it."), path.parent)
        return (tr("This folder is itself a Wine prefix (Wine, Lutris, Bottles…). Proton would create a new "
                   "empty prefix inside it, and System Wine would use it directly."), None)
    if not path.parent.is_dir():
        return (tr("The folder above it does not exist (unmounted drive?):\n{parent}").format(parent=path.parent), None)
    return None


def prefix_version(prefix):
    """The Proton build that last ran in the prefix (Proton's `version` file), or None."""
    try:
        return (Path(prefix) / "version").read_text(encoding="utf-8", errors="ignore").strip() or None
    except OSError:
        return None


def runtime_version(proton_dir):
    """The version string a Proton build writes into prefixes ("GE-Proton11-11")."""
    try:
        parts = (Path(proton_dir) / "version").read_text(encoding="utf-8", errors="ignore").split()
        return parts[-1] if parts else None
    except OSError:
        return None


def version_key(text):
    """(wine major, family, minor) from a Proton version string, or None if it can't be read.

    GE-Proton11-11 -> (11, 'ge', 11); UMU-Proton-10.0-4 -> (10, 'umu', 0);
    proton-11.0-2e / experimental-11.0-… -> (11, 'valve', 0)."""
    if not text:
        return None
    t = text.lower()
    m = re.search(r"ge-proton(\d+)-(\d+)", t)
    if m:
        return int(m.group(1)), "ge", int(m.group(2))
    m = re.search(r"umu-proton-(\d+)\.(\d+)", t)
    if m:
        return int(m.group(1)), "umu", int(m.group(2))
    m = re.search(r"(?:^|[^a-z])(?:proton|experimental)-(\d+)\.(\d+)", t)
    if m:
        return int(m.group(1)), "valve", int(m.group(2))
    return None


def is_older(runtime, prefix_ver):
    """True when `runtime` is an older build than the one that last updated the prefix."""
    a, b = version_key(runtime), version_key(prefix_ver)
    if not a or not b:
        return False
    if a[0] != b[0]:
        return a[0] < b[0]
    return a[1] == b[1] and a[2] < b[2]


def wineserver_owner(wineserver_exe, protons):
    """Name of the Proton build a running wineserver belongs to, "wine" for system Wine, or None."""
    if not wineserver_exe:
        return None
    exe = str(wineserver_exe)
    for name, d in protons.items():
        try:
            root = str(Path(d).resolve()) + "/"
        except OSError:
            continue
        if exe.startswith(root):
            return name
    if "/files/bin/" in exe or "/dist/bin/" in exe:
        return tr("unknown Proton")
    return "wine"


def latest_ge(protons):
    """Newest real GE-Proton build ("GE-Proton11-11[-x86_64]"); ignores -rc, .bak and other copies."""
    pat = re.compile(r"^GE-Proton(\d+)-(\d+)(-x86_64)?$")
    ge = [(tuple(int(x) for x in m.groups()[:2]), n) for n in protons if (m := pat.match(n))]
    return max(ge)[1] if ge else None


def locale_installed(name, listing):
    """Is locale `name` ("ja_JP.UTF-8") in the output of `locale -a`? (ja_JP.utf8 / ja_JP.UTF-8 spellings)"""
    norm = lambda s: s.strip().lower().replace("-", "")      # noqa: E731
    return norm(name) in {norm(x) for x in listing.splitlines()}


def os_release_ids(path="/etc/os-release"):
    """ID and ID_LIKE of /etc/os-release, lowercase ("linuxmint ubuntu debian")."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return set()
    ids = set()
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key in ("ID", "ID_LIKE"):
            ids.update(value.strip().strip("\"'").lower().split())
    return ids


def install_hint(ids, package):
    """The command that installs `package` on this distro (ids from os_release_ids)."""
    if ids & {"debian", "ubuntu"}:
        return f"sudo apt install {package}"
    if ids & {"fedora", "rhel", "centos"}:
        return f"sudo dnf install {package}"
    if ids & {"arch"}:
        return f"sudo pacman -S {package}"
    if ids & {"suse", "opensuse"}:
        return f"sudo zypper install {package}"
    return tr("install {package} with your distro's package manager").format(package=package)


def jp_locale_hint(ids):
    """How to add ja_JP.UTF-8 on this distro."""
    if ids & {"debian", "ubuntu"}:
        return tr("enable ja_JP.UTF-8 in /etc/locale.gen, then: sudo locale-gen")
    if ids & {"fedora", "rhel", "centos"}:
        return "sudo dnf install glibc-langpack-ja"
    if ids & {"arch"}:
        return tr("uncomment ja_JP.UTF-8 in /etc/locale.gen, then: sudo locale-gen")
    if ids & {"suse", "opensuse"}:
        return "sudo zypper install glibc-locale"
    return tr("add it with your distro's locale tools")


# ----------------------------------------------------------
# Building the command
# ----------------------------------------------------------

def build_windows_launch(exe, s, environ, is_tool=False, tool_args=(), locale_emulator=None):
    """build_launch for Windows: the exe itself, with the launch options around it. The Japanese locale goes
    through Locale Emulator; VR Off points the OpenXR and OpenVR loaders at nothing, as on Linux."""
    exe = Path(exe)
    opt_env, _, wrapper, game_args = parse_launch_options(s.get("launch_options", ""))
    env, notes = dict(environ), []
    if is_tool:
        return {"command": [str(exe), *tool_args], "env": env, "cwd": str(exe.parent), "runtime_label": "Windows",
                "notes": notes, "jp_skipped": "", "error": None}
    if (s.get("vr_mode") or "session") == "off":
        env.update(VR_BLOCK)
    env.update(opt_env)
    command = [str(exe), *game_args, *tool_args]
    skipped = ""
    if s.get("jp_locale"):
        if architecture(exe) == "x64":
            skipped = "64-bit game"
            notes.append(tr("Japanese locale skipped: Locale Emulator only runs 32-bit games"))
        elif locale_emulator and Path(locale_emulator).is_file() and not (
                Path(locale_emulator).with_name("LECommonLibrary.dll").is_file()):      # its installer writes it
            skipped = "LEInstaller.exe was never opened"
            notes.append(tr("Japanese locale skipped: open LEInstaller.exe in Locale Emulator's folder once, then try again"))
        elif locale_emulator and Path(locale_emulator).is_file():
            # LEProc joins its arguments again without quotes, so words with spaces bring their own
            command = [str(locale_emulator), str(exe), *(quote_word(a, windows=True) for a in command[1:])]
        else:
            skipped = "Locale Emulator is not set up"
            notes.append(tr("Japanese locale skipped: choose Locale Emulator in Settings → Folders & tools"))
    return {"command": wrapper + command, "env": env, "cwd": str(exe.parent), "runtime_label": "Windows",
            "notes": notes, "jp_skipped": skipped, "error": None}


def build_launch(exe, s, backend, protons, prefix, environ, *, is_tool=False, tool_args=(),
                 steam_dir, openvr_runtime, openxr_json, proton_log_dir, gamescope_args=None,
                 screen_size=None, which=shutil.which, locale_emulator=None):
    """Everything needed to start `exe`, without starting it.

    s: the game's settings (runtime, launch_options, gamescope, nvapi_off, jp_locale, proton_log,
    vr_mode, vr_wow64). For tools (is_tool) the game's wrapper, arguments, Gamescope, VR, locale and
    Proton log are left out, but its Proton override, WoW64 mode and WINE*/PROTON* options are kept so
    the tool runs with the same Wine as the game in the same prefix.

    Returns a dict: command, env, cwd, runtime_label, notes (list), error (str or None).
    Raises ValueError for unparsable launch options."""
    if backend == "windows":
        return build_windows_launch(exe, s, environ, is_tool, tool_args, locale_emulator)
    exe = Path(exe)
    prefix = Path(prefix)
    opt_env, proton_override, wrapper, game_args = parse_launch_options(s.get("launch_options", ""))
    notes = []
    vr_mode = s.get("vr_mode") or "off"
    wow64 = vr_mode not in ("off", "session") and s.get("vr_wow64")
    if is_tool:
        wrapper, game_args = [], []
        opt_env = {k: v for k, v in opt_env.items()      # the prefix is the tool's own choice, given as `prefix`
                   if TOOL_ENV.match(k) and k not in ("WINEPREFIX", "STEAM_COMPAT_DATA_PATH")}
        s = {**s, "gamescope": False, "jp_locale": False, "proton_log": False}
        vr_mode = "session"

    env = dict(environ)
    if ORIGINAL_QT_QPA is None:
        env.pop("QT_QPA_PLATFORM", None)
    else:
        env["QT_QPA_PLATFORM"] = ORIGINAL_QT_QPA

    env.pop("PROTON_DISABLE_NVAPI", None)
    if s.get("nvapi_off"):
        env["PROTON_DISABLE_NVAPI"] = "1"
    if s.get("jp_locale"):
        env["LANG"] = env["LC_ALL"] = "ja_JP.UTF-8"
    if s.get("proton_log"):
        env["PROTON_LOG"] = "1"

    if wow64:
        env["PROTON_USE_WOW64"] = "1"
    if vr_mode == "off":
        env.update(VR_BLOCK)                 # the desktop session's VR setup stays out of the game
    elif vr_mode == "xrizer" and not openvr_runtime or vr_mode in ("openxr", "openxr_oculus") and not openxr_json:
        notes.append(tr("VR runtime not set up (Settings → Folders): the desktop VR setup is used"))
    elif vr_mode == "xrizer":
        env["VR_OVERRIDE"] = str(openvr_runtime)
    elif vr_mode in ("openxr", "openxr_oculus"):
        env["XR_RUNTIME_JSON"] = str(openxr_json)
        if vr_mode == "openxr_oculus":
            env["XR_SPOOF_RUNTIME_NAME"] = "Oculus"

    if backend == "wine":
        wine = which("wine")
        if not wine:
            return {"error": tr("'wine' is not in PATH.")}
        if vr_mode not in ("off", "session"):
            notes.append(tr("VR modes need Proton (System Wine has no VR bridge)"))
        command = [wine, str(exe)]
        runtime_label = "System Wine"
    else:
        proton = proton_override or (Path(protons[backend]) / "proton" if backend in protons else None)
        if proton is None or not Path(proton).is_file():
            return {"error": tr("Missing Proton: {value}").format(value=proton or backend)}
        command = [str(proton), "run", str(exe)]
        runtime_label = Path(proton).parent.name

    env.update(opt_env)                      # launch options win over the checkboxes

    if backend == "wine":
        for key in ("STEAM_COMPAT_DATA_PATH", "STEAM_COMPAT_CLIENT_INSTALL_PATH"):
            env.pop(key, None)
        if "WINEPREFIX" not in opt_env:
            env["WINEPREFIX"] = str(wine_dir(prefix))
        # Proton prefixes keep their saves under users/steamuser; System Wine would use users/$USER.
        if (Path(env["WINEPREFIX"]) / "drive_c" / "users" / "steamuser").is_dir():
            env.setdefault("WINEUSERNAME", "steamuser")
    else:
        env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_dir)
        env["STEAM_COMPAT_DATA_PATH"] = str(prefix)        # holds the launch options' one; never an inherited one
        env.pop("WINEPREFIX", None)

    # Proton writes no log without SteamGameId; also when PROTON_LOG came from the launch options.
    if env.get("PROTON_LOG") not in (None, "", "0") and backend != "wine":
        env.setdefault("PROTON_LOG_DIR", str(proton_log_dir))
        env.setdefault("SteamGameId", "0")

    # Mod loaders next to the game: Wine's builtin DLL would hide the proxy DLL (Doorstop, MelonLoader).
    game_dir = exe.parent
    proxies = []
    if (game_dir / "doorstop_config.ini").is_file() or (game_dir / ".doorstop_version").is_file():
        proxies += [n for n in ("winhttp", "version", "winmm") if (game_dir / f"{n}.dll").is_file()]
    if (game_dir / "MelonLoader").is_dir() and (game_dir / "version.dll").is_file():
        proxies.append("version")
    if proxies and not is_tool:
        overrides = env.get("WINEDLLOVERRIDES", "")
        names = {n.strip().lower() for part in overrides.split(";") for n in part.split("=")[0].split(",")}
        add = [f"{n}=n,b" for n in dict.fromkeys(proxies) if n not in names]
        if add:
            env["WINEDLLOVERRIDES"] = ";".join(x for x in [overrides, *add] if x)

    command = wrapper + command + game_args + list(tool_args)

    if s.get("gamescope"):
        if any(os.path.basename(t) == "gamescope" for t in wrapper):
            notes.append(tr("Gamescope checkbox skipped: the launch options already start gamescope"))
        elif not which("gamescope"):
            return {"error": tr("'gamescope' is not in PATH.")}
        else:
            if gamescope_args:
                args = list(gamescope_args)
            else:
                w, h = screen_size or (1920, 1080)
                args = ["-f", "-W", str(w), "-H", str(h)]
            command = ["gamescope", *args, "--"] + command

    return {"command": command, "env": env, "cwd": str(game_dir), "runtime_label": runtime_label,
            "notes": notes, "error": None}


# ----------------------------------------------------------
# Unity mod loaders (BepInEx + XUnity AutoTranslator)
# ----------------------------------------------------------

def pe_file_version(path, key="FileVersion"):
    """FileVersion (or another `key`) string from a Windows DLL's version resource, or None."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    key = key.encode("utf-16-le") + b"\0\0"
    i = data.find(key)
    if i < 0:
        return None
    i += len(key)
    while i < len(data) - 1 and data[i:i + 2] == b"\0\0":
        i += 2
    end = i
    while end < len(data) - 1 and data[end:end + 2] != b"\0\0":
        end += 2
    try:
        text = data[i:end].decode("utf-16-le").strip()
    except UnicodeDecodeError:
        return None
    return text or None


def version_tuple(text):
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4]) or None


def bepinex_version(dll):
    """BepInEx 6 test builds all have FileVersion 6.0.0.0; the build number is only in ProductVersion."""
    product = (pe_file_version(dll, "ProductVersion") or "").split("+")[0]
    return product if "-be." in product else pe_file_version(dll)


def il2cpp_metadata_version(game_dir):
    """Version of a Unity IL2CPP game's global-metadata.dat; 0 = encrypted or changed, None = no such file."""
    game_dir = Path(game_dir)
    files = sorted(game_dir.glob("*/il2cpp_data/Metadata/global-metadata.dat"),       # <exe name>_Data before leftovers
                   key=lambda f: not (game_dir / (f.parents[2].name.removesuffix("_Data") + ".exe")).is_file())
    for file in files:
        try:
            with open(file, "rb") as f:
                head = f.read(8)
        except OSError:
            continue
        return int.from_bytes(head[4:], "little") if head[:4] == b"\xaf\x1b\xb1\xfa" else 0
    return None


def readable_metadata(root):
    """(lowest, highest) metadata version the BepInEx in `root` can read, from its own error text, or None."""
    try:
        data = (Path(root) / "BepInEx" / "core" / "LibCpp2IL.dll").read_bytes()
    except OSError:
        return None
    text = "We support ".encode("utf-16-le")
    i = data.find(text)
    if i < 0:
        return None
    i += len(text)
    m = re.match(r"(\d+)-(\d+)", data[i:i + 32].decode("utf-16-le", "replace"))
    return (int(m[1]), int(m[2])) if m else None


def package_too_old(key, package, game_dir):
    """The package in the tools folder cannot read this game, and the official one is newer and can."""
    if key not in UNITY_PACKAGES or UNITY_PACKAGES[key][4] != "bepinex6-il2cpp":
        return False
    found, reads = il2cpp_metadata_version(game_dir), readable_metadata(package)
    if not found or not reads or not reads[1] < found <= IL2CPP_READS_UP_TO:
        return False
    own = readable_metadata(game_dir)
    if own and own[0] <= found <= own[1]:
        return False
    have = version_tuple(bepinex_version(Path(package) / PACKAGE_VERSION_DLL["bepinex6-il2cpp"]))
    return have is not None and have < version_tuple(UNITY_PACKAGES[key][0].split()[1])


def package_kind(root):
    """What a BepInEx or XUnity package folder contains: 'bepinex5', 'bepinex6-il2cpp', 'bepinex6-mono',
    'xunity-mono', 'xunity-il2cpp' or None."""
    root = Path(root)
    core = root / "BepInEx" / "core"
    if (core / "BepInEx.Unity.IL2CPP.dll").is_file():
        return "bepinex6-il2cpp"
    if (core / "BepInEx.Unity.Mono.dll").is_file():
        return "bepinex6-mono"
    if (core / "BepInEx.Preloader.dll").is_file() and (core / "BepInEx.dll").is_file():
        return "bepinex5"
    plug = root / "BepInEx" / "plugins" / "XUnity.AutoTranslator"
    if (plug / "XUnity.AutoTranslator.Plugin.BepInEx-IL2CPP.dll").is_file():
        return "xunity-il2cpp"
    if (plug / "XUnity.AutoTranslator.Plugin.BepInEx.dll").is_file():
        return "xunity-mono"
    return None


def loader_info(game_dir):
    """What is already installed in a game folder."""
    game_dir = Path(game_dir)
    kind = package_kind(game_dir) if (game_dir / "BepInEx" / "core").is_dir() else None
    core = game_dir / "BepInEx" / "core"
    dll = {"bepinex5": "BepInEx.dll", "bepinex6-il2cpp": "BepInEx.Core.dll",
           "bepinex6-mono": "BepInEx.Core.dll"}.get(kind)
    plug = game_dir / "BepInEx" / "plugins" / "XUnity.AutoTranslator" / "XUnity.AutoTranslator.Plugin.Core.dll"
    return {
        "bepinex": kind,
        "bepinex_version": bepinex_version(core / dll) if dll else None,
        "melonloader": (game_dir / "MelonLoader").is_dir(),
        "xunity_version": pe_file_version(plug) if plug.is_file() else None,
    }


PACKAGE_VERSION_DLL = {"bepinex5": "BepInEx/core/BepInEx.dll", "bepinex6-il2cpp": "BepInEx/core/BepInEx.Core.dll",
                       "bepinex6-mono": "BepInEx/core/BepInEx.Core.dll"}
XUNITY_CORE = "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.Core.dll"


def plan_unity_install(game_dir, unity_type, bepinex_pkg, xunity_pkg):
    """Decide what to copy. Returns {"error": str} or {"copy": [package dirs], "skipped": [notes]}."""
    want_bie = "bepinex6-il2cpp" if unity_type == "il2cpp" else "bepinex5"
    want_xu = "xunity-il2cpp" if unity_type == "il2cpp" else "xunity-mono"
    got_bie, got_xu = package_kind(bepinex_pkg), package_kind(xunity_pkg)
    if got_bie != want_bie:
        return {"error": tr("The BepInEx package for {upper} games is wrong or "
                            "missing.\n\n{bepinex_pkg}\ncontains: {value}; needed: {want_bie}."
                         ).format(upper=unity_type.upper(), bepinex_pkg=bepinex_pkg, value=got_bie or tr('no BepInEx'), want_bie=want_bie)}
    if got_xu != want_xu:
        return {"error": tr("The XUnity package for {upper} games is wrong or "
                            "missing.\n\n{xunity_pkg}\ncontains: {value}; needed: {want_xu}."
                         ).format(upper=unity_type.upper(), xunity_pkg=xunity_pkg, value=got_xu or tr('no XUnity'), want_xu=want_xu)}
    have = loader_info(game_dir)
    if have["melonloader"]:
        return {"error": tr("This game already uses MelonLoader. BepInEx next to it would load a second mod "
                            "loader, so nothing was installed.")}
    copy, skipped = [], []
    if have["bepinex"] and have["bepinex"] != want_bie:
        return {"error": tr("This game already has a different BepInEx ({bepinex}, {value}); the package is "
                            "{want_bie}. Nothing was installed."
                         ).format(bepinex=have['bepinex'], value=have['bepinex_version'] or tr('unknown version'), want_bie=want_bie)}
    pkg_v = bepinex_version(Path(bepinex_pkg) / PACKAGE_VERSION_DLL[want_bie])
    if have["bepinex"] and version_tuple(have["bepinex_version"]) and version_tuple(pkg_v) \
            and version_tuple(have["bepinex_version"]) >= version_tuple(pkg_v):
        skipped.append(tr("BepInEx {bepinex_version} already installed (package: {pkg_v}), kept"
                       ).format(bepinex_version=have['bepinex_version'], pkg_v=pkg_v))
    else:
        copy.append(Path(bepinex_pkg))
    if unity_type == "il2cpp":
        found = il2cpp_metadata_version(game_dir)
        reads = readable_metadata(bepinex_pkg if copy else game_dir)
        if found == 0 and copy:
            return {"error": tr("This game's IL2CPP data is encrypted or changed, so BepInEx cannot read it and "
                                "the game may not start with it. Nothing was installed.")}
        if found and reads and not reads[0] <= found <= reads[1]:
            return {"error": tr("This game's IL2CPP data has version {found}, but BepInEx {value} only reads "
                                "{low}-{high}. The game may not start with it, so nothing was installed."
                             ).format(found=found, value=pkg_v if copy else have["bepinex_version"],
                                      low=reads[0], high=reads[1])}
    xu_v = pe_file_version(Path(xunity_pkg) / XUNITY_CORE)
    if have["xunity_version"] and version_tuple(xu_v) and \
            version_tuple(have["xunity_version"]) >= version_tuple(xu_v):
        skipped.append(tr("XUnity {xunity_version} already installed (package: {xu_v}), kept"
                       ).format(xunity_version=have['xunity_version'], xu_v=xu_v))
    else:
        copy.append(Path(xunity_pkg))
    return {"copy": copy, "skipped": skipped, "have": have, "versions": (pkg_v, xu_v)}


# Official packages for the Unity Translator, checked by SHA-256 (2026-11-11). Folder names inside the
# Unity tools folder: BepInEx/<key> and XUnity / XUnity-IL2CPP.
UNITY_PACKAGES = {
    "mono-x64": ("BepInEx 5.4.23.6 (Mono, 64-bit)", "BepInEx/mono-x64",
                 "https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x64_5.4.23.6.zip",
                 "6c57a714a892efb4e9e1fef63d608a3391f30ec984031c465404e4ee381a0755", "bepinex5"),
    "mono-x86": ("BepInEx 5.4.23.6 (Mono, 32-bit)", "BepInEx/mono-x86",
                 "https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x86_5.4.23.6.zip",
                 "a4024dafaca5d3784097e34b3c2921415030c0b461e52f30053ed8914be9622d", "bepinex5"),
    "il2cpp-x64": ("BepInEx 6.0.0-be.794 (IL2CPP, 64-bit)", "BepInEx/il2cpp-x64",
                   "https://builds.bepinex.dev/projects/bepinex_be/794/"
                   "BepInEx-Unity.IL2CPP-win-x64-6.0.0-be.794%2B54792c7.zip",
                   "0db23e255f957d8c8e1eb5fa4c3a02487b14b9440eb2864abf30e9ec76ca1f60", "bepinex6-il2cpp"),
    "xunity-mono": ("XUnity AutoTranslator 5.6.3.1 (BepInEx 5)", "XUnity",
                    "https://github.com/bbepis/XUnity.AutoTranslator/releases/download/v5.6.3.1/"
                    "XUnity.AutoTranslator-BepInEx-5.6.3.1.zip",
                    "6c3ff03aafe9708f25c2115c0c04c255b6a9d88e716896ae7bacb590a8777609", "xunity-mono"),
    "xunity-il2cpp": ("XUnity AutoTranslator 5.6.3.1 (BepInEx 6 IL2CPP)", "XUnity-IL2CPP",
                      "https://github.com/bbepis/XUnity.AutoTranslator/releases/download/v5.6.3.1/"
                      "XUnity.AutoTranslator-BepInEx-IL2CPP-5.6.3.1.zip",
                      "f1d4d3151a061edfcda815e4472fe1f1de8756bdc23708c9b5ebb9bfe736fb1f", "xunity-il2cpp"),
}


IL2CPP_READS_UP_TO = 108          # newest metadata version the il2cpp-x64 package above can read


def fetch_unity_package(key, tools_dir, cache_dir, opener=None, replace=False):
    """Download one official package (checked), unpack it into tools_dir and check what it contains.
    Returns the package folder. An existing folder is left alone (it may be the user's own); with `replace` it is
    renamed to "<name>.old-<time>" and the new one takes its place."""
    label, sub, url, sha, kind = UNITY_PACKAGES[key]
    target = Path(tools_dir) / sub
    if target.is_dir() and not replace:
        return target
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    archive = download_checked(url, Path(cache_dir) / url.rsplit("/", 1)[1].replace("%2B", "+"), sha256=sha,
                               opener=opener, timeout=120)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        if package_kind(tmp) != kind:
            raise RuntimeError(tr("{label}: the download does not contain the expected files").format(label=label))
        (tmp / "SOURCE.txt").write_text(f"{label}\n{url}\nsha256 {sha}\n", encoding="utf-8")
        old = None
        if target.is_dir():
            old = target.with_name(f"{target.name}.old-{datetime.now():%Y%m%d-%H%M%S}")
            target.rename(old)
        try:
            tmp.rename(target)
        except OSError:
            if old:
                old.rename(target)
            raise
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return target


BACKUP_DIR_NAME = ".chira-unity-backup"


def install_packages(game_dir, packages, now=None):
    """Copy package folders into the game folder. Every file that gets overwritten is backed up first
    and a manifest lists all copied files, so `restore_install` can undo it. Returns the backup folder."""
    game_dir = Path(game_dir)
    stamp = datetime.fromtimestamp(now or time.time()).strftime("%Y%m%d-%H%M%S")
    backup = game_dir / BACKUP_DIR_NAME / stamp
    n = 1
    while backup.exists():
        backup = game_dir / BACKUP_DIR_NAME / f"{stamp}-{n}"
        n += 1
    files = []
    for pkg in packages:
        pkg = Path(pkg)
        for src in sorted(pkg.rglob("*")):
            if src.is_dir() or src.name == "SOURCE.txt":
                continue
            rel = src.relative_to(pkg)
            files.append((src, rel))
    manifest = {"created": [], "replaced": [], "dirs": [], "packages": [str(p) for p in packages]}
    backup.mkdir(parents=True)
    # Back up everything first; copy only when all backups exist.
    root = game_dir.resolve()
    for src, rel in files:                    # nothing is copied unless every file can go in, and out again
        target = game_dir / rel
        if target.is_dir():
            raise OSError(tr("A folder is in the way of {rel}").format(rel=rel))
        if any((game_dir / parent).is_file() for parent in rel.parents[:-1]):
            raise OSError(tr("A file is in the way of the folder for {rel}").format(rel=rel))
        if root not in target.resolve().parents:
            raise OSError(tr("{rel} goes through a link out of the game folder, so the install could not be "
                             "undone").format(rel=rel))
    for src, rel in files:
        target = game_dir / rel
        if target.is_file():
            dst = backup / "files" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, dst)
            manifest["replaced"].append(str(rel))
        elif not target.exists():
            manifest["created"].append(str(rel))
        for parent in reversed(rel.parents[:-1]):
            if not (game_dir / parent).exists() and str(parent) not in manifest["dirs"]:
                manifest["dirs"].append(str(parent))
    # The list goes to disk before the first copy: an install that stops halfway can be undone too.
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    for src, rel in files:
        target = game_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
    return backup


def list_backups(game_dir):
    root = Path(game_dir) / BACKUP_DIR_NAME
    try:
        return sorted((d for d in root.iterdir()
                       if (d / "manifest.json").is_file() and not d.name.endswith(".restored")), reverse=True)
    except OSError:
        return []


def _check_manifest(game_dir, backup, manifest):
    """The manifest lies in the game folder, so a downloaded game can bring its own: every name in it must
    stay inside the game folder, also after following links. Raises ValueError before anything is touched."""
    root = game_dir.resolve()

    def check(path, rel):
        if Path(rel).is_absolute() or ".." in Path(rel).parts or root not in path.resolve().parents:
            raise ValueError(tr("This backup is damaged or was not made by Chira: it points outside the game "
                                "folder ({rel}). Nothing was changed."
                             ).format(rel=rel))

    try:
        for key in ("created", "replaced", "dirs"):
            for rel in manifest[key]:
                check(game_dir / rel, rel)
        for rel in manifest["replaced"]:
            check(backup / "files" / rel, rel)
    except (KeyError, TypeError) as error:
        raise ValueError(tr("This backup's file list is damaged. Nothing was changed.")) from error


def restore_install(game_dir, backup):
    """Undo one install: delete the files it created, put back the files it replaced."""
    game_dir, backup = Path(game_dir), Path(backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    _check_manifest(game_dir, backup, manifest)
    for rel in manifest["created"]:
        (game_dir / rel).unlink(missing_ok=True)
    for rel in manifest["replaced"]:
        src = backup / "files" / rel
        dst = game_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for rel in sorted(manifest["dirs"], key=lambda r: -len(Path(r).parts)):
        try:
            (game_dir / rel).rmdir()          # only if empty: files the game made since stay
        except OSError:
            pass
    shutil.move(str(backup), str(backup.with_name(backup.name + ".restored")))
    return manifest


# ----------------------------------------------------------
# Checked downloads
# ----------------------------------------------------------

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download_checked(url, file, sha256=None, size=None, opener=None, timeout=60):
    """Download url to file (atomically) and check its size and SHA-256. A cached file that fails the
    check is deleted and downloaded again. Raises RuntimeError when the download is incomplete or wrong."""
    file = Path(file)
    if file.is_file():
        if (size is None or file.stat().st_size == size) and (sha256 is None or sha256_file(file) == sha256):
            return file
        file.unlink()
    import urllib.request
    opener = opener or urllib.request.urlopen
    tmp = file.with_name(f".{file.name}.part-{os.getpid()}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    try:
        with opener(request, timeout=timeout) as r, open(tmp, "wb") as out:
            expected = r.headers.get("Content-Length") if hasattr(r, "headers") else None
            shutil.copyfileobj(r, out)
        got = tmp.stat().st_size
        if expected and expected.isdigit() and got != int(expected):
            raise RuntimeError(tr("Download incomplete ({got} of {expected} bytes)"
                               ).format(got=got, expected=expected))
        if size is not None and got != size:
            raise RuntimeError(tr("Unexpected size ({got} bytes, expected {size})").format(got=got, size=size))
        if sha256 is not None and sha256_file(tmp) != sha256:
            raise RuntimeError(tr("Checksum mismatch: the file on the server changed or is damaged"))
        tmp.replace(file)
    finally:
        tmp.unlink(missing_ok=True)
    return file


def extract_once(archive, target):
    """Unzip into target atomically: a half-finished extraction is never reused."""
    target = Path(target)
    if target.is_dir() and (target / ".complete").is_file():
        return target
    if target.exists():
        shutil.rmtree(target)
    tmp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        (tmp / ".complete").write_text("ok")
        tmp.rename(target)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return target
