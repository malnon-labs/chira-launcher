"""Install a downloaded save game: fetch the file, unpack it, find the save files, copy them into the game.

No Qt here (the dialog calls these from a worker thread). Safety rules:
  * nothing is written before the user has seen "file -> place" for every file;
  * every file that would be replaced is copied to a timestamped backup folder first, with a manifest,
    so the install can be undone;
  * archives are unpacked into a fresh folder and names that climb out of it are refused;
  * only plain http(s) links to archives are followed. A host that needs a captcha, a login or a
    countdown (Mega, MediaFire, Google Drive, ...) is not scripted: NeedsBrowser tells the dialog to
    offer "open in browser" instead, and the user can then install the file they downloaded.
"""
import fnmatch
import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import chira_covers as covers

ARCHIVE_EXT = (".zip", ".7z", ".rar")
MAX_DOWNLOAD = 200 * 1024 * 1024
DOWNLOAD_DEADLINE = 600                  # seconds for a whole file; the network timeout is only per read
MAX_UNPACKED = 1024 * 1024 * 1024        # a small archive can unpack to enough to fill the disk
# Hosts that hide the file behind a page with a captcha, a login or a wait: left to the browser.
BROWSER_ONLY = ("mega.nz", "mediafire.com", "drive.google.com", "docs.google.com", "dropbox.com",
                "mixdrop", "gofile.io", "pixeldrain.com", "workupload.com", "uploadhaven", "1fichier.com",
                "zippyshare", "anonfiles", "krakenfiles.com", "buzzheavier.com", "catbox.moe/c/", "modsbase.com",
                "sharemods.com")

# What a save looks like, per engine: (glob on the file name, suggested folder relative to the game folder,
# in order of preference; the first existing one is used, else the first one).
SAVE_PATTERNS = [
    ("*.rpgsave", ("www/save", "save"), "RPG Maker MV/MZ"),
    ("*.rmmzsave", ("save",), "RPG Maker MZ"),
    ("Save*.rvdata2", (".",), "RPG Maker VX Ace"),
    ("Save*.rvdata", (".",), "RPG Maker VX"),
    ("Save*.rxdata", (".",), "RPG Maker XP"),
    ("Save*.lsd", (".",), "RPG Maker 2000/2003"),
    ("*.save", ("game/saves",), "Ren'Py"),
    ("persistent", ("game/saves",), "Ren'Py"),
    ("*.plr", ("Players", "."), "Terraria"),
    ("*.wld", ("Worlds", "."), "Terraria"),
    ("*.sav", ("saves", "save", "."), "other"),
    ("*.dat", ("save", "Save", "savedata", "."), "other"),
    ("*.es3", (), "Unity (Easy Save)"),
    ("*.rsv", ("Save",), "other"),
]
SKIP_NAMES = {"readme.txt", "thumbs.db", ".ds_store"}
# Not save data: notes, pictures, links and programs that come in save archives
NOT_SAVE_EXT = (".txt", ".url", ".html", ".htm", ".nfo", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp",
                ".bmp", ".exe", ".dll", ".bat", ".lnk", ".ini.bak")
ANY = "files as they are"          # label of the fallback: every file, folder structure kept


class NeedsBrowser(Exception):
    """The file is behind a page a program should not click through (captcha, login, countdown)."""


def safe_url(url):
    """url with spaces and non-ASCII letters percent-encoded (pages link "/savedata/ひだまり 農園 save.zip" as it
    is; urllib refuses such a URL). What is already encoded stays as it is."""
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.netloc
    try:
        host.encode("ascii")
    except UnicodeEncodeError:
        host = host.encode("idna").decode("ascii")
    keep = "/%:@!$&'()*+,;=-._~"
    return urllib.parse.urlunsplit((parts.scheme, host, urllib.parse.quote(parts.path, safe=keep),
                                    urllib.parse.quote(parts.query, safe=keep + "?"),
                                    urllib.parse.quote(parts.fragment, safe=keep + "?")))


def _browser_only(url):
    host = urllib.parse.urlsplit(url).netloc.lower() + urllib.parse.urlsplit(url).path.lower()
    return any(h in host for h in BROWSER_ONLY)


def archive_links(page_html, base_url):
    """Direct archive links on a save post's page, best first (same site first)."""
    base_host = urllib.parse.urlsplit(base_url).netloc
    links = []
    for href in re.findall(r'href=["\']([^"\']+)["\']', page_html, re.I):
        url = safe_url(urllib.parse.urljoin(base_url, href.replace("&amp;", "&").strip()))
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            continue
        if urllib.parse.urlsplit(url).path.lower().endswith(ARCHIVE_EXT) and url not in links:
            links.append(url)
    links.sort(key=lambda u: urllib.parse.urlsplit(u).netloc != base_host)
    return links


