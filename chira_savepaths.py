"""Where does a game keep its saves? Used to put a downloaded save in the right folder without asking where.

Layers, best first (locate() merges them; every answer says where it came from):
  1. engine rules read from the game's own files: Unity's <exe>_Data/app.info names the AppData/LocalLow
     company/product folder, Ren'Py's options.rpy names its AppData/Roaming/RenPy folder, Unreal saves under
     AppData/Local/<project>/Saved/SaveGames, RPG Maker keeps them next to the game;
  2. the Ludusavi manifest (github.com/mtkennerly/ludusavi-manifest, MIT; its data comes from PCGamingWiki):
     the save paths of ~ 20 000 PC games, the same list Ludusavi, Heroic and Playnite's Ludusavi add-on use.
     Matched by Steam app id (RY-<appid> folders) or exact name. Downloaded on first use (about 18 MB),
     reduced to a small index in the cache folder and fetched again after 30 days;
  3. a crawl of the game folder and the prefix's AppData / Documents for folders and files that look like
     saves ("save" in the name, .sav/.rpgsave/.es3/... files), game-name matches and recent ones first;
  4. otherwise the dialog lets the user pick a folder.

No Qt here: locate() runs in a worker thread.
"""
import glob
import io
import json
import pickle
import struct
import zlib
import os
import re
import time
import urllib.request
from pathlib import Path

from chira_i18n import tr  # noqa: E402
import chira_covers as covers
from chira_library import GENERIC_NAMES, GENERIC_EXES
from chira_platform import WINDOWS
from chira_settings import CACHE_DIR
import chira_win as win

MANIFEST_URL = "https://raw.githubusercontent.com/mtkennerly/ludusavi-manifest/master/data/manifest.yaml"
MANIFEST_LABEL = "Ludusavi manifest"            # name in Settings → Sites searched (save games)
INDEX_VERSION = 1
MAX_AGE = 30 * 86400
MAX_MANIFEST = 80 * 1024 * 1024


def index_file():
    return CACHE_DIR / "ludusavi-index.json"


# ----------------------------------------------------------
# Ludusavi manifest: a line reader for the parts we need (no YAML library in the app)
# ----------------------------------------------------------

def _key(line, indent):
    """The mapping key of a line at exactly this indent, or None."""
    if len(line) <= indent or line[:indent].strip() or line[indent] == " " or line[indent] == "-":
        return None
    text = line[indent:].rstrip()
    if text.startswith('"'):
        end = 1
        while end < len(text):
            if text[end] == "\\":
                end += 2
                continue
            if text[end] == '"':
                break
            end += 1
        rest = text[end + 1:].lstrip()
        if not rest.startswith(":"):
            return None
        try:
            return json.loads(text[:end + 1])
        except ValueError:
            return text[1:end]
    if ":" not in text:
        return None
    key, _, rest = text.partition(":")
    if rest and not rest.startswith(" "):
        return None
    return key.strip().strip("'")


def parse_manifest(lines):
    """{game name: {"files": [paths with Windows/any-OS save data], "steam": appid or None, "dirs": [...]}}.
    Paths tagged only as config, or only for Linux/macOS, are left out."""
    games = {}
    name = section = path = None
    sub = None
    game = None

    def close_path():
        if game is not None and path is not None:
            info = game["_open"]
            oses, tags = info["os"], info["tags"]
            if (not oses or "windows" in oses) and (not tags or "save" in tags):
                game["files"].append(path)

    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip() or line.startswith("---") or line.lstrip().startswith("#"):
            continue
        top = _key(line, 0)
        if top is not None:
            close_path()
            path = None
            name, section = top, None
            game = games.setdefault(name, {"files": [], "steam": None, "dirs": [], "_open": None})
            continue
        if game is None:
            continue
        second = _key(line, 2)
        if second is not None:
            close_path()
            path = None
            section = second
            continue
        if section == "files":
            third = _key(line, 4)
            if third is not None:
                close_path()
                path = third
                game["_open"] = {"os": set(), "tags": set()}
                sub = None
                continue
            if path is None:
                continue
            fourth = _key(line, 6)
            if fourth is not None:
                sub = fourth
                continue
            item = line.strip()
            if sub == "when":
                m = re.search(r"\bos:\s*(\w+)", item)
                if m:
                    game["_open"]["os"].add(m.group(1))
            elif sub == "tags" and item.startswith("- "):
                game["_open"]["tags"].add(item[2:].strip())
        elif section == "steam":
            m = re.match(r"\s{4}id:\s*(\d+)", line)
            if m:
                game["steam"] = int(m.group(1))
        elif section == "installDir":
            third = _key(line, 4)
            if third is not None:
                game["dirs"].append(third)
    close_path()
    out = {}
    for name, game in games.items():
        if game["files"]:
            out[name] = {"files": game["files"], "steam": game["steam"], "dirs": game["dirs"]}
    return out


