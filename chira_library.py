"""Game library: storage, folder scanning and display names."""

import functools
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from chira_settings import P, HOME, CONFIG_DIR, DATA_DIR, replace_file
from chira_i18n import tr
from chira_log import note_error

LIBRARY_FILE = CONFIG_DIR / "library.json"
HISTORY_FILE = CONFIG_DIR / "history.json"
COVER_DIR = DATA_DIR / "covers"

# A game's history: what History shows, and what comes back when a removed game is added again.
PLAY_FIELDS = ("first_played", "last_played", "play_count", "play_seconds", "play_days")
KEPT_FIELDS = PLAY_FIELDS + ("rating", "notes", "status", "tags")     # a game with none isn't worth a record
RESTORED_FIELDS = KEPT_FIELDS + ("cover_user_set", "cover_guess", "cover_rejected")
RECORD_FIELDS = RESTORED_FIELDS + ("path", "name", "custom_name", "group", "engine", "added")

# Folders never searched for game exes.
SKIP_DIRS = {
    "drive_c", "dosdevices", "_commonredist", "commonredist", "redist", "installs",
    "__macosx", "bepinex", "managed", "engine", "reipatcher", "www", "js", "locales",
    "node_modules", "swiftshader", "plugin", "plugins", "savedata", "save", "save_mtool",
    "audio", "img", "movies", "fonts", "lib", "renpy", "translators", "pfx",
    "prefixes", "game-prefixes", "tools", "unitytools", "unity-tools",
}
# Exes that are never the game itself. Each word must stand on its own in the lower-case exe name
# (start, or after a non-letter; not followed by a letter), so "Setup.exe" and "unins000.exe" are skipped
# but a game called "Setupper.exe" is not.
SKIP_EXE = (
    "unitycrashhandler", "notification_helper", "nwjc", "crashpad", "unins", "setup",
    "vc_redist", "vcredist", "dxsetup", "dxwebsetup", "mtool_", "reipatcher",
    "ue4prereq", "crashreportclient", "easyanticheat", "chromedriver", "payload",
    "エンジン設定", "python", "pythonw", "zsync", "7z", "7za", "7zg", "winecfg",
)
_SKIP_EXE_RE = re.compile("|".join(
    r"(?:^|(?<=[^a-z]))" + re.escape(w) + (r"(?![a-z])" if w[-1].isascii() and w[-1].isalpha() else "")
    for w in SKIP_EXE))


def skip_exe(filename):
    return _SKIP_EXE_RE.search(Path(filename).stem.lower()) is not None
GENERIC_NAMES = {"game", "gamepro", "player", "nw", "bin", "bin_pro", "bin pro", "data", "win64",
                 "windows", "pc", "en", "eng", "english", "x64", "x86", "64bit", "32bit",
                 "release", "build", "app"}
# Folder names that say nothing either: "build2", "New folder", "Game 1", "3" (but 2048 is a game)
NO_NAME = re.compile(r"(?:new folder|build|version|ver|release|game|patch|update)[\s_-]*\d*|\d{0,2}", re.I)
# Exe names that say nothing about the game (engines' default names).
GENERIC_EXES = {"rpg rt", "rpgvxace", "rpgvx", "rpg_rt", "start", "launcher", "play", "run", "main", "nw"}
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# ----------------------------------------------------------
# Names
# ----------------------------------------------------------

JAPANESE_TEXT = re.compile(r"[぀-ヿ㐀-鿿]")