BLOCKED_CODES = (401, 403, 429, 451)


def download(url, dest_dir, progress=lambda text: None, fetch=None, opener=None):
    """Like _download, but a site that refuses scripted downloads (403 and similar) becomes NeedsBrowser."""
    try:
        return _download(url, dest_dir, progress, fetch, opener)
    except urllib.error.HTTPError as err:
        if err.code in BLOCKED_CODES:
            raise NeedsBrowser(f"The site refused the download (HTTP {err.code}): it only serves files "
                               "to a browser.") from err
        raise


def _download(url, dest_dir, progress=lambda text: None, fetch=None, opener=None):
    """Download the save a post links to into dest_dir; returns the file's Path.

    url may be the post's page (its archive link is looked up) or the archive itself.
    Raises NeedsBrowser when there is no direct link, ValueError/OSError otherwise."""
    fetch = fetch or covers._get
    url = safe_url(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not urllib.parse.urlsplit(url).path.lower().endswith(ARCHIVE_EXT):
        progress("Reading the page…")
        page = fetch(url).decode("utf-8", "ignore")
        links = [u for u in archive_links(page, url) if not _browser_only(u)]
        if not links:
            hosts = sorted({urllib.parse.urlsplit(u).netloc for u in re.findall(r'href=["\']([^"\']+)["\']', page, re.I)
                            if u.startswith("http") and _browser_only(u)})
            if hosts:
                raise NeedsBrowser(f"This save is on {', '.join(hosts[:2])}, which needs the browser "
                                   "(captcha or a wait).")
            raise NeedsBrowser("No direct download link on that page (the site hands out its files through "
                               "a login or a download button that needs the browser).")
        url = links[0]
    if _browser_only(url):
        raise NeedsBrowser("That file host needs the browser (captcha, login or wait).")
    name = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name or "save.zip"
    target = dest_dir / re.sub(r"[^\w.\- ()\[\]]", "_", name)
    request = urllib.request.Request(url, headers={"User-Agent": covers.UA})
    open_url = opener or urllib.request.urlopen
    done = 0
    deadline = time.monotonic() + DOWNLOAD_DEADLINE
    with open_url(request, timeout=covers.TIMEOUT) as response:
        final = response.geturl() if hasattr(response, "geturl") else url      # where redirects ended up
        covers.check_web(final)
        if _browser_only(final):
            raise NeedsBrowser("That file host needs the browser (captcha, login or wait).")
        total = int(response.headers.get("Content-Length") or 0)
        if total > MAX_DOWNLOAD:
            raise ValueError("the file is larger than 200 MB, so it is probably not a save")
        read = getattr(response, "read1", response.read)      # what has arrived, so the clock is looked at
        try:
            with open(target, "wb") as out:
                while True:
                    if time.monotonic() > deadline:
                        raise ValueError("the download takes too long: try it in the browser")
                    chunk = read(256 * 1024)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > MAX_DOWNLOAD:
                        raise ValueError("the file is larger than 200 MB, so it is probably not a save")
                    out.write(chunk)
                    progress(f"Downloading {name}: {done // 1024} KB"
                             + (f" of {total // 1024} KB" if total else ""))
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    if not target.stat().st_size:
        raise ValueError("the download is empty")
    head = target.read_bytes()[:8]
    if head.startswith(b"<") or head[:5].lower() == b"<!doc":
        target.unlink()
        raise NeedsBrowser("The host sent a web page instead of the file.")
    return target


def _too_big():
    return ValueError("the archive unpacks to more than 1 GB, so it is probably not a save")


def _check_listing(tool, archive):
    """Read a 7z/rar file list before unpacking: refuse names that leave the folder and a total that is too
    big. Returns an error text when the tool can't list the archive."""
    unrar = tool == "unrar"
    command = [tool, "lt", "-p-", str(archive)] if unrar else [tool, "l", "-slt", str(archive)]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300,
                            stdin=subprocess.DEVNULL)
    if result.returncode:
        return (result.stderr or result.stdout).strip()[-200:] or "can't read the archive"
    # 7-Zip describes the archive itself first; its files come after the dashes
    text = result.stdout if unrar else result.stdout.partition("\n----------\n")[2]
    total = 0
    for line in text.splitlines():
        key, found, value = line.strip().partition(": " if unrar else " = ")
        if not found:
            continue
        if key == ("Name" if unrar else "Path"):
            parts = value.replace("\\", "/").split("/")
            if parts[0] == "" or ".." in parts:
                raise ValueError(f"unsafe name in the archive: {value}")
        elif key == "Size" and value.isdigit():
            total += int(value)
            if total > MAX_UNPACKED:
                raise _too_big()
    return ""