def build_index(manifest_lines):
    games = parse_manifest(manifest_lines)
    by_name, by_steam = {}, {}
    for name, game in games.items():
        entry = [name, game["files"], game["dirs"]]
        by_name.setdefault(covers.norm(name), entry)
        for d in game["dirs"]:
            if specific(d):
                by_name.setdefault(covers.norm(d), entry)
        if game["steam"]:
            by_steam[str(game["steam"])] = entry
    return {"version": INDEX_VERSION, "made": time.time(), "names": by_name, "steam": by_steam}


_INDEX = {}
RETRY_AFTER = 15 * 60          # after a failed download: offline, every lookup would wait for it again


def load_index(progress=lambda text: None, fetch=None, refresh=False):
    """The manifest index, from the cache or freshly built. None when it can't be had (offline, switched off)."""
    import chira_saves as saves
    if not saves.site_on(MANIFEST_LABEL):
        return None
    if _INDEX.get("data") and not refresh:
        return _INDEX["data"]
    path = index_file()
    data = None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != INDEX_VERSION:
            data = None
    except (OSError, ValueError):
        data = None
    due = data is None or time.time() - data.get("made", 0) > MAX_AGE
    if refresh or due and time.time() - _INDEX.get("failed", 0) > RETRY_AFTER:
        progress(tr("Getting the save-location list (Ludusavi manifest, about 18 MB, once a month)…"))
        try:
            if fetch:
                text = fetch(MANIFEST_URL)
            else:
                request = urllib.request.Request(MANIFEST_URL, headers={"User-Agent": covers.UA})
                with urllib.request.urlopen(request, timeout=60) as response:
                    text = response.read(MAX_MANIFEST + 1)
                if len(text) > MAX_MANIFEST:
                    raise ValueError(tr("manifest too large"))
            fresh = build_index(text.decode("utf-8", "replace").splitlines())
            if fresh["names"]:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
                tmp.replace(path)
                data = fresh
        except Exception as error:          # offline: an old index is better than none
            _INDEX["failed"] = time.time()
            covers.note_error(error)
    _INDEX["data"] = data
    return data


def specific(name):
    """A name that can identify a game (not "Game", "Start", "data", a bare version...)."""
    low = (name or "").strip().lower()
    key = covers.norm(name)
    return len(key) >= 4 and low not in GENERIC_NAMES and low not in GENERIC_EXES and not key.isdigit()


def manifest_entry(index, names, steam_ids=()):
    """[name, files, dirs] for the first Steam id or name found in the index."""
    if not index:
        return None
    for appid in steam_ids:
        hit = index["steam"].get(str(appid))
        if hit:
            return hit
    for name in names:
        key = covers.norm(name)
        if specific(name) and key in index["names"]:
            return index["names"][key]
    return None


# ----------------------------------------------------------
# Placeholders -> real folders inside the Wine prefix
# ----------------------------------------------------------

def prefix_places(appdata):
    """Windows folders of the prefix user, from <prefix>/drive_c/users/<user>/AppData."""
    if not appdata:
        return {}
    appdata = Path(appdata)
    home = appdata.parent
    drive_c = home.parent.parent
    docs = next((home / d for d in ("Documents", "My Documents") if (home / d).is_dir()), home / "Documents")
    if WINDOWS and appdata == Path.home() / "AppData":
        docs = win.documents()
    return {"<winAppData>": appdata / "Roaming", "<winLocalAppData>": appdata / "Local",
            "<winLocalAppDataLow>": appdata / "LocalLow", "<winDocuments>": docs, "<home>": home,
            "<winPublic>": drive_c / "users" / "Public", "<winProgramData>": drive_c / "ProgramData",
            "<winDir>": drive_c / "windows", "<osUserName>": Path(home.name)}


def game_base(exe, dirs):
    """The game's install folder: the closest parent named like the manifest's installDir, else the exe's folder."""
    exe = Path(exe)
    wanted = {covers.norm(d) for d in dirs}
    for parent in list(exe.parents)[:4]:
        if covers.norm(parent.name) in wanted:
            return parent
    return exe.parent


ESCAPED = re.compile(r"\[([*?[])\]")              # what glob.escape makes of these characters


def _pattern(text):
    return any(c in ESCAPED.sub("", text) for c in "*?[")


