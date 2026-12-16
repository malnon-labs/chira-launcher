"""Download GE-Proton or UMU-Proton from their official GitHub releases.

The build is unpacked into Steam's `compatibilitytools.d` folder in the user's home (the place every Proton
manager uses and the launcher already reads): no admin rights, nothing outside that folder changes, and
removing it is deleting one folder. The tarball is checked against the SHA-512 file published next to it.
"""

import hashlib
from chira_i18n import tr
import json
import platform
import re
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path


UA = {"User-Agent": "chira-launcher-proton-setup"}

# kind -> (label, one-line description, GitHub releases API, asset name pattern)
KINDS = {
    "ge": ("GE-Proton", tr("Community build by GloriousEggroll: the newest fixes and video codecs. "
                           "Recommended for most games."),
           "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases?per_page=10",
           r"^GE-Proton[\w.\-]*-x86_64\.tar\.gz$"),
    "umu": ("UMU-Proton", tr("Build of the Open Wine Components project (the one umu-launcher uses). "
                             "Good for games that need Steam-style fixes."),
            "https://api.github.com/repos/Open-Wine-Components/umu-proton/releases?per_page=10",
            r"^UMU-Proton-[\w.\-]+\.tar\.gz$"),
}


def target_dir():
    """Where builds are unpacked: the Steam install's compatibilitytools.d (made if it does not exist)."""
    from chira_common import STEAM_DIR      # here, not at the top: chira_common imports this module
    return STEAM_DIR / "compatibilitytools.d"


def parse_sha512(text, filename):
    """The digest for `filename` from a `sha512sum` file (a bare digest is accepted too)."""
    for line in text.splitlines():
        parts = line.split()
        if parts and re.fullmatch(r"[0-9a-fA-F]{128}", parts[0]) and (len(parts) == 1 or
                                                                      parts[-1].lstrip("*") == filename):
            return parts[0].lower()
    return None


def pick_release(releases, pattern):
    """The newest stable release with a matching tarball and its .sha512sum file: (tag, asset, sum_asset)."""
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        assets = {a.get("name"): a for a in release.get("assets", [])}
        for name, asset in assets.items():
            if name and re.match(pattern, name):
                sums = assets.get(name[:-len(".tar.gz")] + ".sha512sum")
                if sums:
                    return release.get("tag_name", name), asset, sums
    return None


def latest(kind):
    """(tag, tarball asset, checksum asset) of the newest release of `kind` ("ge" or "umu")."""
    _label, _text, api, pattern = KINDS[kind]
    with urllib.request.urlopen(urllib.request.Request(api, headers=UA), timeout=30) as r:
        releases = json.load(r)
    found = pick_release(releases, pattern)
    if not found:
        raise RuntimeError(tr("No download with a checksum was found for {value}.").format(value=KINDS[kind][0]))
    return found


def install(kind, progress=lambda text, done, total: None, cancelled=lambda: False):
    """Download, verify and unpack the newest build of `kind`. Returns (folder name, True if it was new)."""
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise RuntimeError(tr("GE-Proton and UMU-Proton downloads are for 64-bit Intel/AMD computers only."))
    label = KINDS[kind][0]
    progress(tr("Looking up the newest {label}…").format(label=label), 0, 0)
    tag, asset, sums = latest(kind)
    name = asset["name"]
    total = asset.get("size") or 0
    with urllib.request.urlopen(urllib.request.Request(sums["browser_download_url"], headers=UA), timeout=30) as r:
        expected = parse_sha512(r.read().decode("utf-8", "replace"), name)
    if not expected:
        raise RuntimeError(tr("The checksum file could not be read, so the download can't be checked."))

    target = target_dir()
    target.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(target).free
    if total and free < total * 4:        # tarball + unpacked copy (about 3x) with some room
        raise RuntimeError(tr("Not enough free space: about {value:.1f} GB is needed, {value2:.1f} GB is free "
                              "in {target}."
                           ).format(value=total * 4 / 1e9, value2=free / 1e9, target=target))
    with tempfile.TemporaryDirectory(dir=target, prefix=".chira-download-") as tmp:
        archive = Path(tmp) / name
        sha = hashlib.sha512()
        done = 0
        req = urllib.request.Request(asset["browser_download_url"], headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r, open(archive, "wb") as f:
            while True:
                if cancelled():
                    raise RuntimeError(tr("Cancelled."))
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                progress(tr("Downloading {tag}… {value:.0f} / {value2:.0f} MB"
                         ).format(tag=tag, value=done / 1e6, value2=total / 1e6), done, total)
        progress(tr("Checking the download…"), total, total)
        if sha.hexdigest() != expected:
            raise RuntimeError(tr("The download was damaged (checksum mismatch). Please try again."))
        progress(tr("Unpacking (this takes a minute)…"), 0, 0)
        unpacked = Path(tmp) / "unpacked"
        unpacked.mkdir()
        with tarfile.open(archive) as t:
            t.extractall(unpacked, filter="data")
        folders = [p for p in unpacked.iterdir() if p.is_dir()]
        if len(folders) != 1 or not (folders[0] / "proton").is_file():
            raise RuntimeError(tr("The download did not contain a Proton build."))
        folder = folders[0]
        final = target / folder.name
        if final.exists():
            progress(tr("Done"), total, total)
            return folder.name, False
        folder.rename(final)
    progress(tr("Done"), total, total)
    return final.name, True
