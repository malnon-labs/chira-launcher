"""Find save games (full / 100 % saves) for a library game on save-sharing sites.

Sites (checked 2026-11-11):
  doujin-savedata.blog.jp  DLsite / FANZA doujin games (adult): only when the adult-sites switch is on.
                           Its search finds RJ codes and Japanese title words, not English names.
  savegame.pro, savegamedownload.com, savesforgames.com: WordPress sites with PC (and console) saves; the
                           JSON search API is used, console-only posts are dropped.

No Qt here: search() runs in a worker thread and returns plain dicts.
"""
import html
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path

import chira_covers as covers
from chira_i18n import tr
from chira_library import GENERIC_NAMES, display_name

DOUJIN_SITE = "https://doujin-savedata.blog.jp"
WP_SITES = [("SaveGame.Pro", "https://savegame.pro"),
            ("SaveGameDownload", "https://savegamedownload.com"),
            ("Saves for Games", "https://savesforgames.com")]
CONSOLE = re.compile(r"\b(PS[2-5]|PSP|PS ?Vita|Xbox( One| 360| Series)?|Switch|Wii U?|3DS)\b", re.I)
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿]")

# Search engines for the "Search in browser" menu. {q} = the URL-quoted search text. The adult-filter
# parameters are switched off only while the adult-sites switch is on.
ENGINES = [
    ("Google", "https://www.google.com/search?q={q}", "&safe=off", "&safe=active"),
    ("Bing", "https://www.bing.com/search?q={q}", "&adlt=off", "&adlt=strict"),
    ("DuckDuckGo", "https://duckduckgo.com/?q={q}", "&kp=-2", "&kp=1"),
    ("Yandex", "https://yandex.com/search/?text={q}", "&family=no", "&family=yes"),
]
SITE_SEARCHES = [            # (name, URL, adult)
    ("doujin-savedata.blog.jp", DOUJIN_SITE + "/search?q={q}", True),
    ("SaveGame.Pro", "https://savegame.pro/?s={q}", False),
    ("SaveGameDownload", "https://savegamedownload.com/?s={q}", False),
    ("Saves for Games", "https://savesforgames.com/?s={q}", False),
]


ENGINE_NAMES = [e[0] for e in ENGINES]
# for Settings → Sites searched; the manifest is chira_savepaths' list of save folders (MANIFEST_LABEL)
SITES = ["doujin-savedata.blog.jp"] + [label for label, _ in WP_SITES] + ["Ludusavi manifest"]
OFF = set()          # save sites the user switched off; the launcher sets it at start


def site_on(label):
    return label not in OFF


def browser_searches(main, latin=None, japanese=None, engine="Google"):
    """[(label, url)] for the "Search in browser" menu: the chosen engine's searches, then the sites' own
    search pages (label "" = separator).

    main: the best search text (RJ code, Japanese title or typed); latin: an English/romaji name (F95zone and
    the general web know games by those); japanese: the Japanese title. Few words find more, so the general
    search is just "<name> save download"."""
    q = urllib.parse.quote_plus
    name = latin or main
    _, url, adult_on, adult_off = next((e for e in ENGINES if e[0] == engine), ENGINES[0])
    filt = adult_on if covers.NSFW else adult_off
    texts = ["{name} save download".format(name=name)]
    if japanese:
        texts.append(f"{japanese} セーブデータ")
    if covers.NSFW:
        texts += [f"site:f95zone.to {name} save", f"site:doujin-savedata.blog.jp {main}"]
    out = [(text, url.format(q=q(text)) + filt) for text in texts]
    out.append(("", ""))
    for label, site_url, adult in SITE_SEARCHES:
        if covers.NSFW or not adult:
            text = main if adult else name
            out.append((f"{label}: {text}", site_url.format(q=urllib.parse.quote(text))))
    return out


def rj_codes(entry):
    """RJ codes from the game's path and anything the library learned about it (site links, titles)."""
    text = entry.get("path", "") + " " + json.dumps(entry, ensure_ascii=False)
    return list(dict.fromkeys(c.upper() for c in covers.RJ_RE.findall(text)))


def queries(entry):
    """What to search for, best first: (kind, text). kind: rj | japanese | name."""
    out = [("rj", code) for code in rj_codes(entry)]
    for text in (entry.get("name_original"), entry.get("name")):
        if text and JAPANESE.search(text):
            clean = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)", " ", text).strip()
            out.append(("japanese", clean))
            short = re.split(r"[～〜~]", clean)[0].strip()       # main title without the subtitle
            if len(short) >= 3 and short != clean:
                out.append(("japanese", short))
    names = [entry.get("site_name"), entry.get("name")]
    machine = entry.get("site_name_source") in ("machine translation", "AI translation")
    if machine and covers.LANGUAGE != "en":     # the save sites are in English: search the game's other names
        folder = display_name(entry.get("path", ""))
        names = [entry.get("name") if entry.get("custom_name") else None, entry.get("name_romaji"),
                 *(entry.get("name_latin") or []), None if covers.RJ_RE.fullmatch(folder) or folder.lower() in GENERIC_NAMES else folder,
                 *names]                       # last: it may be an English title from before the change
    for text in names:
        if text and not JAPANESE.search(text) and _words(text):
            out.append(("name", text))
    seen, result = set(), []
    for kind, text in out:
        if text.lower() not in seen:
            seen.add(text.lower())
            result.append((kind, text))
    return result


