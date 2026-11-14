"""Cover search. Blocking calls; run them in a thread.

Sources, in the order candidates() tries them:
  1. exact ids in the folder name: RY-<steam appid>, RJ<dlsite code>
  2. name search: F95zone, Steam, Ryuugames, Otomi Games, Kimochi, VNDB, DLsite
  3. Japanese titles learned from step 1-2 (DLsite names, VNDB original titles,
     Steam's Japanese name, RJ codes in result titles) searched automatically
  4. Bing Images (adult filter off) when the sites found little
Google Images refuses automated requests, so google_url() is for the browser.
"""

import html
import json
import re
import urllib.parse
import urllib.request
from chira_log import note_error

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
TIMEOUT = 12

# Adult / download sites are used only when the user allowed them (first-run question,
# Library ⋯ menu). The launcher sets NSFW at start.
NSFW = False
NSFW_SOURCES = {"DLsite", "F95zone", "Ryuugames", "Otomi", "Kimochi"}


def allowed(source):
    return NSFW or source not in NSFW_SOURCES
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿]")
RJ_RE = re.compile(r"(?<![A-Za-z0-9])RJ\d{6,8}(?!\d)", re.I)


MAX_RESPONSE = 15 * 1024 * 1024        # no page or cover is bigger; a host streaming more is cut off


def _get(url, data=None, headers=None, limit=MAX_RESPONSE):
    """GET/POST over http(s) only (urlopen would also read file:// and ftp:// links from search results),
    reading at most `limit` bytes."""
    scheme = urllib.parse.urlsplit(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"not a web address: {url[:80]}")
    request = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        length = response.headers.get("Content-Length")
        if length and length.isdigit() and int(length) > limit:
            raise ValueError("response too large")
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("response too large")
        return body


def _json(url, data=None, headers=None):
    return json.loads(_get(url, data, headers))


def _q(text):
    return urllib.parse.quote(text)


def download(url):
    data = _get(url)
    if len(data) < 1500:          # error pages / 1x1 placeholders
        raise ValueError("not an image")
    return data


def has_japanese(text):
    return bool(JAPANESE.search(text or ""))


def norm(text):
    return re.sub(r"[^a-z0-9぀-ヿ㐀-鿿]+", "", (text or "").lower())


def google_url(query):
    return "https://www.google.com/search?tbm=isch&safe=off&q=" + urllib.parse.quote_plus(query)


def _cand(source, title, url, **extra):
    return {"source": source, "title": html.unescape(title or ""), "url": url, **extra}


# ----------------------------------------------------------
# Ids in the path
# ----------------------------------------------------------

def ids_from_path(path):
    text = str(path)
    rj = list(dict.fromkeys(c.upper() for c in RJ_RE.findall(text)))
    steam = list(dict.fromkeys(re.findall(r"RY-(\d{6,8})(?!\d)", text)))
    return rj, steam


# ----------------------------------------------------------
# DLsite
# ----------------------------------------------------------

def dlsite_image(rj):
    digits = rj[2:]
    group = (int(digits) + 999) // 1000 * 1000
    return (f"https://img.dlsite.jp/modpub/images2/work/doujin/"
            f"RJ{group:0{len(digits)}d}/{rj}_img_main.jpg")


def dlsite_titles(codes):
    if not codes:
        return {}
    try:
        data = _json("https://www.dlsite.com/maniax/product/info/ajax?product_id=" + ",".join(codes))
    except Exception as error:
        note_error(error)
        data = None
    titles = ({k: v.get("work_name") for k, v in data.items() if isinstance(v, dict)}
              if isinstance(data, dict) else {})
    for code in codes[:3]:
        if not titles.get(code):
            title = dlsite_page_title(code)
            if title:
                titles[code] = title
    return titles


