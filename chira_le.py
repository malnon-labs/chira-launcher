"""Download Locale Emulator (Windows): runs old Japanese games as if Windows were Japanese. No Qt here.

The last release is final (the project is archived), so its checksum is pinned. One file, LECommonLibrary.dll, is
kept inside its own installer, which writes it when opened; it is taken out here, so nobody has to. The installer
(an Explorer menu) and the updater (goes online at every game start) are left out.
"""
import hashlib
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

from chira_i18n import tr
from chira_settings import DATA_DIR

URL = "https://github.com/xupefei/Locale-Emulator/releases/download/v2.5.0.1/Locale.Emulator.2.5.0.1.zip"
SHA256 = "808ff584426d52cc775ad6406da00622f454be95bd4c8fbca42eef4b7235ad5c"
LIBRARY = "LECommonLibrary.dll"
LIBRARY_AT = (0x4645, 17920)                 # where LEInstaller.exe of that release holds it: offset, length
LIBRARY_SHA256 = "6edbb48b891e3ee830e7b487f352d90044474a757905ff49d3b2abfdb980c211"
LEFT_OUT = ("LEInstaller.exe", "LEUpdater.exe")
UA = {"User-Agent": "chira-launcher"}


def folder():
    return DATA_DIR / "locale-emulator"


def _download():
    with urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=60) as answer:
        return answer.read(5_000_000)


def _check(data, digest):
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError(tr("The download was damaged (checksum mismatch). Please try again."))


def install():
    """Download, check and unpack it into Chira's own folder. Returns the path of LEProc.exe."""
    target = folder()
    data = _download()
    _check(data, SHA256)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        start, length = LIBRARY_AT
        library = archive.read("LEInstaller.exe")[start:start + length]
        _check(library, LIBRARY_SHA256)
        # not a tempfile folder: on Windows its tight permissions would stay after the move
        staged = target.with_name(target.name + ".new")
        shutil.rmtree(staged, ignore_errors=True)
        staged.mkdir(parents=True)
        archive.extractall(staged, [n for n in archive.namelist() if n not in LEFT_OUT])
    (staged / LIBRARY).write_bytes(library)
    if target.exists():
        shutil.rmtree(target)
    staged.replace(target)
    return target / "LEProc.exe"