def _doujin(query):
    page = covers._get(f"{DOUJIN_SITE}/search?q=" + urllib.parse.quote(query)).decode("utf-8", "ignore")
    hits = []
    for block in re.findall(r"ld_blog_vars\.articles\.push\(\{(.*?)\}\);", page, re.S):
        link = re.search(r"permalink\s*:\s*'([^']+/archives/\d+\.html)'", block)
        title = re.search(r"title\s*:\s*'((?:[^'\\]|\\.)*)'", block)
        date = re.search(r"date\s*:\s*'([^']*)'", block)
        if link and title:
            hits.append({"site": "doujin-savedata", "title": covers.no_markup(html.unescape(title.group(1).replace("\\'", "'"))),
                         "url": link.group(1), "date": (date.group(1) if date else "")[:10]})
    return hits


def _wordpress(label, site, query, limit=6):
    data = covers._json(f"{site}/wp-json/wp/v2/posts?per_page={limit}&_fields=title,link,date&search="
                        + urllib.parse.quote(query))
    hits = []
    for post in data if isinstance(data, list) else []:
        title = html.unescape(re.sub(r"<[^>]+>", "", post.get("title", {}).get("rendered", ""))).strip()
        if not title or not post.get("link"):
            continue
        if CONSOLE.search(title) and not re.search(r"\bPC\b", title):
            continue                                  # console saves are no use here
        hits.append({"site": label, "title": covers.no_markup(title), "url": post["link"], "date": (post.get("date") or "")[:10]})
    return hits


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in ("pc", "save", "the")}