def dlsite_page_title(code):
    """Work title from the DLsite store page (the ajax API is empty for many works)."""
    try:
        page = _get(f"https://www.dlsite.com/maniax/work/=/product_id/{code}.html",
                    headers={"Cookie": "adultchecked=1; locale=ja_JP"}).decode("utf-8", "ignore")
    except Exception as error:
        note_error(error)
        return None
    m = re.search(r'id="work_name"[^>]*>\s*(?:<[^>]+>\s*)*([^<]+)', page)
    if not m:
        m = re.search(r'<meta property="og:title" content="([^"|]*?)\s*(?:\[[^\]]*\])?\s*\|', page)
    title = html.unescape(m.group(1)).strip() if m else ""
    return title or None


def dlsite_candidates(codes):
    titles = dlsite_titles(codes)
    return [_cand("DLsite", titles.get(c) or c, dlsite_image(c), id=c, ja=titles.get(c))
            for c in codes]


def dlsite_search(query, limit=4):
    page = _get("https://www.dlsite.com/maniax/fsr/=/language/jp/keyword/" + _q(query)
                + "/per_page/30/from/fs.header").decode("utf-8", "ignore")
    codes = list(dict.fromkeys(re.findall(r"product_id/(RJ\d{6,8})", page)))[:limit]
    return dlsite_candidates(codes)


# ----------------------------------------------------------
# Steam
# ----------------------------------------------------------

