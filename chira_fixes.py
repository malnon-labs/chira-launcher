"""Diagnose → This fixed it: the user's own notes of what solved an error, offered again when a similar error shows up
in any game. Kept in the settings folder only; error lines are already without paths (chira_diagnose.clean_line). No AI.

A game that works again no longer logs its error, so the errors Diagnose showed last are remembered per game until
the user comes back to say what helped.
"""
import re
import time

from chira_library import load_json, save_json
from chira_settings import CONFIG_DIR

FILE = CONFIG_DIR / "fixes.json"
CUT = 140                      # clean_line cuts lines here
VARIES = re.compile(r"needed by [^)]*|[\w.+-]+\.exe\b|0x[0-9a-f]+|\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b|\d+")
KEPT_GAMES = 200


def _load():
    data = load_json(FILE, {}, dict)
    rules, last = data.get("rules"), data.get("last")
    text = lambda value: isinstance(value, str) and bool(value)
    return {"rules": [r for r in (rules if isinstance(rules, list) else [])
                      if isinstance(r, dict) and text(r.get("line")) and text(r.get("text"))],
            "last": {exe: kept for exe, kept in (last if isinstance(last, dict) else {}).items()
                     if isinstance(kept, dict) and isinstance(kept.get("lines"), list) and all(map(text, kept["lines"]))
                     and isinstance(kept.get("fix", ""), str) and isinstance(kept.get("when", 0), (int, float))}}


def key(line):
    """The line without what differs from game to game and run to run: the game's exe, addresses, numbers."""
    return re.sub(r"\s+", " ", VARIES.sub("#", line.lower())).strip()


def similar(one, other):
    """The same error in another run or game. One other word (another DLL, read or write) makes it another error."""
    a, b = key(one), key(other)
    if max(len(one), len(other)) >= CUT:            # cut off at another place when the names before it differ in length
        end = min(len(a), len(b)) - 12
        return end > 40 and a[:end] == b[:end]
    return a == b


def error_lines(result):
    """The errors of a diagnosis, the likely cause first: the first fatal event, known problems, other error lines."""
    lines = [e["line"] for e in result.get("events", [])] + [f["line"] for f in result["findings"]] \
        + [e["clean"] for e in result["errors"]]
    out = {}
    for line in lines:
        if line and len(line) >= 8:
            out.setdefault(key(line), line)
    return list(out.values())


def remember(exe, result, fix=None):
    """Keep what Diagnose showed for this game when something went wrong. fix: the option applied for it."""
    data, exe = _load(), str(exe)
    old = data["last"].get(exe) or {}
    serious = result is not None and (result.get("events") or any(f.get("certainty") == "known" for f in result["findings"]))
    if serious or result is not None and result["findings"] and not old:       # a hint in a good run doesn't replace a crash
        lines = error_lines(result)[:8]
        same = any(similar(a, b) for a in lines[:3] for b in old.get("lines", [])[:3])
        new = {"lines": lines, "fix": old.get("fix", "") if same else "", "when": time.time()}
    else:
        new = old
    if fix is not None and new:
        new = {**new, "fix": fix}
    if not new or new == old:
        return
    data["last"][exe] = new
    for path in sorted(data["last"], key=lambda p: data["last"][p].get("when", 0))[:-KEPT_GAMES]:
        del data["last"][path]
    save_json(FILE, data)


def last(exe):
    """{"lines", "fix"} remembered for the game, or {}."""
    return _load()["last"].get(str(exe)) or {}


def add(exe, game, line, text):
    """The user's word that text solved line. The game's remembered error is settled."""
    data = _load()
    data["rules"] = [r for r in data["rules"] if not (key(r["line"]) == key(line) and r["text"] == text)]
    data["rules"].append({"line": line, "text": text, "game": game, "date": time.strftime("%Y-%m-%d")})
    data["last"].pop(str(exe), None)
    save_json(FILE, data)


def forget(rule):
    data = _load()
    data["rules"] = [r for r in data["rules"] if r != rule]
    save_json(FILE, data)


def matching(result):
    """The user's fixes for errors like the ones found, the best first, each once."""
    lines = error_lines(result)
    ranked = []
    for rule in _load()["rules"]:
        place = next((n for n, line in enumerate(lines) if similar(rule["line"], line)), None)
        if place is not None:
            ranked.append((place, rule))
    return [rule for _place, rule in sorted(ranked, key=lambda r: r[0])]