def unpack(archive, dest):
    """Unpack zip / 7z / rar into the (new) folder dest; returns dest. Names that leave dest are refused."""
    archive, dest = Path(archive), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    suffix = archive.suffix.lower()
    if suffix == ".zip" or zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                target = (root / info.filename).resolve()
                if root != target and root not in target.parents:
                    raise ValueError(f"unsafe name in the archive: {info.filename}")
            if sum(info.file_size for info in z.infolist()) > MAX_UNPACKED:
                raise _too_big()
            z.extractall(root)
        return dest
    sniff = archive.read_bytes()[:8]
    # by the first bytes only: 7-Zip opens whatever is inside, and other formats list no sizes to check
    kind = "rar" if sniff.startswith(b"Rar!") else "7z" if sniff.startswith(b"7z\xbc\xaf") else ""
    seven = next((t for t in ("7z", "7zz", "7za") if shutil.which(t)), None)
    attempts = []
    if seven:
        attempts.append([seven, "x", "-y", "-snl-", f"-o{root}", str(archive)])
    if kind == "rar" and shutil.which("unrar"):      # 7-Zip builds differ in RAR support: unrar is the fallback
        attempts.append(["unrar", "x", "-y", str(archive), str(root) + "/"])
    if kind not in ("rar", "7z") or not attempts:
        raise ValueError(f"can't open a {suffix or 'this'} file: install 7-Zip (p7zip) or unzip it yourself "
                         "and use Install save > From a folder")
    error = ""
    for command in attempts:
        error = _check_listing(command[0], archive)
        if error:
            continue
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
        if not result.returncode:
            break
        error = (result.stderr or result.stdout).strip()[-200:]
    else:
        raise ValueError("unpacking failed: " + error)
    for path in root.rglob("*"):                       # a 7z/rar may carry links out of the folder
        if path.is_symlink():
            path.unlink()
    return dest


def find_save_files(folder):
    """Save files inside an unpacked folder: [(Path, engine label)], sorted. Skips notes and thumbnails."""
    folder = Path(folder)
    found = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name.lower() in SKIP_NAMES:
            continue
        for pattern, _, label in SAVE_PATTERNS:
            if fnmatch.fnmatch(path.name.lower(), pattern.lower()):
                found.append((path, label))
                break
    # the generic patterns only count when nothing engine-specific matched
    specific = [f for f in found if f[1] != "other"]
    if specific or found:
        return specific or found
    # nothing looks like a known save (Unity games name theirs freely): take every file that isn't a note,
    # a picture or a program, and keep the folders they are in
    return [(p, ANY) for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink()
            and p.name.lower() not in SKIP_NAMES and not p.name.lower().endswith(NOT_SAVE_EXT)]


def target_choices(exe, appdata=None):
    """Folders a save can go into, best first: [(folder, why)]. The first is the suggestion."""
    exe = Path(exe)
    root = exe.parent
    out = []
    for rel in ("www/save", "save", "Save", "game/saves", "saves", "savedata", "SaveData"):
        if (root / rel).is_dir():
            out.append((root / rel, "existing save folder"))
    if any(root.glob("Save*.rvdata*")) or any(root.glob("Save*.rxdata")) or any(root.glob("Save*.lsd")):
        out.insert(0, (root, "next to the game (existing saves)"))
    if appdata:
        appdata = Path(appdata)
        for sub in ("Roaming/RenPy", "Local/" + exe.stem, "Roaming/" + exe.stem):
            if (appdata / sub).is_dir():
                out.append((appdata / sub, "in the game's AppData"))
    if root not in [o[0] for o in out]:
        out.append((root, "the game folder"))
    return out


def suggest_target(files, exe, appdata=None):
    """The folder to suggest for these save files."""
    exe = Path(exe)
    choices = target_choices(exe, appdata)
    for path, label in files[:1]:
        for pattern, rels, _ in SAVE_PATTERNS:
            if fnmatch.fnmatch(path.name.lower(), pattern.lower()):
                for rel in rels:
                    candidate = (exe.parent / rel).resolve()
                    if candidate.is_dir():
                        return candidate
                if rels[0] != ".":
                    return (exe.parent / rels[0]).resolve()
                return exe.parent
    return choices[0][0]