def without_pattern(path):
    """The closest folder above any pattern. The drive (glob.escape leaves it alone) may hold those characters:
    \\\\nas\\[Games], \\\\?\\C:."""
    while _pattern(str(path)[len(path.drive):]) and path.parent != path:
        path = path.parent
    return path


def expand(template, exe, appdata, dirs):
    """A manifest path as a folder on disk: (folder, exists). None when it needs something we don't have."""
    places = prefix_places(appdata)
    base = game_base(exe, dirs)
    real = lambda path: glob.escape(str(path))                 # noqa: E731  ("[Circle] Game" is a name, not a pattern)
    text = template.replace("<base>", real(base)).replace("<game>", real(dirs[0] if dirs else base.name))
    text = text.replace("<storeUserId>", "*").replace("<storeGameId>", "*")
    if "<root>" in text:
        return None                             # Steam's own userdata (cloud) copy: not a place for a save
    for key, value in places.items():
        text = text.replace(key, real(value))
    if "<" in text and ">" in text:
        return None                             # a placeholder for a place we don't know (other drive, registry)
    hits = sorted(glob.glob(text), key=lambda p: -_mtime(p))
    if hits:
        found = Path(hits[0])
        return (found if found.is_dir() else found.parent), True
    path = Path(text)
    # a file name or a pattern at the end: its folder is the target
    if _pattern(path.name) or re.search(r"\.\w{1,8}$", path.name):
        path = path.parent
    path = Path(ESCAPED.sub(r"\1", str(without_pattern(path))))
    return path, path.is_dir()


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return 0


# ----------------------------------------------------------
# Engine rules (read from the game's own files)
# ----------------------------------------------------------

RENPY_SOURCE = re.compile(rb"config\.save_directory\s*=\s*[\"']([^\"'\r\n]{1,120})[\"']")
RENPY_COMPILED = re.compile(rb"save_directory.{0,300}?[\"']([^\"'\x00-\x1f]{1,120})[\"']", re.S)


class _PlainData(pickle.Unpickler):
    """Unpickles only plain data (dicts, lists, numbers, strings): an RPA index from a downloaded game must
    never be able to name a class or function to run."""

    def find_class(self, module, name):
        if (module, name) == ("_codecs", "encode"):     # how protocol-2 pickles store bytes: harmless
            import codecs
            return codecs.encode
        if module in ("builtins", "__builtin__") and name == "bytes":
            return bytes
        raise pickle.UnpicklingError(f"refused: {module}.{name}")


MAX_SCRIPT = 8 * 1024 * 1024          # an options script; the archive's file list gets 8 times this


def _inflate(data, limit):
    """zlib.decompress with a ceiling: a few KB of a downloaded game can unpack to gigabytes."""
    unpacker = zlib.decompressobj()
    out = unpacker.decompress(data, limit + 1)
    if len(out) > limit or not unpacker.eof:
        raise zlib.error(tr("damaged, or unpacks to too much"))
    return out


def _rpyc_text(data):
    """The pickled script inside a compiled .rpyc (slot 1), or the data itself when it isn't one."""
    if data.startswith(b"RENPY RPC2"):
        pos = 10
        while pos + 12 <= len(data):
            slot, start, length = struct.unpack("<III", data[pos:pos + 12])
            pos += 12
            if slot == 0:
                break
            if slot == 1:
                return _inflate(data[start:start + length], MAX_SCRIPT)
        return b""
    try:
        return _inflate(data, MAX_SCRIPT)     # old .rpyc: one zlib stream
    except zlib.error:
        return data


def _rpa_files(archive, wanted):
    """{name: bytes} for the wanted names inside a Ren'Py RPA-2.0/3.0 archive."""
    out = {}
    with open(archive, "rb") as f:
        head = f.readline(80).split()
        if not head or head[0] not in (b"RPA-3.0", b"RPA-2.0") or len(head) < 2:
            return out
        offset = int(head[1], 16)
        key = int(head[2], 16) if head[0] == b"RPA-3.0" and len(head) > 2 else 0
        f.seek(offset)
        index = _PlainData(io.BytesIO(_inflate(f.read(64 * 1024 * 1024), 8 * MAX_SCRIPT))).load()
        for name in wanted:
            for item in (index.get(name) or index.get(name.encode()) or [])[:1]:
                start, length = item[0] ^ key, item[1] ^ key
                prefix = item[2] if len(item) > 2 else b""
                prefix = prefix.encode("latin-1") if isinstance(prefix, str) else (prefix or b"")
                if len(prefix) <= length <= MAX_SCRIPT:
                    f.seek(start)
                    out[name] = prefix + f.read(length - len(prefix))
    return out


