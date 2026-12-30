"""Find duplicate games: the same game in the library more than once, as another version (v0.9 / v1.0) or another
shop's edition (DLsite / Steam, other title language, other exe name). Only finds and merges what the user
picks: nothing is removed here.

No Qt here.
"""
import re
from pathlib import Path

from chira_library import GENERIC_EXES, GENERIC_NAMES, KEPT_FIELDS, games_dir_of
from chira_search import NAME_FIELDS, fold

BRACKETS = re.compile(r"\[[^\]\d]*\]|\([^)\d]*\)|【[^】\d]*】|（[^）\d]*）")    # no digits: "(Part 2)" stays
VERSION = re.compile(r"(?i)(?<![a-z0-9])v(?:er(?:sion)?)?\.?\s*(\d+(?:\.\d+)*[a-z]?)(?![a-z0-9])"
                     r"|(?<![a-z0-9.])(\d+(?:\.\d+)+[a-z]?)(?![a-z0-9])")
# only "v1.2" / "Ver 1.2" counts as a version inside a name ("Tale 2.5" is another game)
NAME_VERSION = re.compile(r"(?i)(?<![a-z0-9])v(?:er(?:sion)?)?\.?\s*\d+(?:\.\d+)*[a-z]?(?![a-z0-9])")
EXTRA_WORDS = re.compile(r"(?i)\b(deluxe|complete|definitive|special|full|edition|ed|remaster(ed)?|"
                         r"english|eng|en|japanese|jp|jpn|steam|dlsite|demo|trial|patched|uncensored)\b")
SHOP_CODE = re.compile(r"(?i)(?<![a-z0-9])([RVB]J)\s?(\d{6,8})(?![0-9])")


def title_keys(entry):
    """The cleaned titles a game is matched by: names without version, brackets and edition words."""
    keys = set()
    names = [entry.get(k) for k in NAME_FIELDS] + list(entry.get("name_latin") or [])
    for name in filter(None, names):
        text = NAME_VERSION.sub(" ", fold(str(name)))
        text = BRACKETS.sub(" ", text)
        text = EXTRA_WORDS.sub(" ", text)
        key = re.sub(r"[\W_]+", "", text)
        long_enough = len(key) >= 4 or (len(key) >= 2 and not key.isascii())
        if long_enough and key not in GENERIC_NAMES and key not in {g.replace(" ", "") for g in GENERIC_EXES}:
            keys.add("t:" + key)
    return keys


def shop_keys(entry):
    """DLsite product codes (RJ01234567) in the game's folder names: the same code is the same game."""
    parts = Path(entry.get("path", "")).parent.parts[-2:]       # the game's folder and the one above it
    return {f"c:{m.group(1).upper()}{m.group(2)}" for part in parts for m in SHOP_CODE.finditer(part)}


def group_key(games):
    """What "Not the same game" remembers: exactly these copies (a new copy asks again)."""
    return "|".join(sorted(e["path"] for e in games))


def groups(games, dismissed=()):
    """[[entry, …]] of games that look like one game, two or more each; the user's dismissed groups left out."""
    games = list(games)
    parent = list(range(len(games)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    owner = {}
    for i, entry in enumerate(games):
        for key in title_keys(entry) | shop_keys(entry):
            if key in owner:
                parent[root(i)] = root(owner[key])
            else:
                owner[key] = i
    together = {}
    for i in range(len(games)):
        together.setdefault(root(i), []).append(games[i])
    skip = [set(key.split("|")) for key in dismissed]           # some of the dismissed copies: still dismissed
    found = [sorted(g, key=lambda e: e["name"].lower()) for g in together.values()
             if len(g) > 1 and not any({e["path"] for e in g} <= s for s in skip)]
    return sorted(found, key=lambda g: g[0]["name"].lower())


def version_folders(exe):
    """The folder names that may carry the game's version, the exe's own folder first; never the games folder
    or what is above it. In a folder that may be a group ("2024.11"), only a "v1.2" counts."""
    root = games_dir_of(exe)
    if root is None:
        return [f.name for f in exe.parents[:2]]
    names = []
    for folder in exe.parents[:3]:
        if folder == root:
            break
        name = folder.name
        if folder.parent == root and folder != exe.parent:
            m = NAME_VERSION.search(name)
            name = m.group(0) if m else ""
        names.append(name)
    return names


def version(entry):
    """The version written in the game's name or folders ("1.02"), or ""."""
    for text in (entry.get("name", ""), *version_folders(Path(entry.get("path", "")))):
        m = VERSION.search(text or "")
        if m:
            return m.group(1) or m.group(2)
    return ""


def merge_into(keep, gone):
    """Carry what the copy being removed had to the copy kept: play time and dates add up, notes and tags join,
    rating and status fill in where the kept copy has none. They leave gone, so History doesn't count them twice."""
    keep["play_seconds"] = (keep.get("play_seconds") or 0) + (gone.get("play_seconds") or 0)
    keep["play_count"] = (keep.get("play_count") or 0) + (gone.get("play_count") or 0)
    firsts = [t for t in (keep.get("first_played"), gone.get("first_played")) if t]
    lasts = [t for t in (keep.get("last_played"), gone.get("last_played")) if t]
    if firsts:
        keep["first_played"] = min(firsts)
    if lasts:
        keep["last_played"] = max(lasts)
    days = dict(keep.get("play_days") or {})
    for day, seconds in (gone.get("play_days") or {}).items():
        days[day] = round(days.get(day, 0) + seconds, 1)
    if days:
        keep["play_days"] = days
    mine, theirs = (keep.get("notes") or "").strip(), (gone.get("notes") or "").strip()
    if theirs and theirs not in mine:
        keep["notes"] = f"{mine}\n\n{theirs}" if mine else theirs
    tags = list(keep.get("tags") or [])
    tags += [t for t in gone.get("tags") or [] if t not in tags]
    if tags:
        keep["tags"] = tags
    for field in ("rating", "status"):
        if not keep.get(field) and gone.get(field):
            keep[field] = gone[field]
    for field in KEPT_FIELDS:
        gone.pop(field, None)
