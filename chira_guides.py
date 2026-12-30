"""Guides and fixes from sites that need no login: Steam's community guides and PCGamingWiki. The same steps as
chira_forums, so one window shows both: find the game (find_threads), what it has on a topic (find_posts), read one
(read_post). A forum running XenForo only needs a line in chira_forums.FORUMS; any other kind of site needs a reader
like these. Asked only when the user does something, one request at a time.

No Qt here: the calls block, run them in a thread.
"""
import html
import json
import re
import time
import urllib.parse

import chira_covers as covers
import chira_forums as forums
import chira_saves as saves
from chira_i18n import tr

STEAM = forums.Forum("Steam guides", "steamcommunity.com")
WIKI = forums.Forum("PCGamingWiki", "www.pcgamingwiki.com")
SITES = (STEAM, WIKI)

STEAM_WORDS = {"saves": "save", "guides": "", "fixes": "fix", "translations": "translation", "mods": "mod"}

# A wiki page's sections, by the headings above them
WIKI_PARTS = {"saves": r"save game", "fixes": r"issues|essential improvements", "translations": r"localizations",
              "mods": r"essential improvements|modifications|\bmods?\b"}
WIKI_SKIP = re.compile(r"availability|monetization|notes|references|system requirements|issues|essential improvements"
                       r"|localizations|save game", re.I)

WAITS = (4, 12, 30)             # seconds between tries

_pages = {}                    # {title: its sections}: clicking through a page asks the wiki once


class NoAnswer(Exception):
    """The site refused; it has no login that could help."""


def _page(site, path):
    """A page as text. A busy site is asked again after a while. Steam often refuses programs its guide pages (429):
    then the window says so, and Open in browser shows the guide."""
    for wait in (*(WAITS if site != STEAM else WAITS[:1]), None):
        try:
            return forums.session(site).page(path)
        except forums.LoginNeeded as error:
            raise NoAnswer(tr("{name} refuses for now: try again later").format(name=site.name)) from error
        except Exception as error:
            if wait is None and getattr(error, "code", None) == 429:
                raise NoAnswer(tr("{name} refuses for now: try again later").format(name=site.name)) from error
            if wait is None or not saves.passing(error):
                raise
        time.sleep(wait)
        forums.check_open()


def known(site, entry):
    """The game's place on the site when Chira already knows it (its Steam page), or None."""
    if site != STEAM:
        return None
    page = {} if entry.get("cover_guess") else entry.get("cover_page") or {}
    ident = str(page.get("id") or "") if page.get("source") == "Steam" else ""
    ident = ident or next(iter(covers.ids_from_path(entry["path"])[1]), "")
    return _steam_game(ident, entry.get("site_name") or entry["name"]) if str(ident).isdigit() else None


def _steam_game(ident, title):
    return {"id": str(ident), "url": f"{STEAM.url}/app/{ident}/guides/", "title": title, "labels": [], "exact": True}


def find_threads(site, words, names=()):
    """The site's games with that name, the likely one first."""
    names = [n for n in (words, *names) if n]
    if site == STEAM:
        found = [_steam_game(i["id"], i.get("name") or "") for i in
                 covers._steam("storesearch/?cc=us&l=en&term=" + covers._q(words)).get("items", [])[:8] if i.get("id")]
    else:
        ask = "/w/api.php?action=query&format=json&"
        found = json.loads(_page(site, ask + "list=prefixsearch&pslimit=8&pssearch=" + covers._q(words)))
        found = (found.get("query") or {}).get("prefixsearch") or []
        if not found:
            found = json.loads(_page(site, ask + "list=search&srlimit=8&srsearch=" + covers._q(words)))
            found = (found.get("query") or {}).get("search") or []
        found = [{"id": f["title"], "url": _wiki_url(f["title"]), "title": f["title"], "labels": []} for f in found]

    def score(game):
        game["exact"] = any(covers.norm(game["title"]) == covers.norm(n) for n in names)
        return game["exact"], max((covers.near_score(game["title"], n) for n in names), default=0)
    return sorted(found, key=score, reverse=True)


def find_posts(site, thread, kind=None, words="", newest=False):
    """Guides (Steam) or sections of the page (wiki): [{"id", "url", "title", "snippet", "date", "number"}]."""
    return (_steam_guides if site == STEAM else _wiki_sections)(thread, kind, words.strip(), newest)


def read_post(site, post):
    """{"html", "author", "files"}, as chira_forums.read_post."""
    if site == STEAM:
        author, markup = _steam_guide(_page(site, "/sharedfiles/filedetails/?id=" + post["id"]))
    else:
        title, _, anchor = post["id"].partition("#")
        author = title
        markup = next((s["markup"] for s in _wiki_page(title) if s["anchor"] == anchor), "")
    return {"html": forums.clean_post(markup, site.url), "author": author, "files": forums._files(site, markup)}


# -- Steam --

