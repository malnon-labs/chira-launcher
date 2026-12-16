"""Library search: every name a game has, and forgiveness for typos (no model, no network)."""
import functools
import re
import unicodedata

from chira_covers import has_japanese, romaji

NAME_FIELDS = ("name", "site_name", "name_original", "name_romaji")


def fold(text):
    """Lower case, full-width letters and accents made plain, katakana as hiragana."""
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    text = "".join(c for c in text if not "̀" <= c <= "ͯ")       # Latin accents, not dakuten
    text = unicodedata.normalize("NFC", text)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


@functools.lru_cache(maxsize=8192)
def _text(names, tags, rest):
    spoken = [romaji(n) or "" for n in names if has_japanese(n)]
    squashed = [re.sub(r"\W+", "", n) for n in names]
    loose = fold(" ".join([*names, *spoken, *squashed, *tags]))
    return loose, f"{loose} {fold(' '.join(rest))}"


def haystack(entry, tags=()):
    """(names, all) a game is found by. names: its names, AI search words and tags, where typos are forgiven;
    all: those plus folder and engine."""
    names = [entry.get(k) for k in NAME_FIELDS] + list(entry.get("name_latin") or [])
    names += list(entry.get("keywords") or [])
    return _text(tuple(n for n in names if n), tuple(tags), (entry.get("path", ""), entry.get("engine", "")))


@functools.lru_cache(maxsize=65536)
def _close(term, word, limit):
    """True when term is at most `limit` typos (wrong, missing, extra or swapped letter) from the start of
    word, so a half-typed word still matches."""
    if len(word) < len(term) - limit:
        return False
    word = word[:len(term) + limit]
    before, above = None, list(range(len(word) + 1))
    for i, a in enumerate(term, 1):
        row = [i]
        for j, b in enumerate(word, 1):
            d = min(above[j] + 1, row[j - 1] + 1, above[j - 1] + (a != b))
            if i > 1 and j > 1 and a == word[j - 2] and term[i - 2] == b:
                d = min(d, before[j - 2] + 1)
            row.append(d)
        if min(row) > limit:
            return False
        before, above = above, row
    return min(above) <= limit


def matches(query, texts):
    """[bool] per haystack: it holds every word of the query. A word found in no game at all is taken as a
    typo and matched loosely (4 letters or more)."""
    keep = [True] * len(texts)
    for term in fold(query).split():
        hits = [term in everything for _names, everything in texts]
        if len(term) >= 4 and not any(hits):
            limit = 1 if len(term) < 8 else 2
            hits = [any(_close(term, word, limit) for word in re.findall(r"\w+", names))
                    for names, _everything in texts]
        keep = [k and h for k, h in zip(keep, hits)]
    return keep
