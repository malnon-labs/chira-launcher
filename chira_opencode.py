"""Find or install opencode (the helper behind "Ask AI").

The install puts the official release binary from GitHub into the launcher's own data folder:
no admin rights, no PATH or shell-profile changes, removable by deleting one folder.
The download is checked against the SHA-256 digest GitHub publishes for the asset.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import chira_win as win
from chira_settings import APP_ID, CACHE_DIR, DATA_DIR  # noqa: E402,F401

HOME = Path.home()
if os.name == "nt":
    OWN_DIR = Path(os.environ.get("LOCALAPPDATA", HOME)) / APP_ID / "opencode"
else:
    OWN_DIR = DATA_DIR / "opencode"
EXE_NAME = "opencode.exe" if os.name == "nt" else "opencode"
# Not /releases/latest: the repo keeps marking an old 1.x release "latest" while 2.x ships.
RELEASES = "https://api.github.com/repos/anomalyco/opencode/releases?per_page=30"
UA = {"User-Agent": "chira-launcher-opencode-setup"}


def own_binary():
    p = OWN_DIR / EXE_NAME
    return p if p.is_file() else None


def find():
    """Path of a usable opencode, preferring one the user installed themselves."""
    # on Windows only a real .exe: npm's opencode.cmd hands the prompt to cmd.exe, which cuts it at the first line
    # end and would run what follows a quote and an & in a log line
    for candidate in (shutil.which(EXE_NAME), HOME / ".opencode" / "bin" / EXE_NAME,
                      HOME / ".local" / "bin" / EXE_NAME, own_binary()):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


_flags = {}


def run_flags(binary):
    """Extra `opencode run` flags this version supports (older releases lack --archived)."""
    if binary not in _flags:
        try:
            help_text = subprocess.run([binary, "run", "--help"], capture_output=True, text=True,
                                       errors="replace", timeout=30, **win.no_window()).stdout
        except (OSError, subprocess.TimeoutExpired):
            help_text = ""
        flags = ["--archived"] if "--archived" in help_text else []
        if "--standalone" in help_text:
            flags.append("--standalone")    # a private server: not the user's background service and its config
        _flags[binary] = flags
    return _flags[binary]


def asset_name():
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine)
    os_name = {"linux": "linux", "windows": "windows", "darwin": "darwin"}.get(system)
    if not arch or not os_name:
        raise RuntimeError(f"Ask AI is not available for {system}/{machine}.")
    target = f"{os_name}-{arch}"
    if arch == "x64" and os_name == "linux":
        try:
            if not re.search(r"\bavx2\b", Path("/proc/cpuinfo").read_text(encoding="utf-8")):
                target += "-baseline"           # older CPUs
        except OSError:
            pass
        try:
            if "musl" in subprocess.run(["ldd", "--version"], capture_output=True, text=True).stdout \
                    + subprocess.run(["ldd", "--version"], capture_output=True, text=True).stderr:
                target += "-musl"
        except OSError:
            pass
    return f"opencode-{target}" + (".tar.gz" if os_name == "linux" else ".zip")


def version_tuple(tag):
    """"v2.2.7" -> (2, 2, 7); None for anything else (pre-releases, other tags)."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (tag or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def pick_newest(releases, wanted):
    """The highest stable vX.Y.Z release that has the download `wanted`."""
    ok = [r for r in releases if not r.get("draft") and not r.get("prerelease")
          and version_tuple(r.get("tag_name")) and any(a.get("name") == wanted for a in r.get("assets", []))]
    return max(ok, key=lambda r: version_tuple(r["tag_name"])) if ok else None


def newest_release():
    with urllib.request.urlopen(urllib.request.Request(RELEASES, headers=UA), timeout=30) as r:
        releases = json.load(r)
    wanted = asset_name()
    release = pick_newest(releases, wanted)
    if not release:
        raise RuntimeError(f"No download found for this computer ({wanted}).")
    return release


def own_version():
    try:
        return (OWN_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def update_available():
    """Newer tag than the launcher's own copy, when that copy is the one in use; else None.
    An opencode the user installed is theirs to update."""
    own = own_binary()
    if not own or find() != str(own):
        return None
    newest = newest_release().get("tag_name")
    have = version_tuple(own_version())
    return newest if not have or version_tuple(newest) > have else None


def install(progress=lambda text, done, total: None, cancelled=lambda: False):
    """Download, verify and unpack the newest release into OWN_DIR. Returns the binary path."""
    progress("Looking up the newest version…", 0, 0)
    release = newest_release()
    wanted = asset_name()
    asset = next(a for a in release["assets"] if a["name"] == wanted)
    raw_digest = asset.get("digest") or ""
    if not raw_digest.startswith("sha256:"):
        raise RuntimeError("GitHub lists no SHA-256 checksum for this download, so it can't be checked. "
                           "Install opencode yourself (opencode.ai), the launcher uses it.")
    digest = raw_digest.removeprefix("sha256:")
    total = asset.get("size") or 0

    OWN_DIR.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OWN_DIR.parent) as tmp:
        archive = Path(tmp) / wanted
        sha = hashlib.sha256()
        done = 0
        req = urllib.request.Request(asset["browser_download_url"], headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r, open(archive, "wb") as f:
            while True:
                if cancelled():
                    raise RuntimeError("Cancelled.")
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                progress(f"Downloading… {done / 1e6:.0f} / {total / 1e6:.0f} MB", done, total)
        progress("Checking the download…", total, total)
        if sha.hexdigest() != digest:
            raise RuntimeError("The download was damaged (checksum mismatch). Please try again.")
        unpack = Path(tmp) / "unpacked"
        unpack.mkdir()
        if wanted.endswith(".tar.gz"):
            with tarfile.open(archive) as t:
                t.extractall(unpack, filter="data")
        else:
            with zipfile.ZipFile(archive) as z:
                z.extractall(unpack)
        binary = next((p for p in unpack.rglob(EXE_NAME) if p.is_file()), None)
        if not binary:
            raise RuntimeError("The download did not contain opencode.")
        # Build the new folder next to the old one, then swap: a failure leaves the old copy working.
        staged = Path(tmp) / "staged"
        staged.mkdir()
        target = staged / EXE_NAME
        shutil.move(str(binary), target)
        target.chmod(0o755)
        (staged / "VERSION").write_text(release.get("tag_name", "") + "\n", encoding="utf-8")
        old = OWN_DIR.with_name(OWN_DIR.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        if OWN_DIR.exists():
            OWN_DIR.rename(old)
        try:
            staged.rename(OWN_DIR)
        except OSError:
            if old.exists():
                old.rename(OWN_DIR)
            raise
        if old.exists():
            shutil.rmtree(old)
        target = OWN_DIR / EXE_NAME
    _flags.pop(str(target), None)          # another version: learn its flags again
    progress("Done", total, total)
    return str(target)


def uninstall():
    if OWN_DIR.exists():
        shutil.rmtree(OWN_DIR)
