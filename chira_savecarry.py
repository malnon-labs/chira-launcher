"""Removing one of two copies of a game: which save files the removed copy has, and where they belong in the kept one.

Only finds and pairs them; chira_saveinstall.install copies, with a backup of what it replaces. Only folders that are
surely saves count (the engine's own save folder, or a folder named like one): files of another version of the game
must never be copied over the kept one. No Qt here.
"""
import filecmp
import os
import re
from pathlib import Path

from chira_savepaths import SAVE_FILE, crawl, engine_places

# next to the exe: RPG Maker's Save01.rvdata2, save.dat, progress.sav
LOOSE = re.compile(r"\.(sav|save|rpgsave|rmmzsave|es3|sol)$|^save.*\.(rvdata2?|rxdata|lsd|dat|json|bin)$", re.I)
SAVES = re.compile(r"^save[ _-]?(data|games?|files?|slots?)?s?[ _-]?\d*$", re.I)     # surely saves, whatever the files are called
MAYBE = re.compile(r"^(user[ _-]?data|storage|sav)[ _-]?\d*$", re.I)                          # may hold the game's own files too
NOT_SAVES = {"player.log", "player-prev.log", "output_log.txt", "desktop.ini", "thumbs.db"}
NOT_SAVE_DIRS = {"unity", "cache", "logs", "crashes", "shadercache"}


def _files(folder, root, sure):
    """The save files of one save folder; in the game's own folder, and one that may hold other things, only those
    that look like saves."""
    if folder == root:
        return sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and LOOSE.search(p.name))
    found = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in NOT_SAVE_DIRS]
        found += [Path(here) / f for f in files if f.lower() not in NOT_SAVES and not (Path(here) / f).is_symlink()]
    return sorted(p for p in found if sure or SAVE_FILE.search(p.name)
                  or any(SAVES.match(part) for part in p.relative_to(folder).parts[:-1]))


def save_folders(entry, appdata):
    """{folder: why} of the copy's save folders; why is None for one found by its name."""
    exe = Path(entry["path"])
    out = {Path(folder): why for folder, why in engine_places(exe, appdata)}
    out.setdefault(exe.parent, None)
    for folder, _why in crawl(exe, appdata, [entry.get("name") or ""]):
        if (SAVES.match(folder.name) or MAYBE.match(folder.name)) \
                and not any(folder == f or f != exe.parent and f in folder.parents for f in out):
            out[folder] = None
    return out


def plan(gone, keep, gone_appdata=None, keep_appdata=None):
    """[(source, destination, exists)] for the saves gone has and keep lacks or has differently. A save folder both
    copies share (the same prefix) needs nothing."""
    old, new = Path(gone["path"]).parent, Path(keep["path"]).parent
    same_place = {why: folder for folder, why in engine_places(keep["path"], keep_appdata)}
    pairs = [(old, new)]
    if gone_appdata and keep_appdata:
        pairs.append((Path(gone_appdata).parent, Path(keep_appdata).parent))
    result, taken = [], set()
    for folder, why in save_folders(gone, gone_appdata).items():
        if not folder.is_dir():
            continue
        target = same_place.get(why) if why else None
        if target is None:
            target = next((there / folder.relative_to(here) for here, there in pairs if folder.is_relative_to(here)), None)
        if target is None or target == folder:
            continue
        sure = bool(why) or bool(SAVES.match(folder.name)) or not folder.is_relative_to(old)
        for source in _files(folder, old, sure):
            dest = target / source.relative_to(folder)
            if dest in taken or dest == source:
                continue
            taken.add(dest)
            exists = dest.exists()
            if not (exists and filecmp.cmp(source, dest, shallow=False)):
                result.append((source, dest, exists))
    return result


def newest(paths):
    return max((p.stat().st_mtime for p in paths), default=0)