def renpy_save_directory(game_dir):
    """config.save_directory of a Ren'Py game, from game/options.rpy, its compiled .rpyc, or either one inside
    an .rpa archive (how most games ship). None when it can't be read."""
    game_dir = Path(game_dir)
    sources = []
    for name in ("options.rpy", "options.rpyc"):
        if (game_dir / name).is_file():
            try:
                sources.append((name, (game_dir / name).read_bytes()))
            except OSError:
                pass
    if not sources:
        for archive in sorted(game_dir.glob("*.rpa")):
            try:
                sources += list(_rpa_files(archive, ("options.rpy", "options.rpyc")).items())
            except Exception as error:          # damaged or unknown archive: the crawl still runs
                covers.note_error(error)
            if sources:
                break
    for name, data in sources:
        try:
            m = (RENPY_SOURCE.search(data) if name.endswith(".rpy") else RENPY_COMPILED.search(_rpyc_text(data)))
        except zlib.error:
            m = None
        if m:
            return m.group(1).decode("utf-8", "replace").strip()
    return None


def _plain_name(name):
    """A folder name a game may give its saves: not empty, not a full path, nothing that climbs up."""
    parts = name.replace("\\", "/").split("/")
    return bool(name) and parts[0] != "" and ".." not in parts and ":" not in parts[0]


def engine_places(exe, appdata):
    """[(folder, why)] from engine files: exact when the engine writes its save folder down."""
    exe = Path(exe)
    root = exe.parent
    places = prefix_places(appdata)
    out = []
    # Unity: <exe>_Data/app.info = company \n product -> AppData/LocalLow/<company>/<product>
    for data_dir in [root / (exe.stem + "_Data")] + sorted(root.glob("*_Data")):
        info = data_dir / "app.info"
        if info.is_file() and places:
            try:
                lines = info.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                lines = []
            if len(lines) >= 2 and _plain_name(lines[0].strip()) and _plain_name(lines[1].strip()):
                out.append((places["<winLocalAppDataLow>"] / lines[0].strip() / lines[1].strip(),
                            tr("Unity, from app.info")))
            break
    # Ren'Py: config.save_directory -> AppData/Roaming/RenPy/<dir> (read before the game ever ran); also game/saves
    if (root / "game").is_dir() and (any((root / "game").glob("*.rp*")) or (root / "renpy").is_dir()):
        folder = renpy_save_directory(root / "game")
        if folder and _plain_name(folder) and places:
            out.append((places["<winAppData>"] / "RenPy" / folder, tr("Ren'Py, from the game's options")))
        out.append((root / "game" / "saves", tr("Ren'Py: game/saves")))
    # Unreal: <Project>/Binaries/Win64/<exe> or <Project>.exe next to <Project>/ -> Local/<Project>/Saved/SaveGames
    project = next((p for p in [root] + list(root.parents)[:3] if p.parent.name == "Binaries"), None)
    unreal = project.parent.parent.name if project else (exe.stem if (root / exe.stem / "Binaries").is_dir() else None)
    if unreal and places:
        out.append((places["<winLocalAppData>"] / unreal / "Saved" / "SaveGames", tr("Unreal: Saved/SaveGames")))
        out.append((root / unreal / "Saved" / "SaveGames", tr("Unreal: Saved/SaveGames in the game folder")))
    # RPG Maker MV/MZ (www/save or save), VX Ace/XP/2000 (next to the game)
    if (root / "www" / "js" / "rpg_managers.js").is_file() or (root / "www" / "data").is_dir():
        out.append((root / "www" / "save", tr("RPG Maker MV: www/save")))
    elif (root / "js" / "rmmz_managers.js").is_file() or (root / "js" / "rpg_managers.js").is_file():
        out.append((root / "save", tr("RPG Maker MZ/MV: save")))
    # Wolf RPG Editor: Save next to Game.exe
    if (root / "Data.wolf").is_file() or (root / "GuruguruSMF4.dll").is_file() or (root / "Data" / "BasicData").is_dir():
        out.append((root / "Save", tr("Wolf RPG: Save next to the game")))
    if any(root.glob("*.rgss3a")) or any(root.glob("*.rgss2a")) or any(root.glob("*.rgssad")) \
            or (root / "RPG_RT.ldb").is_file():
        out.append((root, tr("RPG Maker: next to the game")))
    return out


# ----------------------------------------------------------
# Crawl: folders and files that look like saves
# ----------------------------------------------------------

