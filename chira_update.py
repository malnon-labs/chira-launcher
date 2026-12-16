"""Update from inside the launcher (only when asked) and the pre-filled bug report link.

The newest release is read from GitHub, the AppImage is checked against the .sha256 published next to it and
swapped into the running one's place; the old file is kept as <name>.old as the way back.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from chira_diagnose import strip_paths
from chira_i18n import tr
from chira_settings import APP_VERSION

REPO = "malnon-labs/chira-launcher"
PAGE = f"https://github.com/{REPO}"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
UA = {"User-Agent": "chira-launcher-update"}
LINK_LIMIT = 7500           # GitHub refuses longer links
# The Cloudflare Worker behind "Send anonymously" (bugreport-worker/). Empty = the button is not shown.
REPORT_URL = os.environ.get("CHIRA_REPORT_URL", "https://chira-bugreport.malnon-labs.workers.dev")


def _open(url, timeout=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def _numbers(version):
    return [int(n) for n in re.findall(r"\d+", version)]


def newer(version, current=APP_VERSION):
    return _numbers(version) > _numbers(current)


def _release(release):
    """{"version", "date", "notes", "page", "name", "url", "size", "sha256_url"}; the last four are None when
    it has no AppImage."""
    assets = {a.get("name") or "": a for a in release.get("assets", [])}
    name = next((n for n in assets if n.endswith(".AppImage")), None)
    sums = assets.get(f"{name}.sha256")
    return {"version": release.get("tag_name", "").lstrip("v"), "notes": release.get("body") or "",
            "date": (release.get("published_at") or "")[:10],
            "page": release.get("html_url") or PAGE, "name": name,
            "url": assets[name]["browser_download_url"] if name else None,
            "size": assets[name].get("size") if name else None,
            "sha256_url": sums["browser_download_url"] if sums else None}


def releases(api=API):
    """Every published release (no drafts or previews), newest version first."""
    with _open(api) as response:
        found = [_release(r) for r in json.load(response) if not (r.get("draft") or r.get("prerelease"))]
    return sorted(found, key=lambda r: _numbers(r["version"]), reverse=True)


def running_appimage():
    """The AppImage being run, or None (from source). The AppImage runtime sets APPIMAGE and APPDIR; both are
    also inherited by whatever another AppImage (a terminal, an editor) starts, so the running program must be
    the one inside APPDIR."""
    path, folder = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not (getattr(sys, "frozen", False) and path and folder and Path(path).is_file()):
        return None
    return Path(path) if Path(sys.executable).is_relative_to(folder) else None


def install(release, current, progress=lambda done, total: None, cancelled=lambda: False):
    """Download the release's AppImage, check it, and put it in current's place (current -> current.old)."""
    if not release.get("url") or not release.get("sha256_url"):
        raise RuntimeError("This release has no AppImage with a checksum, so it can't be installed from here.")
    with _open(release["sha256_url"]) as response:
        words = response.read().decode("utf-8", "replace").split()
    expected = words[0].lower() if words else ""
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise RuntimeError("The checksum file could not be read, so the download can't be checked.")
    current = Path(current)
    with open(current, "rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() == expected:
            return                  # installed already (not restarted yet): the .old copy must stay the old one

    def stop_if_cancelled():
        if cancelled():
            raise RuntimeError("Cancelled.")
    spool, name = tempfile.mkstemp(dir=current.parent, prefix=current.name + ".", suffix=".part")
    part = Path(name)               # its own file: a download still winding down can't take this one away
    digest, done, total = hashlib.sha256(), 0, release.get("size") or 0
    try:
        with os.fdopen(spool, "wb") as handle, _open(release["url"], 60) as response:
            while True:
                stop_if_cancelled()
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress(done, total)
        if digest.hexdigest() != expected:
            raise RuntimeError("The download was damaged (checksum mismatch). Please try again.")
        part.chmod(0o755)
        stop_if_cancelled()
        old = current.with_name(current.name + ".old")
        old.unlink(missing_ok=True)
        try:                                   # a second name: the current one never goes missing
            os.link(current, old)
        except OSError:                        # a drive without hard links (exFAT)
            shutil.copy2(current, old)
        os.replace(part, current)
    finally:
        part.unlink(missing_ok=True)


def _without_user(text):
    """No home folder and no user name, also in paths already shortened or on a drive (/run/media/<user>/…)."""
    home = Path.home()
    text = text.replace(str(home), "~")
    return re.sub(rf"(?<=[/\\]){re.escape(home.name)}(?![\w.-])", "user", text) if home.name else text


def report_text(diagnosis=""):
    """The body of a new bug report, for the user to read and edit before anything is sent."""
    try:
        distro = platform.freedesktop_os_release().get("PRETTY_NAME", "?")
    except OSError:
        distro = "?"
    desktop = f"{os.environ.get('XDG_CURRENT_DESKTOP', '?')} ({os.environ.get('XDG_SESSION_TYPE', '?')})"
    from PySide6.QtCore import qVersion
    lines = ["**What happened**", "(what you did, what you expected, what happened instead)", "",
             "**Your setup**",
             f"- Chira {APP_VERSION}, {'AppImage' if running_appimage() else 'from source'}",
             f"- Distribution: {distro} · kernel {platform.release()}",
             f"- Desktop: {desktop}",
             f"- Python {platform.python_version()} · Qt {qVersion()}"]
    text = "\n".join(lines) + "\n"
    if not diagnosis:
        return text
    rows = strip_paths(_without_user(diagnosis.strip())).splitlines()
    note = []
    while True:             # cut here, where the user sees it, and with room left to type
        report = text + "\n".join(["", "**Last Diagnose**", "```", *rows, "```", *note]) + "\n"
        if len(_link(report)) <= LINK_LIMIT - 800 or not rows:
            return report
        rows = rows[:len(rows) * 9 // 10]
        note = ["(shortened to fit a link; the whole report: Diagnose → Copy report)"]


def _link(body):
    return f"{PAGE}/issues/new?" + urlencode({"labels": "bug", "body": body}, quote_via=quote)


def too_long(body):
    return len(_link(body)) > LINK_LIMIT


def send_report(text, contact):
    """POST the report as the user sees it. Raises with a readable reason when it was not taken."""
    data = json.dumps({"text": text, "contact": contact, "version": APP_VERSION},
                      ensure_ascii=False).encode()
    request = urllib.request.Request(REPORT_URL, data=data, method="POST",
                                     headers={"User-Agent": "chira-launcher-report", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20):
            pass
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 429:
            raise RuntimeError(tr("Too many reports right now. Try again in a minute.")) from None
        raise RuntimeError(tr("The report server answered {code}.").format(code=error.code)) from None


def parse_body(url):
    return parse_qs(urlsplit(url).query)["body"][0]


def issue_url(body):
    while too_long(body):
        body = body[:len(body) * LINK_LIMIT // len(_link(body)) - 80] + "\n(cut: paste the rest from the clipboard)"
    return _link(body)