def steam_app(appid):
    data = _json(f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=basic")
    info = data.get(str(appid), {})
    if not info.get("success"):
        return None
    d = info["data"]
    ja = None
    try:
        jp = _json(f"https://store.steampowered.com/api/appdetails?appids={appid}"
                   f"&filters=basic&l=japanese")[str(appid)]["data"]["name"]
        ja = jp if has_japanese(jp) else None
    except Exception as error:
        note_error(error)
        pass
    return _cand("Steam", d.get("name", appid), d.get("header_image"), id=str(appid), ja=ja)


def steam_search(query, limit=2):
    data = _json("https://store.steampowered.com/api/storesearch/?cc=us&l=en&term=" + _q(query))
    result = []
    for item in data.get("items", [])[:limit]:
        app = steam_app(item["id"])
        if app and app["url"]:
            result.append(app)
    return result


# ----------------------------------------------------------
# F95zone (public "latest updates" search, no login needed)
# ----------------------------------------------------------

def f95_search(query, limit=4):
    data = _json("https://f95zone.to/sam/latest_alpha/latest_data.php?cmd=list&cat=games"
                 "&page=1&sort=likes&rows=10&search=" + _q(query))
    items = data.get("msg", {}).get("data", []) if isinstance(data, dict) else []
    return [_cand("F95zone", i.get("title"), i.get("cover"), id=str(i.get("thread_id")))
            for i in items[:limit] if i.get("cover")]


# ----------------------------------------------------------
# WordPress download sites (Ryuugames, Otomi Games, Kimochi)
# ----------------------------------------------------------

def _wp_search(site, label, query, limit=3):
    posts = _json(f"{site}/wp-json/wp/v2/posts?per_page={limit}&_fields=id,title,link,featured_media"
                  f"&search=" + _q(query))
    result = []
    for post in posts if isinstance(posts, list) else []:
        if not post.get("featured_media"):
            continue
        try:
            media = _json(f"{site}/wp-json/wp/v2/media/{post['featured_media']}?_fields=source_url")
        except Exception as error:
            note_error(error)
            continue
        title = html.unescape(post["title"]["rendered"])
        result.append(_cand(label, title, media.get("source_url"), link=post.get("link")))
    return result


def ryuugames_search(query):
    return _wp_search("https://www.ryuugames.com", "Ryuugames", query)


def otomi_search(query):
    return _wp_search("https://otomi-games.com", "Otomi", query)


def kimochi_search(query, limit=3):
    """Kimochi's REST API is closed; read its search results page instead."""
    page = _get("https://kimochi.info/?s=" + urllib.parse.quote_plus(query)).decode("utf-8", "ignore")
    result = []
    for m in re.finditer(r'<a[^>]+href="(https://kimochi\.info/[^"#?]+-[^"#?]*)"[^>]*>(.{0,800}?)</a>',
                         page, re.S):
        link, inner = m.groups()
        img = re.search(r'<img[^>]+src="(https://kimochi\.info/wp-content/uploads/[^"]+)"', inner)
        if not img or "kimochi-" in img.group(1):
            continue
        alt = re.search(r'alt="([^"]*)"', inner)
        slug = urllib.parse.unquote(link.rstrip("/").rsplit("/", 1)[-1])
        title = (alt.group(1) if alt and alt.group(1) else slug.replace("-", " "))
        result.append(_cand("Kimochi", title, img.group(1), link=link))
        if len(result) >= limit:
            break
    if not result:      # fall back to any upload that looks like a cover
        for src in re.findall(r'<img[^>]+src="(https://kimochi\.info/wp-content/uploads/[^"]+)"', page):
            if "kimochi-" not in src and not re.search(r"-\d{2,3}x\d{2,3}\.", src):
                result.append(_cand("Kimochi", query, src))
                if len(result) >= limit:
                    break
    return result


# ----------------------------------------------------------
# VNDB
# ----------------------------------------------------------

VNDB_SAFE_COVER = 0.2     # VNDB's average "sexual" vote of a cover (0 safe, 1 suggestive, 2 explicit): with adult
                          # sites off only clearly safe covers are offered (0.93 and 0.63 used to pass a < 1 test)


def vndb_search(query, limit=3):
    body = json.dumps({"filters": ["search", "=", query], "fields": "title,alttitle,image.url,image.sexual",
                       "results": limit}).encode()
    data = _json("https://api.vndb.org/kana/vn", body, {"Content-Type": "application/json"})
    return [_cand("VNDB", r["title"], r["image"]["url"], id=r["id"],
                  ja=r.get("alttitle") if has_japanese(r.get("alttitle")) else None)
            for r in data.get("results", [])
            if r.get("image") and (NSFW or (r["image"].get("sexual") or 0) < VNDB_SAFE_COVER)]


# ----------------------------------------------------------
# GOG, Epic Games Store, itch.io, Lutris (IGDB covers) — no login, no key
# ----------------------------------------------------------

def gog_search(query, limit=4):
    data = _json("https://catalog.gog.com/v1/catalog?limit=10&order=desc:score"
                 "&productType=in:game,pack&query=like:" + _q(query))
    target = norm(query)
    items = data.get("products", []) if isinstance(data, dict) else []
    items.sort(key=lambda p: norm(p.get("title")) != target)        # exact title first
    return [_cand("GOG", p.get("title"), p.get("coverHorizontal") or p.get("coverVertical"),
                  id=str(p.get("id")), link=f"https://www.gog.com/en/game/{p.get('slug')}",
                  tags=list(dict.fromkeys([g["name"] for g in p.get("genres", [])]
                                          + [t["name"] for t in p.get("tags", [])])))
            for p in items[:limit] if p.get("coverHorizontal") or p.get("coverVertical")]


EPIC_QUERY = ("query($q:String!){Catalog{searchStore(keywords:$q,count:6,country:\"US\","
              "locale:\"en-US\",category:\"games/edition/base\"){elements{title id "
              "keyImages{type url} tags{name groupName}}}}}")


def epic_search(query, limit=3):
    body = json.dumps({"query": EPIC_QUERY, "variables": {"q": query}}).encode()
    data = _json("https://store.epicgames.com/graphql", body, {"Content-Type": "application/json"})
    result = []
    for e in (((data.get("data") or {}).get("Catalog") or {}).get("searchStore") or {}).get("elements", []):
        images = {k["type"]: k["url"] for k in e.get("keyImages") or []}
        url = next((images[t] for t in ("OfferImageWide", "DieselStoreFrontWide", "OfferImageTall",
                                        "DieselStoreFrontTall", "Thumbnail") if images.get(t)), None)
        if url:
            tags = [t["name"] for t in e.get("tags") or []
                    if t.get("groupName") in ("genre", "feature", None) and t.get("name") != "Windows"]
            result.append(_cand("Epic", e.get("title"), url, id=e.get("id"), tags=tags))
        if len(result) >= limit:
            break
    return result


def itch_search(query, limit=4):
    page = _get("https://itch.io/search?q=" + urllib.parse.quote_plus(query)).decode("utf-8", "ignore")
    result = []
    for cell in page.split('class="game_cell ')[1:]:
        link = re.search(r'<a[^>]+href="([^"]+)"[^>]*class="title game_link"[^>]*>([^<]*)', cell)
        img = re.search(r'data-lazy_src="([^"]+)"', cell)
        if link and img:
            result.append(_cand("itch.io", link.group(2), img.group(1).replace("315x250%23c", "630x500%23c"),
                                link=link.group(1)))
        if len(result) >= limit:
            break
    return result


def itch_tags(link):
    page = _get(link).decode("utf-8", "ignore")
    tags = []
    for row in ("Genre", "Tags"):
        m = re.search(rf"<td>{row}</td>\s*<td>(.*?)</td>", page, re.S)
        if m:
            tags += [html.unescape(t).strip() for t in re.findall(r">([^<]+)</a>", m.group(1))]
    return [t for i, t in enumerate(tags) if t and t not in tags[:i]]


def lutris_search(query, limit=3):
    data = _json("https://lutris.net/api/games?search=" + _q(query))
    target = norm(query)
    items = sorted(data.get("results", []), key=lambda g: norm(g.get("name")) != target)
    return [_cand("Lutris", g.get("name"), g.get("coverart") or g.get("banner_url"), id=g.get("slug"))
            for g in items[:limit] if g.get("coverart") or g.get("banner_url")]


# ----------------------------------------------------------
# Bing Images (fallback, adult filter off)
# ----------------------------------------------------------

def bing_images(query, limit=6):
    page = _get(f"https://www.bing.com/images/search?adlt={'off' if NSFW else 'strict'}&form=HDRSC2&q="
                + urllib.parse.quote_plus(query)).decode("utf-8", "ignore")
    urls = []
    for raw in re.findall(r'murl&quot;:&quot;(.*?)&quot;', page):
        url = html.unescape(raw)
        if url not in urls:
            urls.append(url)
    titles = [html.unescape(t) for t in re.findall(r't&quot;:&quot;(.*?)&quot;', page)]
    return [_cand("Web (Bing)", titles[i] if i < len(titles) else query, u)
            for i, u in enumerate(urls[:limit])]


# ----------------------------------------------------------
# Combined search
# ----------------------------------------------------------

NAME_SOURCES = [
    ("F95zone", f95_search), ("Steam", steam_search), ("GOG", gog_search), ("Epic", epic_search),
    ("itch.io", itch_search), ("Ryuugames", ryuugames_search), ("Otomi", otomi_search),
    ("Kimochi", kimochi_search), ("VNDB", vndb_search), ("DLsite", dlsite_search),
    ("Lutris", lutris_search),
]
LATIN_ONLY = {"F95zone", "Steam", "GOG", "Epic", "itch.io", "Lutris"}     # skip Japanese queries
JA_SOURCES = [("DLsite", dlsite_search), ("VNDB", vndb_search), ("Otomi", otomi_search),
              ("Kimochi", kimochi_search)]


def candidates(path, queries, progress=None, want=8):
    """Yield candidate dicts, best first. progress(text) reports the current step."""
    seen_urls, seen_rj = set(), set()
    ja_titles = [q for q in queries if has_japanese(q)]
    searched = set()
    count = 0

    def note(text):
        if progress:
            progress(text)

    def take(items):
        nonlocal count
        for c in items:
            if not c or not c.get("url") or c["url"] in seen_urls:
                continue
            seen_urls.add(c["url"])
            if c.get("ja") and c["ja"] not in ja_titles:
                ja_titles.append(c["ja"])
            if c["source"] == "DLsite":
                seen_rj.add(c.get("id"))
            count += 1
            yield c

    def run(label, func, *args):
        note(f"Searching {label}…")
        try:
            return func(*args) or []
        except Exception as error:
            note_error(error)
            return []

    def rj_followups(items):
        """RJ codes in other sites' titles/links lead to DLsite (cover + Japanese title)."""
        codes = []
        for c in items:
            for code in RJ_RE.findall(f"{c.get('title', '')} {c.get('link', '')}"):
                code = code.upper()
                if code not in seen_rj and code not in codes:
                    codes.append(code)
        return dlsite_candidates(codes[:3]) if codes and NSFW else []

    # 1. exact ids
    rj, steam = ids_from_path(path)
    if not NSFW:
        rj = []
    if rj:
        yield from take(run("DLsite", dlsite_candidates, rj))
        for code in rj[:1]:                 # mirrors, in case DLsite's image is gone
            for label, func in (("Ryuugames", ryuugames_search), ("Otomi", otomi_search),
                                ("Kimochi", kimochi_search)):
                yield from take(run(label, func, code))
    for appid in steam:
        yield from take(run("Steam", lambda a=appid: [steam_app(a)]))

    # 2. names
    for q in queries:
        if not q or q.lower() in searched:
            continue
        searched.add(q.lower())
        for label, func in NAME_SOURCES:
            if not allowed(label) or has_japanese(q) and label in LATIN_ONLY:
                continue
            items = run(label, func, q)
            yield from take(items)
            yield from take(rj_followups(items))

    # 3. Japanese titles learned on the way
    for title in ja_titles[:3]:
        if title.lower() in searched:
            continue
        searched.add(title.lower())
        for label, func in JA_SOURCES:
            if not allowed(label):
                continue
            items = run(f"{label} (Japanese)", func, title)
            yield from take(items)
            yield from take(rj_followups(items))

    # 4. web image search when the sites found little
    if count < want:
        for q in (ja_titles[:1] + [q for q in queries if q])[:2]:
            items = run("Bing Images", bing_images, f"{q} game")
            yield from take(rj_followups(items))
            yield from take(items)
    note("")


def confident(path, queries):
    """Covers safe to pick without asking, best first: exact ids, exact title matches."""
    found = []
    rj, steam = ids_from_path(path)
    try:
        for appid in steam[:1]:
            app = steam_app(appid)
            if app and app["url"]:
                found.append(app)
        if rj and NSFW:
            found += dlsite_candidates(rj[:1])
            for func in (ryuugames_search, otomi_search, kimochi_search):
                try:
                    found += [c for c in func(rj[0]) if rj[0].lower() in
                              f"{c['title']} {c.get('link', '')} {c['url']}".lower()][:1]
                except Exception as error:
                    note_error(error)
                    pass
        for q in queries[:2]:
            target = norm(q)
            if len(target) < 4:
                continue
            for label, func in (("F95zone", f95_search), ("Steam", steam_search), ("GOG", gog_search),
                                ("Epic", epic_search), ("itch.io", itch_search), ("VNDB", vndb_search),
                                ("Lutris", lutris_search)):
                if not allowed(label) or has_japanese(q) and label in LATIN_ONLY:
                    continue
                try:
                    for c in func(q):
                        title = norm(re.sub(r"\[[^\]]*\]|\([^)]*\)", "", c["title"]))
                        if title == target or norm(c.get("ja")) == target:
                            found.append(c)
                except Exception as error:
                    note_error(error)
                    pass
            if found:
                break
    except Exception as error:
        note_error(error)
        pass
    return found


# ----------------------------------------------------------
# Game title from the matched sites (English if possible)
# ----------------------------------------------------------

ENG_MARK = re.compile(r"\[(?:ENG|English)\]|【(?:ENG|English)】|\(ENG\)", re.I)
CODE_ONLY = re.compile(r"\s*(?:RJ|RA|VJ|BJ)\d{6,8}\s*", re.I)


def translate(text, target="en"):
    """Machine translation (Google's free endpoint, no key). None on failure."""
    data = _json("https://translate.googleapis.com/translate_a/single?client=gtx"
                 f"&sl=auto&tl={target}&dt=t&q=" + _q(text))
    out = "".join(part[0] for part in data[0] if part and part[0]).strip()
    return out if out and out != text else None


def best_title(found, queries=()):
    """Best English name for a game from confident() results.

    Returns {"title", "source", "original"} or None. Order: Steam / F95 titles
    (English), a site post marked [ENG], a machine translation of the Japanese
    title (DLsite first), then any romaji title as it is.
    """
    def usable(title):
        return title and not CODE_ONLY.fullmatch(title)

    for source in ("Steam", "GOG", "Epic", "F95zone", "itch.io", "Lutris"):
        for c in found:
            if c["source"] == source and usable(c["title"]) and not has_japanese(c["title"]):
                return {"title": c["title"], "source": source, "original": c.get("ja")}
    for c in found:
        if ENG_MARK.search(c["title"]) and not has_japanese(ENG_MARK.sub("", c["title"])):
            return {"title": ENG_MARK.sub(" ", c["title"]).strip(), "source": c["source"],
                    "original": None}
    latin = []
    for c in found:
        t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", c["title"] or "")
        t = re.sub(r"\s+", " ", t).strip(" -–~")
        if usable(t) and not has_japanese(t) and len(t) > 2 and t not in latin:
            latin.append(t)
    japanese = []
    for c in found:
        for t in (c.get("ja"), c["title"]):
            if usable(t) and has_japanese(t) and t not in japanese:
                japanese.append(t)
    japanese += [q for q in queries if has_japanese(q) and q not in japanese]
    for original in japanese[:1]:
        masked = bool(re.search(r"[○●◯〇＊×]", original))     # DLsite hides words with ○
        try:
            english = None if masked and latin else translate(re.sub(r"\[[^\]]*\]", " ", original).strip())
        except Exception as error:
            note_error(error)
            english = None
        if english and not has_japanese(english):
            # AI may still improve it (a site title may already be English)
            return {"title": english, "source": "machine translation", "original": original,
                    "latin": latin, "ai": bool(latin) or masked}
    for c in found:
        if usable(c["title"]) and not has_japanese(c["title"]):
            return {"title": c["title"], "source": c["source"], "ai": True, "latin": latin,
                    "original": japanese[0] if japanese else None}
    return None


# ----------------------------------------------------------
# Manual web search (browser) — private window, filters off
# ----------------------------------------------------------

WEB_SEARCHES = [
    ("Google Images", "https://www.google.com/search?tbm=isch&safe=off&q={}"),
    ("Bing Images", "https://www.bing.com/images/search?adlt=off&q={}"),
    ("Yandex Images", "https://yandex.com/images/search?family=no&text={}"),
]


def web_search_url(template, query):
    url = template.format(urllib.parse.quote_plus(query))
    if not NSFW:      # safe search on
        url = (url.replace("safe=off", "safe=active").replace("adlt=off", "adlt=strict")
               .replace("family=no", "family=yes"))
    return url


# ----------------------------------------------------------
# Site tags
# ----------------------------------------------------------

def _clean_title(title):
    """'[ENG] Komadori Inn (V1.1.1) (RJ0123)' -> 'komadoriinn' for matching."""
    title = re.sub(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】", " ", html.unescape(title or ""))
    title = re.sub(r"\bv?\d+(?:\.\d+)+\w*", " ", title, flags=re.I)
    return norm(title)


def f95_thread_tags(thread_id):
    page = _get(f"https://f95zone.to/threads/{thread_id}/").decode("utf-8", "ignore")
    tags = []
    for slug in re.findall(r'class="tagItem tagItem--tag_([^"\s]+)', page):
        name = urllib.parse.unquote(slug).replace("-", " ")
        if name not in tags:
            tags.append(name)
    return tags


def _wp_tags(site, query, must_contain=None, title_match=None):
    """Tags + categories of the first matching post on a WordPress site."""
    posts = _json(f"{site}/wp-json/wp/v2/posts?per_page=5&_fields=id,title,link,tags,categories"
                  f"&search=" + _q(query))
    for post in posts if isinstance(posts, list) else []:
        text = f"{post['title']['rendered']} {post.get('link', '')}"
        if must_contain and must_contain.lower() not in text.lower():
            continue
        if title_match and _clean_title(post["title"]["rendered"]) != title_match:
            continue
        names = []
        for kind in ("tags", "categories"):
            ids = post.get(kind) or []
            if ids:
                items = _json(f"{site}/wp-json/wp/v2/{kind}?per_page=50&_fields=name&include="
                              + ",".join(map(str, ids)))
                names += [html.unescape(i["name"]) for i in items]
        return [n for n in names if n.lower() not in ("uncategorized", "games", "game")]
    return []


def dlsite_genres(rj):
    page = _get(f"https://www.dlsite.com/maniax/work/=/product_id/{rj}.html",
                headers={"Cookie": "adultchecked=1"}).decode("utf-8", "ignore")
    return list(dict.fromkeys(re.findall(r'genre/\d+/from/work\.genre[^"]*"[^>]*>([^<]{1,30})<', page)))


def steam_genres(appid):
    data = _json(f"https://store.steampowered.com/api/appdetails?appids={appid}&filters=genres")
    info = data.get(str(appid), {})
    return [g["description"] for g in info.get("data", {}).get("genres", [])] if info.get("success") else []


def vndb_tags(query, limit=12):
    body = json.dumps({"filters": ["search", "=", query],
                       "fields": "title,alttitle,tags.name,tags.rating,tags.spoiler,tags.category",
                       "results": 3}).encode()
    data = _json("https://api.vndb.org/kana/vn", body, {"Content-Type": "application/json"})
    target = norm(query)
    for vn in data.get("results", []):
        if target in (norm(vn["title"]), norm(vn.get("alttitle"))):
            tags = sorted((t for t in vn.get("tags", []) if t.get("spoiler", 0) == 0
                           and (NSFW or t.get("category") != "ero")),
                          key=lambda t: -t.get("rating", 0))
            return [t["name"] for t in tags[:limit]]
    return []


def site_tags(path, queries, progress=None):
    """{source: [tags]} from sites where this exact game was found (by id or exact title)."""
    result = {}
    rj, steam = ids_from_path(path)

    def add(source, func, *args):
        if progress:
            progress(source)
        try:
            tags = func(*args)
        except Exception as error:
            note_error(error)
            return
        if tags:
            result.setdefault(source, [])
            result[source] += [t for t in tags if t not in result[source]]

    if rj and NSFW:
        add("DLsite", dlsite_genres, rj[0])
        add("Ryuugames", _wp_tags, "https://www.ryuugames.com", rj[0], rj[0])
        add("Otomi", _wp_tags, "https://otomi-games.com", rj[0], rj[0])
    for appid in steam[:1]:
        add("Steam", steam_genres, appid)
        try:
            app = steam_app(appid)
            if app and app["title"] not in queries:
                queries = [app["title"]] + list(queries)
        except Exception as error:
            note_error(error)
            pass

    for q in queries[:3]:
        target = _clean_title(q)
        if len(target) < 4:
            continue
        if "Steam" not in result and not has_japanese(q):
            try:
                for item in steam_search(q):
                    if _clean_title(item["title"]) == target:
                        add("Steam", steam_genres, item["id"])
                        break
            except Exception as error:
                note_error(error)
                pass
        for label, func in (("GOG", gog_search), ("Epic", epic_search), ("itch.io", itch_search)):
            if label in result or has_japanese(q):
                continue
            try:
                for item in func(q):
                    if _clean_title(item["title"]) == target:
                        if label == "itch.io":
                            add(label, itch_tags, item["link"])
                        elif item.get("tags"):
                            add(label, lambda t=item["tags"]: t)
                        break
            except Exception as error:
                note_error(error)
                pass
        if "F95zone" not in result and NSFW:
            try:
                for item in f95_search(q, limit=6):
                    if _clean_title(item["title"]) == target:
                        add("F95zone", f95_thread_tags, item["id"])
                        break
            except Exception as error:
                note_error(error)
                pass
        if "Ryuugames" not in result and NSFW:
            add("Ryuugames", _wp_tags, "https://www.ryuugames.com", q, None, target)
        if "Otomi" not in result and NSFW:
            add("Otomi", _wp_tags, "https://otomi-games.com", q, None, target)
        if "VNDB" not in result:
            add("VNDB", vndb_tags, q)
    return result
