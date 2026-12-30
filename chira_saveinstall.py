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
import filecmp
import fnmatch
import hashlib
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

from chira_i18n import tr  # noqa: E402
import chira_covers as covers
import chira_win as win
from chira_platform import WINDOWS

ARCHIVE_EXT = (".zip", ".7z", ".rar")
MAX_DOWNLOAD = 200 * 1024 * 1024
DOWNLOAD_DEADLINE = 600                  # seconds for a whole file; the network timeout is only per read
MAX_UNPACKED = 1024 * 1024 * 1024        # a small archive can unpack to enough to fill the disk
# Hosts that hide the file behind a page with a captcha, a login or a wait: left to the browser.
BROWSER_ONLY = ("mega.nz", "mediafire.com", "drive.google.com", "docs.google.com", "dropbox.com",
                "mixdrop", "gofile.io", "pixeldrain.com", "workupload.com", "uploadhaven", "1fichier.com",
                "zippyshare", "anonfiles", "krakenfiles.com", "buzzheavier.com", "catbox.moe/c/", "modsbase.com",
                "sharemods.com", "f95zone.to/dl/")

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


class NotRestored(OSError):
    """A failed install or undo left game files that could not be put back; .backup holds the originals."""

    def __init__(self, message, backup=None):
        super().__init__(message)
        self.backup = backup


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


def _hrefs(page_html, base_url):
    """The page's links as absolute URLs; a malformed one is skipped, not fatal."""
    for href in re.findall(r'href=["\']([^"\']+)["\']', page_html, re.I):
        try:
            url = safe_url(urllib.parse.urljoin(base_url, href.replace("&amp;", "&").strip()))
            urllib.parse.urlsplit(url)
        except ValueError:
            continue
        yield url


def archive_links(page_html, base_url):
    """Direct archive links on a save post's page, best first (same site first)."""
    base_host = urllib.parse.urlsplit(base_url).netloc
    links = []
    for url in _hrefs(page_html, base_url):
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
            raise NeedsBrowser(tr("The site refused the download (HTTP {code}): it only serves files to a "
                                  "browser.").format(code=err.code)) from err
        raise


