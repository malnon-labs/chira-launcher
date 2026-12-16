"""Find save games (full / 100 % saves) for a library game on save-sharing sites.

Sites (checked 2026-11-11):
  doujin-savedata.blog.jp  DLsite / FANZA doujin games (adult): only when the adult-sites switch is on.
                           Its search finds RJ codes and Japanese title words, not English names.
  savegame.pro, savegamedownload.com, savesforgames.com: WordPress sites with PC (and console) saves; the
                           JSON search API is used, console-only posts are dropped.

No Qt here: search() runs in a worker thread and returns plain dicts.
"""
import html
import json
import re
import urllib.parse
from pathlib import Path

import chira_covers as covers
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
            hits.append({"site": "doujin-savedata", "title": html.unescape(title.group(1).replace("\\'", "'")),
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
        hits.append({"site": label, "title": title, "url": post["link"], "date": (post.get("date") or "")[:10]})
    return hits


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in ("pc", "save", "the")}


def relevant(hit, query):
    """Rough match: the post title shares most of the query's words (Latin), or contains the query
    (Japanese / RJ code)."""
    title = hit["title"]
    if JAPANESE.search(query) or covers.RJ_RE.fullmatch(query):
        return query.lower() in title.lower()
    want = _words(query)
    return bool(want) and len(want & _words(title)) >= max(1, (len(want) + 1) // 2)


def search(entry, query=None, progress=lambda text: None):
    """Hits for one game: [{"site", "title", "url", "date", "query"}], best sources first.

    query: a text typed by the user (searched as it is on every site) instead of the automatic ones."""
    asks = [("typed", query)] if query else queries(entry)
    hits, seen, errors = [], set(), []

    def add(found, text):
        for h in found:
            if h["url"] not in seen and (query or relevant(h, text)):
                seen.add(h["url"])
                hits.append({**h, "query": text})

    if covers.NSFW and site_on("doujin-savedata.blog.jp"):
        for kind, text in asks:
            if kind == "name":
                continue                              # the doujin site only knows Japanese titles and codes
            progress(f"doujin-savedata.blog.jp: {text}…")
            try:
                add(_doujin(text), text)
            except Exception as error:
                errors.append(f"doujin-savedata: {error}")
            if hits and kind == "rj":
                break                                 # an RJ code match is exact
    latin = [text for kind, text in asks if kind in ("name", "typed")][:2]
    for label, site in WP_SITES:
        if not site_on(label):
            continue
        for text in latin:
            progress(f"{label}: {text}…")
            try:
                add(_wordpress(label, site, text), text)
            except Exception as error:
                errors.append(f"{label}: {error}")
    return {"hits": hits, "errors": errors, "queries": [t for _, t in asks]}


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