def clean_name(text):
    s = text
    s = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）", " ", s)   # [Ryuugames] 【English】 (EN) （ver1.00）
    s = re.sub(r"(?<![A-Za-z0-9])RY-(?:RJ|RA)?\d+", " ", s, flags=re.I)  # RY-RJ01000006, RY-3700350
    s = re.sub(r"[\w-]+\.(?:com|info|net|org|to|me|io)(?![A-Za-z])", " ", s)  # otomi-games.com
    s = re.sub(r"(?<![A-Za-z0-9])(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{8}(?![A-Za-z0-9])", " ", s)  # K6JJINS0
    s = re.sub(r"(?<![A-Za-z0-9])(?:RJ|RA|VJ|BJ)\d{6,8}(?!\d)", " ", s, flags=re.I)  # DLsite codes
    s = re.sub(r"\s+gm[5-8]$", " ", s, flags=re.I)        # GameMaker builds: "herocore gm5", "castle gm7"
    s = re.sub(r"(?<=\d)\s+pc\s*$", " ", s, flags=re.I)              # "… v1.0 PC"
    s = re.sub(r"(?:(?<=[\s_\-])|^)v(?:er)?[ ._]?\d+(?:[._]\d+)*\w*", " ", s, flags=re.I)  # v1.0.3, _V26.09.16
    s = re.sub(r"(?<![A-Za-z])\d{6,8}(?![A-Za-z])", " ", s)          # bare Steam ids
    # Release tags only at the end ("Game_Name-EN-Uncen"), so real words stay ("Eng Kingdom", "Demo Disc").
    tag = (r"(?:EN|ENG|English|eng-uncen|uncen(?:sored)?|Pre-patched|Translated|Repack|64bit|32bit|"
           r"Cracked|Export|Demo|Ver|windows|win(?:64|32)?|x64|x86|linux|trial|dlsite(?:[\s_-]+trial)?|"
           r"GOTY(?:[\s_-]+Edition)?|(?:Demo|Full|Trial)[\s_-]+Version|o?v\d+(?:\.\d+)+|体験版|製品版|完全版)")
    s = re.sub(r"(?<=\d)(?:win|linux)(?:64|32)?$", "", s, flags=re.I)  # RimWorld1-5-4104Win64
    s = re.sub(r"(?<=[^\W\d_])\d+(?:-\d+){2,}$", " ", s)
    while True:
        new = re.sub(r"[\s_\-.]+" + tag + r"[\s_\-.]*$", " ", s, flags=re.I)
        new = re.sub(r"[_\-.]+pc[\s_\-.]*$", " ", new, flags=re.I)      # "our-life-pc", not "Get Out of My PC"
        if new == s:
            break
        s = new
    s = re.sub(r"\s*\+\s*DLCs?\b", " ", s, flags=re.I)              # "+ DLC"
    s = s.strip(" _-–—")
    s = re.sub(r"(?<=[^\W\d_])\d+(?:[._]\d+)+$", " ", s)             # Stealth1_0_5, 試験1.4
    s = re.sub(r"[\s_-]\d+(?:[._ ]\d+)+$", " ", s)                   # trailing 1.2.0 / 1 40 / -1.4
    if JAPANESE_TEXT.search(s):                  # uploader tags after a Japanese title: "…遊び sh hj"
        s = re.sub(r"(?:\s+[a-z]{1,4}){1,3}\s*$", "", s)
    s = re.sub(r"[_]+", " ", s)
    s = re.sub(r"\s*-\s*$|^\s*-\s*", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -._–—~:")
    return s


def title_name(title):
    """Site title -> library name: no tags/codes/versions, "A ~B~" -> "A - B"."""
    s = clean_name(re.sub(r"[～〜]", "~", title or ""))
    s = re.sub(r"\s*~\s*([^~]+?)\s*~?\s*$", r" - \1", s)
    return re.sub(r"\s+", " ", s).strip(" -~")


# User rules (Settings → Name cleanup rules…): [{"find": regex, "replace": text, "on": bool}], applied after
# the built-in cleaning to every name the user did not type themselves.
NAME_RULES = []


def apply_name_rules(name, rules=None):
    for rule in NAME_RULES if rules is None else rules:
        if not rule.get("on", True) or not rule.get("find"):
            continue
        try:
            name = re.sub(rule["find"], rule.get("replace", ""), name)
        except re.error:
            continue
    name = re.sub(r"\s+", " ", name).strip()
    return name


def entry_name(entry, group_dir=None):
    """Name for an entry the user never renamed: site title if known, else folder name."""
    if entry.get("site_name"):
        name = apply_name_rules(title_name(entry["site_name"]))
        if len(name) >= 2:
            return name
    return display_name(entry["path"], group_dir)


def says_nothing(name):
    return name.lower() in GENERIC_NAMES or NO_NAME.fullmatch(name) is not None


def squash(text):
    return re.sub(r"[\W_]+", "", text).lower()


def split_words(text):
    """GoldenCatPrincess -> Golden Cat Princess"""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


RELEASE_WORD = re.compile(r"v?\d+(?:[._]\d+)+\w*|(?:demo|trial|full|standard|version|steam)+|ea\d*", re.I)


def corrected_name(name, exe):
    """name (from the folder), written as the title in the game's files or the exe name writes it, when that
    clearly is the same game: the same letters, the same letters and then release words ("… 2.0.0 steam"), or
    initials ("GCP", Golden Cat Princess). A folder that says nothing takes the title as it is."""
    titles = [apply_name_rules(title_name(t)) for t in game_titles(exe)]
    if says_nothing(name) or name.lower() in GENERIC_EXES:
        return next((t for t in titles if len(t) >= 2), name)
    for title in titles + [clean_name(Path(exe).stem)]:
        title = re.sub(r"\s+v?\d+(?:\.\d+)+\w*$", "", title, flags=re.I)
        for known in (title, re.split(r"\s*[:：~]|\s[-–—]\s", title)[0].strip()):
            key = squash(known)
            if len(key) < 3 or says_nothing(known):
                continue
            end = next((i for i in range(1, len(name) + 1) if squash(name[:i]) == key), None)
            if end is not None:
                rest = re.split(r"[\s_-]+", name[end:].strip(" _-"))
                if rest == [""] or all(RELEASE_WORD.fullmatch(word) for word in rest):
                    own = name if rest == [""] else name[:end]
                    if split_words(known).count(" ") == own.count(" "):          # "moonlit shrine", MoonlitShrine.exe
                        known = split_words(known)
                    more = known.count(" ") - own.count(" ")
                    better = more > 0 or more == 0 and own == own.lower() and known != known.lower()
                    same_words = known.count(" ") == own.count(" ") > 0 and "'" in known.replace("’", "'")
                    return known if better or same_words else own
            words = split_words(known).split()
            if len(words) >= 3 and " " not in name and "".join(w[0] for w in words).lower() == name.lower():
                return " ".join(words)
    return name


def display_name(exe, group_dir=None):
    """Best human name: nearest meaningful folder name, else the exe name, corrected by the game's own title.
    When that name is only a squashed form of the game's top folder ("herocore" in "Hero Core/"), the top
    folder's spelling wins."""
    folder = apply_name_rules(clean_name(Path(exe).parent.name))
    if not group_dir and (len(folder) < 3 or says_nothing(folder)):
        name = corrected_name("", exe)               # the folders above may be the disk or a pile of games
    else:
        name = ""
    name = name or corrected_name(_display_name(exe, group_dir), exe)
    if " " not in name and split_words(name).count(" ") >= 3:       # two or three run together may be a brand
        name = split_words(name)
    if group_dir:
        top = apply_name_rules(clean_name(Path(group_dir).name))
        better = top != top.lower() or name == name.lower() and " " in top     # capitals, or the spaces
        if better and len(squash(name)) >= 3 and top.lower() not in GENERIC_NAMES and squash(name) in squash(top):
            return top
    return name


def _display_name(exe, group_dir=None):
    exe = Path(exe)
    stop = Path(group_dir) if group_dir else None
    folder = exe.parent
    for _ in range(4):
        if stop is not None and folder == stop or folder == folder.parent:
            break
        name = apply_name_rules(clean_name(folder.name))
        if len(name) >= 3 and not says_nothing(name):
            return name
        folder = folder.parent
    name = apply_name_rules(clean_name(exe.stem))
    if name.lower() in GENERIC_NAMES | GENERIC_EXES:
        # RPG Maker's RPG_RT.exe, Game.exe… right in the top folder: that folder names the game
        own = apply_name_rules(clean_name(exe.parent.name))
        if len(own) >= 3 and not says_nothing(own):
            return own
    return name if len(name) >= 2 else exe.stem


def search_query(entry):
    """Name for cover search (exe stem helps when the folder has a nickname)."""
    exe = Path(entry["path"])
    name = entry.get("name", "")
    found = [name]
    if " " not in name:                                         # HoshizoraKissa -> Hoshizora Kissa
        found.append(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name))
    stem = clean_name(exe.stem)
    found.append(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem))      # AgentNocturne -> Agent Nocturne
    folder = exe.parent
    for _ in range(3):                                          # Spring_Breeze-v1.0.0/Harukaze
        if folder.name == entry.get("group") or folder in P.games_dirs:
            break
        found.append(clean_name(folder.name))
        folder = folder.parent
    queries, seen = [], set()
    for q in found:
        if len(q) >= 3 and q.lower() not in GENERIC_NAMES and q.lower() not in seen:
            seen.add(q.lower())
            queries.append(q)
    return queries[:3]