def _download(url, dest_dir, progress=lambda text: None, fetch=None, opener=None):
    """Download the save a post links to into dest_dir; returns the file's Path.

    url may be the post's page (its archive link is looked up) or the archive itself.
    Raises NeedsBrowser when there is no direct link, ValueError/OSError otherwise."""
    fetch = fetch or covers._get
    url = safe_url(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if _browser_only(url):              # before anything is asked: a forum's signed links are not for programs
        raise NeedsBrowser(tr("That file host needs the browser (captcha, login or wait)."))
    if not urllib.parse.urlsplit(url).path.lower().endswith(ARCHIVE_EXT):
        progress(tr("Reading the page…"))
        page = fetch(url).decode("utf-8", "ignore")
        links = [u for u in archive_links(page, url) if not _browser_only(u)]
        if not links:
            hosts = sorted({urllib.parse.urlsplit(u).netloc for u in _hrefs(page, url)
                            if u.startswith("http") and _browser_only(u)})
            if hosts:
                raise NeedsBrowser(tr("This save is on {join}, which needs the browser (captcha or a wait)."
                                   ).format(join=', '.join(hosts[:2])))
            raise NeedsBrowser(tr("No direct download link on that page (the site hands out its files through "
                                  "a login or a download button that needs the browser)."))
        url = links[0]
    if _browser_only(url):
        raise NeedsBrowser(tr("That file host needs the browser (captcha, login or wait)."))
    name = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).name or "save.zip"
    target = dest_dir / re.sub(r"[^\w.\- ()\[\]]", "_", name)
    request = urllib.request.Request(url, headers={"User-Agent": covers.UA})
    open_url = opener or covers.opener_for(url)
    done = 0
    deadline = time.monotonic() + DOWNLOAD_DEADLINE
    with open_url(request, timeout=covers.TIMEOUT) as response:
        final = response.geturl() if hasattr(response, "geturl") else url      # where redirects ended up
        covers.check_web(final)
        if _browser_only(final):
            raise NeedsBrowser(tr("That file host needs the browser (captcha, login or wait)."))
        total = int(response.headers.get("Content-Length") or 0)
        if total > MAX_DOWNLOAD:
            raise ValueError(tr("the file is larger than 200 MB, so it is probably not a save"))
        read = getattr(response, "read1", response.read)      # what has arrived, so the clock is looked at
        try:
            with open(target, "wb") as out:
                while True:
                    if time.monotonic() > deadline:
                        raise ValueError(tr("the download takes too long: try it in the browser"))
                    chunk = read(256 * 1024)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > MAX_DOWNLOAD:
                        raise ValueError(tr("the file is larger than 200 MB, so it is probably not a save"))
                    out.write(chunk)
                    progress(tr("Downloading {name}: {value} KB").format(name=name, value=done // 1024)
                             + (tr(" of {value} KB").format(value=total // 1024) if total else ""))
            if done < total:
                raise ValueError(tr("the download was cut off before the end: try again"))
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    if not target.stat().st_size:
        raise ValueError(tr("the download is empty"))
    head = target.read_bytes()[:8]
    if head.startswith(b"<") or head[:5].lower() == b"<!doc":
        target.unlink()
        raise NeedsBrowser(tr("The host sent a web page instead of the file."))
    return target


def _too_big():
    return ValueError(tr("the archive unpacks to more than 1 GB, so it is probably not a save"))


def _check_tar_listing(tool, archive):
    """_check_listing through bsdtar. It refuses names that leave the folder by itself; the size is ours to check."""
    result = subprocess.run([tool, "-t", "-v", "-f", str(archive)], capture_output=True, timeout=300,
                            stdin=subprocess.DEVNULL, **win.no_window())
    if result.returncode:
        return result.stderr.decode("utf-8", "replace").strip()[-200:] or tr("can't read the archive")
    total = 0
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        size = re.match(r"\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s", line)
        if not size:                  # unknown layout: the size limit could not be kept
            return tr("can't read the archive")
        total += int(size.group(1))
        if total > MAX_UNPACKED:
            raise _too_big()
    return ""


def _check_listing(tool, archive):
    """Read a 7z/rar file list before unpacking: refuse names that leave the folder and a total that is too
    big. Returns an error text when the tool can't list the archive."""
    if WINDOWS and tool == win.system_tar():
        return _check_tar_listing(tool, archive)
    unrar = tool == "unrar"
    command = [tool, "lt", "-p-", str(archive)] if unrar else [tool, "l", "-slt", str(archive)]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300,
                            stdin=subprocess.DEVNULL, **win.no_window())
    if result.returncode:
        return (result.stderr or result.stdout).strip()[-200:] or tr("can't read the archive")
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
                raise ValueError(tr("unsafe name in the archive: {value}").format(value=value))
        elif key == "Size" and value.isdigit():
            total += int(value)
            if total > MAX_UNPACKED:
                raise _too_big()
    return ""


NEEDS_PASSWORD = tr("the archive needs a password: unzip it yourself and use Install save > From a folder")


def _encrypted(zipped):
    return any(info.flag_bits & 1 for info in zipped.infolist())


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
                    raise ValueError(tr("unsafe name in the archive: {filename}").format(filename=info.filename))
            if sum(info.file_size for info in z.infolist()) > MAX_UNPACKED:
                raise _too_big()
            try:
                z.extractall(root)
            except (RuntimeError, NotImplementedError) as error:       # ZipCrypto, AES
                if _encrypted(z):
                    raise ValueError(NEEDS_PASSWORD) from error
                raise ValueError(tr("can't unpack this zip: {error}").format(error=error)) from error
        return dest
    sniff = archive.read_bytes()[:8]
    # by the first bytes only: 7-Zip opens whatever is inside, and other formats list no sizes to check
    kind = "rar" if sniff.startswith(b"Rar!") else "7z" if sniff.startswith(b"7z\xbc\xaf") else ""
    seven = next((t for t in ("7z", "7zz", "7za") if shutil.which(t)), None) or win.seven_zip()
    attempts = []
    if seven:
        attempts.append([seven, "x", "-y", "-p", "-snl-", f"-o{root}", str(archive)])   # -p: never ask
    if kind == "rar" and shutil.which("unrar"):      # 7-Zip builds differ in RAR support: unrar is the fallback
        attempts.append(["unrar", "x", "-y", "-p-", str(archive), str(root) + "/"])
    if WINDOWS:                          # Windows 10 and 11 bring bsdtar, which reads both
        attempts.append([win.system_tar(), "-x", "-f", str(archive), "-C", str(root)])
    cannot_open = tr("can't open a {value} file: install 7-Zip (p7zip) or unzip it yourself and use "
                     "Install save > From a folder").format(value=suffix or 'this')
    if kind not in ("rar", "7z") or not attempts:
        raise ValueError(cannot_open)
    error = ""
    for command in attempts:
        error = _check_listing(command[0], archive)
        if error:
            continue
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300,
                                stdin=subprocess.DEVNULL, **win.no_window())
        if not result.returncode:
            break
        error = (result.stderr or result.stdout).strip()[-200:]
    else:
        if re.search(r"password|encrypted", error, re.I):
            raise ValueError(NEEDS_PASSWORD)
        if WINDOWS and not seven:          # tar.exe can't read names outside the system's code page
            raise ValueError(cannot_open)
        raise ValueError(tr("unpacking failed: ") + error)
    for path in root.rglob("*"):                       # a 7z/rar may carry links out of the folder
        if path.is_symlink():
            path.unlink()
    return dest


def find_save_files(folder):
    """Save files inside an unpacked folder: [(Path, engine label)], sorted. Skips notes and thumbnails."""
    folder = Path(folder)
    found = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name.lower() in SKIP_NAMES or path.name.startswith("._"):
            continue                        # ("._name": what a Mac adds to an archive)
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
            and p.name.lower() not in SKIP_NAMES and not p.name.startswith("._")
            and not p.name.lower().endswith(NOT_SAVE_EXT)]


def target_choices(exe, appdata=None):
    """Folders a save can go into, best first: [(folder, why)]. The first is the suggestion."""
    exe = Path(exe)
    root = exe.parent
    out = []
    for rel in ("www/save", "save", "Save", "game/saves", "saves", "savedata", "SaveData"):
        if (root / rel).is_dir():
            out.append((root / rel, tr("existing save folder")))
    if any(root.glob("Save*.rvdata*")) or any(root.glob("Save*.rxdata")) or any(root.glob("Save*.lsd")):
        out.insert(0, (root, tr("next to the game (existing saves)")))
    if appdata:
        appdata = Path(appdata)
        for sub in ("Roaming/RenPy", "Local/" + exe.stem, "Roaming/" + exe.stem):
            if (appdata / sub).is_dir():
                out.append((appdata / sub, tr("in the game's AppData")))
    if root not in [o[0] for o in out]:
        out.append((root, tr("the game folder")))
    return out


def suggest_target(files, exe, appdata=None):
    """The folder to suggest for these save files."""
    exe = Path(exe)
    choices = target_choices(exe, appdata)
    for path, label in files[:1]:
        for pattern, rels, _ in SAVE_PATTERNS:
            if fnmatch.fnmatch(path.name.lower(), pattern.lower()):
                if not rels:                           # that pattern says nothing about where
                    break
                for rel in rels:
                    candidate = (exe.parent / rel).resolve()
                    if candidate.is_dir():
                        return candidate
                if rels[0] != ".":
                    return (exe.parent / rels[0]).resolve()
                return exe.parent
    return choices[0][0]


def unsure(choices, files, game_engine):
    """Why the suggested folder (choices[0]) can't be trusted without the user (None when it can)."""
    mismatch = engine_mismatch(files, game_engine)
    if mismatch:
        return mismatch
    if choices[0][1] == tr("the game folder"):
        return tr("Chira doesn't know where this game keeps its saves")
    return None


def prefix_missing(folder, appdata):
    """True when folder lies in the game's Wine prefix and the prefix isn't made yet (first launch)."""
    if not appdata:
        return False
    users = Path(appdata).parent.parent
    try:
        Path(folder).relative_to(users.parent.parent)          # .../pfx: inside the prefix
    except ValueError:
        return False
    return not users.is_dir()


def target_list(exe, appdata, files, located):
    """Folders to offer, best first: the folder these save files' engine uses when it exists, then the located
    save folders (engine files, Ludusavi manifest, crawl), then the old fixed guesses. [(folder, why)]"""
    exe = Path(exe)
    choices = []

    def add(folder, why):
        folder = Path(folder).resolve() if Path(folder).exists() else Path(folder)
        if folder not in [c[0] for c in choices]:
            choices.append((folder, why))
    by_pattern = suggest_target(files, exe, appdata)
    known = any(label not in (ANY, "other") for _, label in files)
    if known and by_pattern.is_dir() and by_pattern.resolve() != exe.parent.resolve():
        add(by_pattern, tr("where this engine keeps saves"))
    for folder, why, _ in located:
        add(folder, why)
    for folder, why in target_choices(exe, appdata):
        add(folder, why)
    if not choices:
        add(by_pattern, tr("suggested for these files"))
    return choices


def loose_path(path, root, target):
    """Where a "files as they are" file goes below target: its path inside the archive (root), without the
    top folders named like the target ("Valheim/characters_local/a.fch" into .../Valheim gives
    characters_local/a.fch; "characters_local/a.fch" stays as it is)."""
    rel = Path(path).relative_to(root).parts
    while len(rel) > 1 and rel[0].lower() == Path(target).name.lower():
        rel = rel[1:]
    return Path(*rel)


def _as_named_there(target, dest):
    """dest, with every part below target spelled like what is already there when only letter case differs
    (Windows sees one file)."""
    there = target
    for part in dest.relative_to(target).parts:
        step = there / part
        try:
            if not step.exists():
                step = next((p for p in there.iterdir() if p.name.casefold() == part.casefold()), step)
        except OSError:
            pass
        there = step
    return there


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
        dest = _as_named_there(target, dest)
        if dest in seen:
            continue                                   # the same name twice in the archive: the first wins
        seen.add(dest)
        result.append((path, dest, dest.exists()))
    return result


def install(plan_items, backup_root, label="save"):
    """Copy the planned files. Replaced files are copied to backup_root/<time>/ and the way back is written
    down before any game file changes. Returns the backup folder (None when there was nothing to copy).
    Raises OSError on a failure after putting the files back, NotRestored when that wasn't possible."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{re.sub(r'[^A-Za-z0-9._-]+', '_', label)[:40]}"
    backup, n = Path(backup_root) / name, 1
    while backup.exists():                    # a second install in the same second gets its own folder
        backup, n = Path(backup_root) / f"{name}-{n}", n + 1
    if not plan_items:
        return None
    backup.mkdir(parents=True)
    manifest = {"replaced": [], "created": [], "installed": {}, "from": {}}
    for _src, dest, _exists in plan_items:
        if dest.exists():
            keep = backup / f"{len(manifest['replaced'])}-{dest.name}"
            shutil.copy2(dest, keep)
            manifest["replaced"].append({"dest": str(dest), "backup": str(keep)})
        else:
            manifest["created"].append(str(dest))
    for src, dest, _exists in plan_items:     # what was put there: undo keeps anything the game changed since
        manifest["installed"][str(dest)] = _digest(src)
        manifest["from"][str(dest)] = str(src)
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    try:
        for src, dest, _exists in plan_items:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    except OSError as error:
        failed = _revert(manifest)
        if failed:
            raise NotRestored(f"{error}. Could not put back {', '.join(failed)}: the originals are in "
                              f"{backup}", backup) from error
        (backup / "manifest.json").rename(backup / "manifest.undone.json")
        raise
    return backup


def _digest(path):
    try:
        with open(path, "rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return None


def _keep_changed(dest, manifest, keep):
    """Before undo touches dest: when the file is no longer what the install put there (the game saved since,
    or an old manifest that doesn't say), copy it into keep, so newer progress is never lost."""
    dest = Path(dest)
    if keep is None or not dest.is_file():
        return
    if _digest(dest) == (manifest.get("installed") or {}).get(str(dest)):
        return
    keep.mkdir(parents=True, exist_ok=True)
    target, n = keep / dest.name, 1
    while target.exists():
        target, n = keep / f"{n}-{dest.name}", n + 1
    shutil.copy2(dest, target)


def _revert(manifest, keep=None):
    """Put back every file it can; returns the paths it couldn't. keep: folder for files changed since."""
    failed = []
    for item in manifest["replaced"]:
        try:
            if not (Path(item["dest"]).is_file() and filecmp.cmp(item["backup"], item["dest"], shallow=False)):
                _keep_changed(item["dest"], manifest, keep)
                shutil.copy2(item["backup"], item["dest"])
        except OSError:
            failed.append(item["dest"])
    for dest in manifest["created"]:
        try:
            _keep_changed(dest, manifest, keep)
            Path(dest).unlink(missing_ok=True)
        except NotADirectoryError:
            pass                              # it was never made
        except OSError:
            failed.append(dest)
    return failed


def untouched(backup):
    """True when every file of that install is still what was put there and still exists where it came from too, so
    taking the install back loses nothing (and it was not undone yet)."""
    try:
        manifest = json.loads((Path(backup) / "manifest.json").read_text(encoding="utf-8"))
        return all(digest and _digest(dest) == digest and _digest(manifest["from"][dest]) == digest
                   for dest, digest in manifest["installed"].items())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def undo(backup):
    """Put back what an install replaced and remove what it created. Returns how many files were touched.
    A file the game changed after the install is copied to <backup>/before-undo first.
    Raises NotRestored (and keeps the way back, to try again) when a file could not be put back."""
    backup = Path(backup)
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    if not (isinstance(manifest, dict) and isinstance(manifest.get("replaced"), list)
            and isinstance(manifest.get("created"), list)
            and all(isinstance(i, dict) and "dest" in i and "backup" in i for i in manifest["replaced"])):
        raise ValueError(f"the way back in {backup} can't be read")
    failed = _revert(manifest, backup / "before-undo")
    if failed:
        raise NotRestored(tr("could not put back {join}. The originals are in {backup}"
                          ).format(join=', '.join(failed), backup=backup), backup)
    (backup / "manifest.json").rename(backup / "manifest.undone.json")
    return len(manifest["replaced"]) + len(manifest["created"])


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
    return tr("these look like {join} saves, but this game is {game_engine}"
           ).format(join=' / '.join(sorted(families)), game_engine=game_engine)