def loose_path(path, root, target):
    """Where a "files as they are" file goes below target: its path inside the archive (root), without the
    top folders named like the target ("Valheim/characters_local/a.fch" into .../Valheim gives
    characters_local/a.fch; "characters_local/a.fch" stays as it is)."""
    rel = Path(path).relative_to(root).parts
    while len(rel) > 1 and rel[0].lower() == Path(target).name.lower():
        rel = rel[1:]
    return Path(*rel)


def plan(files, target, root=None):
    """[(source, destination, exists)] for copying every save file into target: known save files flat by file
    name, the "files as they are" fallback with its folders (root = the unpacked archive)."""
    import os
    target = Path(target)
    result = []
    seen = set()
    loose = [p for p, label in files if label == ANY]
    if loose and root is None:
        root = Path(os.path.commonpath([str(p.parent) for p in loose]))
    for path, label in files:
        dest = target / (loose_path(path, root, target) if label == ANY else path.name)
        if dest in seen:
            continue                                   # the same name twice in the archive: the first wins
        seen.add(dest)
        result.append((path, dest, dest.exists()))
    return result


def install(plan_items, backup_root, label="save"):
    """Copy the planned files. Replaced files go to backup_root/<time>/ first. Returns the backup folder (or
    None when nothing was replaced). Raises OSError on a failed copy after restoring what it had replaced."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{re.sub(r'[^A-Za-z0-9._-]+', '_', label)[:40]}"
    backup, n = Path(backup_root) / name, 1
    while backup.exists():                    # a second install in the same second gets its own folder
        backup, n = Path(backup_root) / f"{name}-{n}", n + 1
    manifest = {"replaced": [], "created": []}
    try:
        for src, dest, exists in plan_items:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                keep = backup / f"{len(manifest['replaced'])}-{dest.name}"
                backup.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, keep)
                manifest["replaced"].append({"dest": str(dest), "backup": str(keep)})
            else:
                manifest["created"].append(str(dest))
            shutil.copy2(src, dest)
    except OSError:
        _revert(manifest)
        raise
    if manifest["replaced"] or manifest["created"]:
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return backup if (manifest["replaced"] or manifest["created"]) else None


def _revert(manifest):
    for item in manifest["replaced"]:
        try:
            shutil.copy2(item["backup"], item["dest"])
        except OSError:
            pass
    for dest in manifest["created"]:
        try:
            Path(dest).unlink()
        except OSError:
            pass


def undo(backup):
    """Put back what an install replaced and remove what it created. Returns how many files were touched."""
    backup = Path(backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    count = len(manifest["replaced"]) + len(manifest["created"])
    _revert(manifest)
    (backup / "manifest.json").rename(backup / "manifest.undone.json")
    return count


# ----------------------------------------------------------
# A save downloaded in the browser: found in the Downloads folder by what is new there, not by its name
# ----------------------------------------------------------

UNFINISHED = (".part", ".crdownload", ".download", ".partial", ".tmp")


def snapshot(folder):
    """{name: (size, mtime_ns)} of the files in folder now (empty when it can't be read)."""
    out = {}
    try:
        for path in Path(folder).iterdir():
            try:
                if path.is_file():
                    st = path.stat()
                    out[path.name] = (st.st_size, st.st_mtime_ns)
            except OSError:
                pass
    except OSError:
        pass
    return out


def new_archives(folder, before):
    """Archives in folder that were not there (or changed) since snapshot `before`, newest first. A download
    still running is left out: its browser keeps a .part/.crdownload next to it, or it is still empty.
    (Browsers may date a finished file from the server's Last-Modified, so the time alone proves nothing.)"""
    folder = Path(folder)
    now = snapshot(folder)
    names = set(now)
    out = []
    for name, key in now.items():
        if not name.lower().endswith(ARCHIVE_EXT) or before.get(name) == key or not key[0]:
            continue
        if any(name + ext in names for ext in UNFINISHED):
            continue
        out.append((key[1], folder / name))
    return [p for _, p in sorted(out, reverse=True)]


def _family(label):
    for family in ("RPG Maker", "Ren'Py", "Unity"):
        if label.startswith(family):
            return family
    return None


def engine_mismatch(files, game_engine):
    """A short reason when the save files clearly belong to another engine than the game's ("RPG Maker saves,
    but this game is Unity"), else None. Only RPG Maker, Ren'Py and Unity are told apart; unknown engines pass."""
    game = (game_engine or "").lower()
    if not game or "unknown" in game:
        return None
    families = {_family(label) for _, label in files} - {None}
    if not families or any(f.lower() in game for f in families):
        return None
    return f"these look like {' / '.join(sorted(families))} saves, but this game is {game_engine}"