# Titles a game's files give that name nothing (engine and tool defaults)
GENERIC_TITLES = {"project1", "game", "rmmz-game", "rmmv-game", "rpg maker mz", "rpg maker mv", "my project",
                  "new unity project", "unity project", "untitled", "nw", "test", "sample"}
RENPY_NAME = re.compile(rb"config\.name\s*=\s*_?\(?\s*u?[\"']([^\"'\r\n\x00]{2,120})[\"']")


def _read_text(path):
    data = Path(path).read_bytes()[:1024 * 1024]
    for codec in ("utf-8-sig", "cp932"):
        try:
            return data.decode(codec)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def game_titles(exe):
    """The title the game itself stores, read from its files (no network): RPG Maker MV/MZ System.json
    gameTitle, RPG Maker VX/Ace/XP Game.ini Title, Unity app.info product, Ren'Py config.name, NW.js window
    title. Usually the store's exact title (often Japanese), which the cover sites match. [] when unknown."""
    exe = Path(exe)
    root = exe.parent
    found = []

    def add(title):
        title = re.sub(r"\s+", " ", (title or "").replace("\x00", "")).strip()
        if len(title) >= 2 and title.lower() not in GENERIC_TITLES and title not in found:
            found.append(title)
    try:
        for system in (root / "www" / "data" / "System.json", root / "data" / "System.json"):
            if system.is_file():
                add(json.loads(_read_text(system)).get("gameTitle"))
                break
        for ini in (root / "Game.ini", root / "RPG_RT.ini"):
            if ini.is_file():
                m = re.search(r"^\s*(?:Title|GameTitle)\s*=\s*(.+?)\s*$", _read_text(ini), re.M | re.I)
                if m:
                    add(m.group(1))
        for data_dir in [root / (exe.stem + "_Data"), root / "Data"] + sorted(root.glob("*_Data")):
            info = data_dir / "app.info"
            if info.is_file():
                lines = _read_text(info).splitlines()
                if len(lines) >= 2:
                    add(lines[1])
                break
        package = root / "package.json"
        if package.is_file():
            add((json.loads(_read_text(package)).get("window") or {}).get("title"))
        game_dir = root / "game"
        if game_dir.is_dir() and (any(game_dir.glob("*.rp*")) or (root / "renpy").is_dir()):
            import chira_savepaths as savepaths           # its .rpyc / .rpa readers
            sources = [(n, (game_dir / n).read_bytes()) for n in ("options.rpy", "options.rpyc")
                       if (game_dir / n).is_file()]
            if not sources:
                for archive in sorted(game_dir.glob("*.rpa"))[:3]:
                    sources = list(savepaths._rpa_files(archive, ("options.rpy", "options.rpyc")).items())
                    if sources:
                        break
            for name, data in sources:
                text = data if name.endswith(".rpy") else savepaths._rpyc_text(data)
                m = RENPY_NAME.search(text)
                if m:
                    add(m.group(1).decode("utf-8", "replace"))
                    break
    except Exception as error:          # a damaged or odd file: the other names still work
        note_error(error)
    return found