def relevant(hit, query):
    """Rough match: the post title shares most of the query's words (Latin), or contains the query
    (Japanese / RJ code)."""
    title = hit["title"]
    if JAPANESE.search(query) or covers.RJ_RE.fullmatch(query):
        return query.lower() in title.lower()
    want, near = _words(EDITION.sub("", query)), closeness(title, query)
    return near == 0 or near < 3 and bool(want) and len(want & _words(title)) >= -(-len(want) * 2 // 3)


# what the save sites write around a game's name: "PC – Celeste", "Celeste 100% Completed Save"
AROUND = re.compile(r"^\W*(?:(?:pc|steam|windows)\s*[-–—:|]\s*|save(?:d|s)?(?: games?| files?)? for )|(?<=\w)\W+(?:\d+\s*%.*|(?:pc\s+)?save(?:d|s|game)?\b.*|savegame.*)$", re.I)


EDITION = re.compile(r"\W*\b(?:goty|(?:game of the year|complete|ultimate|definitive|deluxe|enhanced|special|gold|legendary)"
                     r"\s+edition)\b.*$", re.I)


def closeness(title, query):
    """0: the post is about just this game; 1: its name and more (a subtitle, a sequel); 2: the words are in there;
    3: the short name is only the end of another game's ("The Wolf Among Us" for "Among Us")."""
    if JAPANESE.search(query) or covers.RJ_RE.fullmatch(query):
        return 0
    words = lambda text: re.findall(r"[^\W_]+", text.lower().replace("'", "").replace("’", ""))      # noqa: E731
    title = re.sub(r"\s+", " ", title)[:200]
    want, bare = words(EDITION.sub("", query)) or words(query), AROUND.sub("", AROUND.sub("", title))
    have = words(bare)
    if have == want or "".join(have) == "".join(want):
        return 0
    owner = re.match(r".{1,30}?['’]s ", bare)                 # Marvel's Spider-Man, Sid Meier's Civilization VI
    if have[:len(want)] == want or owner and words(bare[owner.end():])[:len(want)] == want:
        return 1
    before = have[-len(want) - 1] if len(have) > len(want) else ""
    if len(want) <= 2 and have[-len(want):] == want and not re.fullmatch(r"\d+|[ivx]+", before) and not re.search(
            r"(?:^|[-–—:|\]\)])\s*(?:the\s+)?" + r"\W+".join(map(re.escape, want)) + r"\W*$", bare.lower()):
        return 3
    return 2


# A save site gets one question at a time, GAP seconds apart: asked eight things at once, one of them stopped
# answering, asked alone it takes half a second. One that doesn't answer is asked again after these waits.
GAP = 1.0
RETRY = (5, 15, 45, 120, 300)
_turns = {}                      # {site: [lock, time of the last answer]}
_turns_lock = threading.Lock()


def _ask(label, call):
    with _turns_lock:
        turn = _turns.setdefault(label, [threading.Lock(), 0.0])
    with turn[0]:
        time.sleep(max(0, min(GAP, turn[1] + GAP - time.monotonic())))
        try:
            return call()
        finally:
            turn[1] = time.monotonic()


def passing(error):
    """A failure that may be over soon: no answer in time, no connection, too many requests, a broken server."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 425, 429, 500, 502, 503, 504)
    return isinstance(error, (OSError, http.client.HTTPException))


def _wait_wish(error):
    """The seconds a site asks to be left alone (Retry-After), at most ten minutes."""
    wish = str((getattr(error, "headers", None) or {}).get("Retry-After") or "")
    return min(int(wish), 600) if wish.isdigit() else 0


def search(entry, query=None, progress=lambda text: None, only=None, is_open=lambda: True):
    """Hits for one game: {"hits": [{"site", "title", "url", "date", "query"}], best first, "errors", "queries",
    "final": the errors that asking again won't change, "again": [(site, text)] that may answer later,
    "wait": seconds a site asked for}.

    query: a text typed by the user (searched as it is on every site) instead of the automatic ones.
    only: an earlier answer's "again": ask just those. is_open: nothing more is asked once it is false
    ("stopped": some site was left out)."""
    asks = [("typed", query)] if query else queries(entry)
    hits, seen, errors, final, again, waits, stopped = [], set(), [], [], [], [0], []

    def look(label, name, text, call):
        if only is not None and (label, text) not in only:
            return
        if not is_open():
            stopped.append(label)
            return
        progress(f"{label}: {text}…")
        try:
            found = _ask(label, lambda: call() if is_open() else stopped.append(label) or [])       # it may have waited for its turn
        except Exception as error:
            errors.append(f"{name}: {error}")
            if passing(error):
                again.append((label, text))
                waits.append(_wait_wish(error))
            else:
                final.append(errors[-1])
            return
        for h in found:
            if h["url"] not in seen and (query or relevant(h, text)):
                seen.add(h["url"])
                hits.append({**h, "query": text})

    if covers.NSFW and site_on("doujin-savedata.blog.jp"):
        for kind, text in asks:
            if kind == "name":
                continue                              # the doujin site only knows Japanese titles and codes
            look("doujin-savedata.blog.jp", "doujin-savedata", text, lambda: _doujin(text))
            if hits and kind == "rj":
                break                                 # an RJ code match is exact
    latin = [text for kind, text in asks if kind in ("name", "typed")][:2]
    for label, site in WP_SITES:
        if site_on(label):
            for text in latin:
                look(label, label, text, lambda: _wordpress(label, site, text))
    if not query:
        hits.sort(key=lambda h: min(closeness(h["title"], t) for _, t in asks))      # the same: best sites first
    return {"hits": hits, "errors": errors, "queries": [t for _, t in asks], "final": final, "again": again,
            "wait": max(waits), "stopped": bool(stopped)}


def patient_search(entry, query=None, progress=lambda text: None, is_open=lambda: True, waits=RETRY[:3],
                   given_up=None):
    """search() that asks sites which didn't answer again, when nothing was found without them.

    given_up: a set for a run over many games; a site that stayed silent through all waits is asked once per game after that,
    until it answers. One that wants to be left alone longer than the waits is not waited for."""
    given_up = set() if given_up is None else given_up
    result = search(entry, query, progress, is_open=is_open)
    given_up.intersection_update({site for site, _ in result["again"]})
    for wait in waits:
        if result["hits"] or not {site for site, _ in result["again"]} - given_up or result["wait"] > max(waits):
            break
        end = time.monotonic() + max(wait, result["wait"])
        progress(tr("{sites} did not answer: trying again in {seconds} s").format(
            sites=", ".join(dict.fromkeys(site for site, _ in result["again"])), seconds=round(end - time.monotonic())))
        while time.monotonic() < end:
            if not is_open():
                return result
            time.sleep(0.2)
        answer = search(entry, query, progress, result["again"], is_open)
        result = {**answer, "queries": result["queries"], "errors": result["final"] + answer["errors"],
                  "final": result["final"] + answer["final"]}
    if not result["hits"]:
        given_up.update(site for site, _ in result["again"])
    return result


def save_folders(exe, prefix_appdata=None):
    """Where this game probably keeps its saves (existing folders first). For the "Open save folder" button."""
    exe = Path(exe)
    root = exe.parent
    candidates = [root / "www" / "save", root / "save", root / "Save", root / "SaveData", root / "savedata",
                  root / "game" / "saves", root / "UserData"]
    if prefix_appdata:
        appdata = Path(prefix_appdata)
        name = exe.stem
        candidates += [appdata / "Roaming" / "RenPy", appdata / "LocalLow", appdata / "Local" / name,
                       appdata / "Roaming" / name]
    existing = [c for c in candidates if c.is_dir()]
    # RPG Maker VX Ace / XP / 2000 keep Save01.rvdata2 etc. next to the exe
    if any(root.glob("Save*.rvdata*")) or any(root.glob("Save*.rxdata")) or any(root.glob("Save*.lsd")):
        existing.insert(0, root)
    return existing