def _steam_guides(app, kind, words, newest):
    query = [("browsefilter", "mostrecent" if newest else "toprated"), ("searchText", words or STEAM_WORDS.get(kind, ""))]
    if kind != "translations":
        query.append(("requiredtags[]", "english"))
    page = _page(STEAM, f"/app/{int(app)}/guides/?" + urllib.parse.urlencode(query))
    out = []
    for block in page.split('class="workshopItemCollection ')[1:]:
        ident = re.search(r'data-publishedfileid="(\d+)"', block)
        title = re.search(r'class="workshopItemTitle">(.*?)</div>', block, re.S)
        about = re.search(r'class="workshopItemShortDesc">(.*?)</div>', block, re.S)
        if ident and title:
            out.append({"id": ident.group(1), "url": f"{STEAM.url}/sharedfiles/filedetails/?id={ident.group(1)}",
                        "title": forums._text(title.group(1)), "snippet": forums._text(about.group(1)) if about else "",
                        "date": "", "number": ""})
    about = next((k[3] for k in forums.KINDS if k[0] == kind), "")
    if about and not words and not newest:
        out.sort(key=lambda g: not re.search(about, g["title"] + " " + g["snippet"], re.I))      # stable: Steam's order stays
    return out


def _steam_guide(page):
    author = re.search(r'class="workshopItemAuthorName[^>]*>(.*?)</|class="friendBlockContent">\s*([^<]+)', page, re.S)
    parts = []
    top = re.search(r'class="guideTopDescription"[^>]*>(.*?)</div>', page, re.S)
    if top:
        parts.append(f"<p><i>{top.group(1)}</i></p>")
    for block in page.split('class="subSection detailBox"')[1:]:
        title = re.search(r'class="subSectionTitle">(.*?)</div>', block, re.S)
        text = block.find('class="subSectionDesc">')
        if text < 0:
            continue
        body = block[text + len('class="subSectionDesc">'):]
        body = re.split(r'<div style="clear: both"></div>\s*</div>|<script|class="commentthread', body)[0]
        parts.append((f"<h3>{title.group(1)}</h3>" if title else "") + f"<div>{body}</div>")
    # Steam sends outside links through its own warning page: show where they really go
    markup = re.sub(r'https://steamcommunity\.com/linkfilter/\?(?:u|url)=([^"&]+)[^"]*',
                    lambda m: html.escape(urllib.parse.unquote(m.group(1))), "".join(parts))
    return forums._text(author.group(1) or author.group(2)) if author else "", markup


# -- PCGamingWiki --

def _wiki_url(title, anchor=""):
    return f"{WIKI.url}/wiki/{urllib.parse.quote(title.replace(' ', '_'), safe='/:()_,!')}" + (
        "#" + urllib.parse.quote(anchor, safe="/:()_,!.") if anchor else "")


def _wiki_page(title):
    """[{"anchor", "title", "path", "markup"}]: the page cut at its headings; path: all headings above it too."""
    if title not in _pages:
        answer = json.loads(_page(WIKI, "/w/api.php?action=parse&prop=text&redirects=1&format=json&formatversion=2&page="
                                  + covers._q(title)))
        if "parse" not in answer:
            raise NoAnswer(str((answer.get("error") or {}).get("info") or tr("The page is not there any more")))
        if len(_pages) > 20:
            _pages.clear()
        _pages[title] = _cut_wiki(answer["parse"]["text"])
    return _pages[title]


def _cut_wiki(text):
    text = re.sub(r"<sup[^>]*class=\"[^\"]*reference[^\"]*\"[^>]*>.*?</sup>", "", text, flags=re.S)
    heads = list(re.finditer(r"<h([2-6])[^>]*>(.*?)</h\1>", text, re.S))
    out, above = [], []
    for i, head in enumerate(heads):
        level = int(head.group(1))
        name = forums._text(re.sub(r'<span class="mw-editsection".*', "", head.group(2), flags=re.S))
        above = [(n, t) for n, t in above if n < level] + [(level, name)]
        anchor = re.search(r'class="mw-headline"[^>]*\bid="([^"]+)"', head.group(2)) or re.search(r'\bid="([^"]+)"', head.group(0))
        markup = text[head.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        if anchor and anchor.group(1) != "mw-toc-heading" and forums._text(markup):
            out.append({"anchor": html.unescape(anchor.group(1)), "title": name, "path": " › ".join(t for _, t in above),
                        "markup": markup})
    return out


def _wiki_sections(title, kind, words, _newest):
    want = words.lower().split()
    out = []
    for part in _wiki_page(title):
        text = forums._text(part["markup"])
        if want:
            fits = all(w in (part["path"] + " " + text).lower() for w in want)
        elif kind in WIKI_PARTS:
            fits = re.search(WIKI_PARTS[kind], part["path"], re.I)
        else:
            fits = not WIKI_SKIP.search(part["path"])
        if fits:
            out.append({"id": f"{title}#{part['anchor']}", "url": _wiki_url(title, part["anchor"]), "title": part["path"],
                        "snippet": text[:220], "date": "", "number": ""})
    return out