SAVE_DIR = re.compile(r"^(save|saves|savedata|save_data|savegames?|saved ?games|savefiles?|userdata|"
                      r"sav|storage)[ _-]?\d*$", re.I)
SAVE_FILE = re.compile(r"(\.(sav|save|rpgsave|rmmzsave|rvdata2?|rxdata|lsd|es3|sol)$|^save.*\.(dat|json|bin)$"
                       r"|^(file|data)\d+\.\w+$)", re.I)
SKIP_DIRS = {"windows", "microsoft", "temp", "tmp", "cache", "caches", "packages", "crashdumps", "programs",
             "nvidia", "mesa_shader_cache", "dxvk", "vkd3d", "steam", "unity", "fonts", "img", "audio",
             "movies", "locales", "monobleedingedge", "plugins", "managed", "logs", "shadercache", "sync"}
CRAWL_LIMIT = 30000


def crawl(exe, appdata, names=(), limit=CRAWL_LIMIT):
    """[(folder, why)] that look like save folders, best first."""
    exe = Path(exe)
    places = prefix_places(appdata)
    roots = [(exe.parent, 4)]
    for key in ("<winLocalAppDataLow>", "<winAppData>", "<winLocalAppData>", "<winDocuments>"):
        if key in places and places[key].is_dir():
            roots.append((places[key], 4))
    if places and (places["<home>"] / "Saved Games").is_dir():
        roots.append((places["<home>"] / "Saved Games", 3))
    keys = {covers.norm(n) for n in list(names) + [exe.stem, exe.parent.name] if specific(n) and len(covers.norm(n)) >= 5}
    found = {}
    seen = 0
    for root, depth in roots:
        in_game = root == exe.parent
        if WINDOWS:
            seen = 0             # the whole user's AppData, not a prefix's: one big folder must not use it all up
        for dirpath, dirs, files in os.walk(root):
            seen += 1 + len(files)
            if seen > limit:
                break
            here = Path(dirpath)
            level = len(here.relative_to(root).parts)
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")
                       and not d.lower().endswith("_data") or d.lower() == exe.stem.lower() + "_data"]
            if level >= depth:
                dirs[:] = []
            save_files = [f for f in files if SAVE_FILE.search(f)]
            named = SAVE_DIR.match(here.name) is not None
            if not save_files and not named:
                continue
            score = (3 if save_files else 0) + (2 if named else 0) + (1 if in_game else 0)
            if not in_game:
                # a shared prefix holds the saves of many games: only a folder carrying this game's whole name
                text = covers.norm(str(here.relative_to(root)))
                if not any(k in text for k in keys):
                    continue
                score += 4
            why = (tr("save files") if save_files else tr("a folder named like saves")) + \
                  (tr(" in the game folder") if in_game else (tr(" in your user folder") if WINDOWS else tr(" in the prefix")))
            if score > 0:
                found[here] = (score, _mtime(here), why)
    ranked = sorted(found.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))
    return [(path, why) for path, (_, _, why) in ranked[:8]]


# ----------------------------------------------------------
# All together
# ----------------------------------------------------------

def locate(entry, appdata=None, progress=lambda text: None, use_manifest=True, fetch=None):
    """Save folders for a library entry, best first: [(folder, why, exists)]. Never empty: the last resort is
    the game folder."""
    exe = Path(entry["path"])
    names = [n for n in (entry.get("name"), entry.get("site_name"), entry.get("name_original"),
                         exe.parent.name, exe.stem) if n]
    out = []

    def add(folder, why):
        folder = Path(folder)
        if folder not in [o[0] for o in out]:
            out.append((folder, why, folder.is_dir()))

    for folder, why in engine_places(exe, appdata):
        add(folder, why)
    if use_manifest:
        try:
            index = load_index(progress, fetch=fetch)
        except Exception as error:
            covers.note_error(error)
            index = None
        _, steam = covers.ids_from_path(str(exe))
        hit = manifest_entry(index, names, steam)
        if hit:
            game, files, dirs = hit
            for template in files:
                result = expand(template, exe, appdata, dirs)
                if result:
                    add(result[0], tr("Ludusavi manifest: {game}").format(game=game))
    progress(tr("Looking for save folders…"))
    known = len(out)                       # engine files and the manifest: exact places
    for folder, why in crawl(exe, appdata, names):
        add(folder, why)
    add(exe.parent, tr("the game folder"))
    # exact places (engine files, manifest) before crawled guesses; within them, folders that exist first
    exact = out[:known]
    rest = [o for o in out if o not in exact]
    return [o for o in exact if o[2]] + [o for o in exact if not o[2]] + rest