def name_sources(entry):
    """[(where, name)] of every name known for a game, for the Cover & name window's Names ▾ menu: the
    title stored in the game's files, the library name, the exe name, the folders above it; each cleaned,
    with the raw form too when cleaning changed it."""
    exe = Path(entry["path"])
    out, seen = [], set()

    def add(where, name):
        name = (name or "").strip()
        generic = name.lower() in GENERIC_NAMES | GENERIC_EXES | GENERIC_TITLES
        if len(name) >= 2 and not generic and name.lower() not in seen:
            seen.add(name.lower())
            out.append((where, name))

    def both(where, raw):
        clean = clean_name(raw)
        add(where, clean)
        if " " not in clean:
            add(where + ", words split", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", clean))
        add(where + ", as it is", raw)
    for title in game_titles(exe):
        both("Game files", title)
    add("Library name", entry.get("name"))
    if entry.get("name_original"):
        add("Original title", entry["name_original"])
    both("Exe name", exe.stem)
    folder = exe.parent
    for _ in range(3):                  # up to the library group (nov27) or the games folder, not including it
        if folder in P.games_dirs or folder == folder.parent or folder.name == entry.get("group"):
            break
        both("Folder", folder.name)
        folder = folder.parent
    return out


def cover_queries(entry):
    """Names to search covers with, best first: the game's own title, then search_query's names. Reads the
    game's files: call it off the GUI thread for many games."""
    names = []
    for title in game_titles(entry["path"]):
        clean = clean_name(title)
        names.append(clean)
        if " " not in clean:                                   # GoldenCatPrincess -> Golden Cat Princess
            names.append(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", clean))
    for q in search_query(entry):
        names += [clean_name(q), q]
    out, seen = [], set()
    for q in names:
        key = q.lower().strip()
        if len(key) >= 2 and key not in seen and key not in GENERIC_NAMES:
            seen.add(key)
            out.append(q)
    return out[:5]


# ----------------------------------------------------------
# Groups (dated folders like nov7, oct14)
# ----------------------------------------------------------

def games_dir_of(exe):
    """The games folder (Settings) that holds exe, or None."""
    exe = Path(exe)
    for d in P.games_dirs:
        try:
            exe.relative_to(d)
            return d
        except ValueError:
            continue
    return None


def group_of(exe):
    """Library group: the first folder under the games folder (e.g. a dated folder like nov7), the games
    folder's own name for a game directly in it, else the folder above the game's folder."""
    exe = Path(exe)
    root = games_dir_of(exe)
    if root is not None:
        rel = exe.relative_to(root).parts
        return rel[0] if len(rel) > 1 else root.name
    return exe.parent.parent.name or exe.parent.name


def group_path(group):
    """The folder of a group inside a games folder, or None."""
    for d in P.games_dirs:
        if group and os.path.isdir(d / group):
            return d / group
    return None


@functools.lru_cache(maxsize=512)
def group_sort_key(group):
    """Dated folders newest first (nov7 before oct14), then the rest by name."""
    m = re.fullmatch(r"([a-z]{3})(\d{1,2})", group.lower())
    if m and m.group(1) in MONTHS:
        try:
            year = time.localtime(group_path(group).stat().st_mtime).tm_year
        except (OSError, AttributeError):
            year = 0
        return (0, -year, -MONTHS[m.group(1)], -int(m.group(2)), "")
    return (1, 0, 0, 0, group.lower())


# ----------------------------------------------------------
# Folder scan
# ----------------------------------------------------------

def _exe_score(exe):
    name = exe.stem.lower()
    score = 0.0
    if os.path.isdir(exe.parent / f"{exe.stem}_Data"):
        score += 5                                  # Unity: exe matches its _Data folder
    if name in ("game", "gamepro"):
        score += 3
    if any(w in name for w in ("select", "tool", "patch", "editor", "unlock", "config",
                               "launcher", "setting", "crack", "modlauncher")):
        score -= 4
    try:
        score += math.log10(max(exe.stat().st_size, 1)) / 4
    except OSError:
        pass
    return score


def scan_folder(root, max_depth=6):
    """Find game exes under root. Returns [(game_dir, [exes best first])].

    A folder that contains a game exe is not searched deeper, so bundled
    tools and engine binaries inside a game are skipped.
    """
    root = Path(root)
    found = []
    base_depth = len(root.parts)
    seen = set()
    for current, dirs, files in os.walk(root, followlinks=True):
        here = Path(current)
        try:
            st = here.stat()
        except OSError:
            dirs[:] = []
            continue
        if (st.st_dev, st.st_ino) in seen:          # a symlink loop, or the same folder twice
            dirs[:] = []
            continue
        seen.add((st.st_dev, st.st_ino))
        exes = [here / f for f in files if f.lower().endswith(".exe") and not skip_exe(f)]
        if exes:
            exes.sort(key=_exe_score, reverse=True)
            found.append((here, exes))
            dirs[:] = []
            continue
        if len(here.parts) - base_depth >= max_depth:
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs
                         if d.lower() not in SKIP_DIRS and not d.lower().endswith("_data")
                         and not d.startswith("."))
    return found


# ----------------------------------------------------------
# Storage
# ----------------------------------------------------------

def cover_path(exe):
    return COVER_DIR / (hashlib.sha1(str(exe).encode()).hexdigest()[:16] + ".img")


# ----------------------------------------------------------
# Safe JSON storage
# ----------------------------------------------------------
# A crash, power cut or full disk during a save must never cost the library: every write goes to a
# temporary file that replaces the real one in one step, the first save of a run keeps the previous file as
# <name>.bak, and a file that exists but cannot be read is never written over (the user is told instead).

UNREADABLE = set()        # paths that exist but could not be parsed (and had no usable .bak)
RECOVERED = set()         # paths read from their .bak because the main file was damaged
_backed_up = set()


BACKUP_KEEP = 10
ON_SAVE_ERROR = None      # set by the launcher: called with (path, error text) when a save fails


def about_dir(exe):
    """Where a game's screenshots from its store/site page are kept (shot0.img, shot1.img, …): in the cache,
    since they can be fetched again."""
    import chira_settings
    return chira_settings.CACHE_DIR / "about" / hashlib.sha1(str(exe).encode()).hexdigest()[:16]


def find_about(entry, use_cover_page=True):
    """A game's description and screenshots, looked up in order: the page the user chose (Choose page…),
    the page its cover came from (when use_cover_page), then a fresh name search. A page that gives no text
    and no pictures counts as not found. Returns (info, images) or (None, []). Runs off the GUI thread."""
    import chira_covers as covers
    path = entry["path"]
    rj = (covers.ids_from_path(path)[0] or [None])[0]
    pages = [entry.get("about_page")]
    if use_cover_page and not entry.get("cover_guess") \
            and (entry.get("cover_page") or {}).get("source") in covers.ABOUT_ORDER:
        pages.append(entry["cover_page"])
    info = None
    for page in pages:
        if not page or not covers.allowed(page.get("source", "")) and page.get("source") != "Web page":
            continue
        try:
            info = covers.about_from(page, rj)
        except Exception as error:
            covers.note_error(error)
            info = None
        if info and (info.get("text") or info.get("shots")):
            break
        info = None
    if info is None:
        info = covers.about(covers.confident(path, cover_queries(entry)), path)
    images = []
    for url in (info or {}).get("shots", []):
        try:
            images.append(covers.download(url))
        except Exception as error:          # a missing sample (smp5 of 4) or a dead image host
            covers.note_error(error)
    return info, images


def store_about(entry, info, images):
    """GUI thread: keep what find_about found (the text in the entry, the pictures in about_dir)."""
    import shutil
    import chira_covers
    if info or not chira_covers.steam_wait():       # Steam refused for now: look again the next time
        entry["about_tried"] = time.time()
    if not info:
        return False
    folder = about_dir(entry["path"])
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    for i, data in enumerate(images):
        atomic_write(folder / f"shot{i}.img", data)
    entry["about"] = {"source": info["source"], "title": info.get("title", ""), "link": info.get("link", ""),
                      "text": info.get("text", ""), "shots": len(images), "fetched": time.time()}
    return True


def about_shots(exe, entry):
    folder = about_dir(exe)
    count = int(((entry or {}).get("about") or {}).get("shots") or 0)
    return [p for p in (folder / f"shot{i}.img" for i in range(count)) if p.is_file()]


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # unique per thread and call: the GUI and the cover workers may write the same file
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex[:6]}")
    raw = data.encode("utf-8") if isinstance(data, str) else data
    try:
        with open(tmp, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def load_json(path, default, expect=None):
    """Read JSON. expect (dict/list): data of another type counts as damaged, so it is not overwritten."""
    path = Path(path)
    if not path.exists():
        return default
    backup = path.with_name(path.name + ".bak")
    for n, candidate in enumerate((path, backup)):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if expect is not None and not isinstance(data, expect):
            continue
        if n:
            RECOVERED.add(str(path))
        return data
    UNREADABLE.add(str(path))
    return default


def _dated_backup(path):
    """Keep the last BACKUP_KEEP versions (one per run) in <config>/backups/."""
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    atomic_write(folder / f"{path.stem}.{datetime.now():%Y%m%d-%H%M%S}{path.suffix}", path.read_bytes())
    old = sorted(folder.glob(f"{path.stem}.*{path.suffix}"))
    for f in old[:-BACKUP_KEEP]:
        f.unlink(missing_ok=True)


def save_json(path, data, ensure_ascii=True):
    """Atomic save; refuses (returns False) for a file that could not be read this run.

    The first save of a run copies the old file to <name>.bak and to backups/ (last 10 runs). When the old
    file is much smaller than the .bak (emptied in an earlier run), .bak is left alone, so a wipe can't
    replace the good copy."""
    path = Path(path)
    if str(path) in UNREADABLE:
        if ON_SAVE_ERROR:
            ON_SAVE_ERROR(path, "it could not be read at start, so it is not overwritten")
        return False
    try:
        text = json.dumps(data, indent=2, ensure_ascii=ensure_ascii)
        if str(path) not in _backed_up and path.is_file() and str(path) not in RECOVERED:
            old = path.read_bytes()
            bak = path.with_name(path.name + ".bak")
            try:
                bak_size = bak.stat().st_size
            except OSError:
                bak_size = 0
            # .bak gets the previous file, unless that file is much smaller than the .bak: then it was
            # emptied in an earlier run and the .bak is the good copy to keep
            shrunk = bak_size > 2048 and len(old) < bak_size // 2
            if not shrunk:
                atomic_write(path.with_name(path.name + ".bak"), old)
            _dated_backup(path)
        _backed_up.add(str(path))
        atomic_write(path, text)
        return True
    except OSError as error:
        if ON_SAVE_ERROR:
            ON_SAVE_ERROR(path, str(error))
        return False


def _rewrite_copies(path, change):
    """Apply change(data) to the .bak and the dated backups of a JSON file."""
    path = Path(path)
    copies = [path.with_name(path.name + ".bak"), *(path.parent / "backups").glob(f"{path.stem}.*{path.suffix}")]
    for copy in copies:
        try:
            data = json.loads(copy.read_text(encoding="utf-8"))
            change(data)
            atomic_write(copy, json.dumps(data, indent=2, ensure_ascii=False))
        except (OSError, ValueError, AttributeError, TypeError):
            continue                        # no such copy, or a damaged one


class Library:

    def __init__(self):
        self.on_moved = None          # set by the launcher: (old, new) when history follows a moved game
        data = load_json(LIBRARY_FILE, {}, expect=dict)
        games = data.get("games", {}) if isinstance(data, dict) else {}
        # entries without a path or name would crash the library view
        self.games = {k: {**e, "path": e.get("path") or k, "name": e.get("name") or Path(k).stem}
                      for k, e in (games.items() if isinstance(games, dict) else []) if isinstance(e, dict)}
        # games the user removed: not brought back by the start-up migration from profiles / recent
        self.removed = set(data.get("removed", [])) if isinstance(data, dict) else set()
        # the last removed batch, so Library ⋯ → Undo remove works after a restart too
        undo = data.get("undo") if isinstance(data, dict) else None
        self.undo = [e for e in undo if isinstance(e, dict) and e.get("path")] if isinstance(undo, list) else []
        # removed games: {exe path: record}. A game in the library keeps its history in its own entry.
        history = load_json(HISTORY_FILE, {}, expect=dict).get("games")
        self.history = {k: {**r, "path": k, "name": r.get("name") or Path(k).stem}
                        for k, r in (history.items() if isinstance(history, dict) else []) if isinstance(r, dict)}
        if not HISTORY_FILE.exists():           # the last removed batch of a version without history
            gone = [e for e in self.undo if e["path"] not in self.games]
            if gone:
                self.archive(gone, when=-1)      # removed at an unknown time

    # ---- history of removed games ----

    def _save_history(self, records):
        """Write records as the history; the old one stays when that fails."""
        if not save_json(HISTORY_FILE, {"games": records}, ensure_ascii=False):
            return False
        self.history = records
        return True

    def archive(self, entries, when=None):
        """Keep the history of games about to be removed. False: it could not be written, so don't remove."""
        records = dict(self.history)
        for e in entries:
            if not any(e.get(k) for k in KEPT_FIELDS + ("custom_name",)):
                continue
            record = {k: e[k] for k in RECORD_FIELDS if e.get(k) not in (None, "", [], {})}
            records[e["path"]] = {**json.loads(json.dumps(record)), "removed": when or time.time()}
        return records == self.history or self._save_history(records)

    def forget_history(self, paths):
        if not any(p in self.history for p in paths):
            return True
        return self._save_history({k: r for k, r in self.history.items() if k not in paths})

    def clear_history(self, paths=None):
        """The user's "Remove from history" / "Clear history" (all when paths is None). A removed game's record
        goes; a game in the library keeps rating, notes and tags and loses its play time and dates. The backup
        copies are cleared too. False: something could not be written."""
        paths = set(self.games) | set(self.history) if paths is None else set(paths)

        def strip(entry):
            for key in PLAY_FIELDS:
                entry.pop(key, None)

        for path in paths & set(self.games):
            strip(self.games[path])
        # nothing that is gone from the library may come back through Undo remove
        self.undo = [e for e in self.undo if e["path"] not in paths or e["path"] in self.games]
        ok = self.forget_history(paths)
        ok = self.save() and ok
        if ok:
            def library_copy(data):
                for path in paths:
                    if path in data.get("games", {}):
                        if path in self.games:
                            strip(data["games"][path])
                        else:
                            del data["games"][path]
                data["undo"] = [e for e in data.get("undo", []) if e.get("path") not in paths]

            def history_copy(data):
                for path in paths:
                    data.get("games", {}).pop(path, None)
            _rewrite_copies(LIBRARY_FILE, library_copy)
            _rewrite_copies(HISTORY_FILE, history_copy)
        return ok

    def history_entries(self):
        """Every game, removed ones included (they have "removed": when)."""
        return [*self.games.values(), *(r for k, r in self.history.items() if k not in self.games)]

    def _record_for(self, exe):
        """The history record of a game being added: the same exe, or else the same folder and exe name when
        the folder says which game it is, the old files are gone and only one record fits."""
        if str(exe) in self.history:
            return str(exe)
        folder, name = exe.parent.name.lower(), exe.name.lower()
        if folder in GENERIC_NAMES:
            return None
        def moved_away(old):
            # an unplugged drive leaves no folder around the old game, or an empty mount point
            try:
                return not os.path.exists(old) and any(os.scandir(Path(old).parent.parent))
            except OSError:
                return False
        found = [k for k in self.history if Path(k).parent.name.lower() == folder
                 and Path(k).name.lower() == name and moved_away(k)]
        return found[0] if len(found) == 1 else None

    def _restore(self, entry, old):
        record = self.history[old]
        entry.update(json.loads(json.dumps({k: record[k] for k in RESTORED_FIELDS if k in record})))
        if record.get("custom_name"):
            entry.update(name=record["name"], custom_name=True)

    def _follow(self, old, new):
        """The entry restored from old's history is saved: move what else belonged to old, drop its record."""
        self.undo = [e for e in self.undo if e["path"] != old]        # Undo must not add it twice
        if old != new:
            src, dst = cover_path(old), cover_path(new)
            if src.is_file() and not dst.exists():
                src.replace(dst)
            if self.on_moved:
                self.on_moved(old, new)
        self.save()
        self.forget_history([old])

    def save(self):
        return save_json(LIBRARY_FILE, {"games": self.games, "removed": sorted(self.removed), "undo": self.undo},
                         ensure_ascii=False)

    def relink(self, old, new):
        """Move an entry to a new exe path (the game folder was moved); keeps everything, moves the cover."""
        old, new = str(old), str(new)
        entry = self.games.pop(old)
        entry["path"] = new
        entry["group"] = group_of(new)
        self.games[new] = entry
        src, dst = cover_path(old), cover_path(new)
        if src.is_file() and not dst.exists():
            src.replace(dst)
        self.removed.discard(new)
        return entry

    def add(self, exe, engine=None, save=True):
        exe = Path(exe)
        key = str(exe)
        entry = self.games.get(key)
        old = None
        if entry is None:
            group = group_of(exe)
            entry = self.games[key] = {
                "path": key,
                "name": display_name(exe, group_path(group)),
                "group": group,
                "added": time.time(),
                "last_played": None,
            }
            old = self._record_for(exe)
            if old:
                self._restore(entry, old)
        if engine:
            entry["engine"] = engine
        if old:                                 # library first: the record goes only once the entry is saved
            if self.save():
                self._follow(old, key)
        elif save:
            self.save()
        return entry

    def remove(self, exe):
        entry = self.games.get(str(exe))
        if entry is not None and not self.archive([entry]):
            return False
        self.games.pop(str(exe), None)
        self.removed.add(str(exe))
        self.save()
        return True

    def get(self, exe):
        return self.games.get(str(exe))

    def cover(self, exe):
        path = cover_path(exe)
        try:
            return path if path.stat().st_size > 0 else None
        except OSError:
            return None


STATUSES = (("not_started", tr("Not started")), ("playing", tr("Playing")), ("completed", tr("Completed")),
            ("dropped", tr("Dropped")))
STATUS_NAMES = dict(STATUSES)


def status_of(entry):
    """The game's library status. Without one set by hand, a played game counts as Playing."""
    status = entry.get("status")
    if status in STATUS_NAMES:
        return status
    return "playing" if entry.get("play_count") or entry.get("last_played") else "not_started"


def ago(timestamp):
    if not timestamp:
        return tr("never played")
    seconds = time.time() - timestamp
    for limit, div, text in ((3600, 60, tr("{count} min ago")), (86400, 3600, tr("{count} h ago")),
                             (86400 * 60, 86400, tr("{count} d ago"))):
        if seconds < limit:
            return text.format(count=max(int(seconds // div), 1))
    return time.strftime("%Y-%m-%d", time.localtime(timestamp))
