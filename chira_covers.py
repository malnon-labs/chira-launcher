"""Cover search. Blocking calls; run them in a thread.

Sources, in the order candidates() tries them:
  1. exact ids in the folder name: RY-<steam appid>, RJ<dlsite code>
  2. name search: F95zone, Steam, Ryuugames, Otomi Games, Kimochi, VNDB, DLsite
  3. Japanese titles learned from step 1-2 (DLsite names, VNDB original titles,
     Steam's Japanese name, RJ codes in result titles) searched automatically
  4. Bing Images (adult filter off) when the sites found little
"""

import html
import json
import re
import urllib.error
import time
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
import chira_i18n as i18n
from chira_i18n import tr
from chira_log import note_error

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
TIMEOUT = 12

# Adult / download sites are used only when the user allowed them (first-run question,
# Library ⋯ menu). The launcher sets NSFW at start.
NSFW = False
LANGUAGE = "en"            # what names and descriptions are machine-translated into; the launcher sets it
NSFW_SOURCES = {"DLsite", "F95zone", "Ryuugames", "Otomi", "Kimochi"}


# Sites the user switched off (Settings → Library → Sites searched); the launcher sets it at start.
OFF = set()
SITES = ["Steam", "GOG", "Epic", "itch.io", "VNDB", "Lutris", "Web (Bing)",
         "DLsite", "F95zone", "Ryuugames", "Otomi", "Kimochi"]      # every source, for the Settings list


def allowed(source):
    return (NSFW or source not in NSFW_SOURCES) and source not in OFF
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿]")
RJ_RE = re.compile(r"(?<![A-Za-z0-9])RJ\d{6,8}(?!\d)", re.I)


MAX_RESPONSE = 15 * 1024 * 1024        # no page or cover is bigger; a host streaming more is cut off


DEADLINE = 60          # seconds for a whole page or picture; TIMEOUT is only per read


def check_web(url):
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError(f"not a web address: {url[:80]}")


OPENERS = {}           # host -> open(request, timeout) of a site the user is logged in to (chira_forums.connect)


def opener_for(url):
    """What opens url: the user's login for that site (or a part of it, like attachments.…), else nothing special."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return next((o for site, o in OPENERS.items() if host == site or host.endswith("." + site)), urllib.request.urlopen)


class TooSlow(ValueError, TimeoutError):
    """The whole answer took longer than DEADLINE."""


def _get(url, data=None, headers=None, limit=MAX_RESPONSE, open_url=None):
    """GET/POST over http(s) only (urlopen would also read file:// and ftp:// links from search results),
    reading at most `limit` bytes."""
    check_web(url)
    request = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    deadline = time.monotonic() + DEADLINE
    with (open_url or opener_for(url))(request, timeout=TIMEOUT) as response:
        if hasattr(response, "geturl"):
            check_web(response.geturl())          # a redirect may lead to ftp://
        length = response.headers.get("Content-Length")
        if length and length.isdigit() and int(length) > limit:
            raise ValueError("response too large")
        read = getattr(response, "read1", response.read)
        body = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise TooSlow("the answer takes too long")
            chunk = read(min(256 * 1024, limit + 1 - len(body)))
            if not chunk:
                return bytes(body)
            body += chunk
            if len(body) > limit:
                raise ValueError("response too large")


def parallel(calls):
    """Run zero-argument callables at once (each is a network round trip); results in the order given.
    A call that raises gives None, after being logged."""
    calls = list(calls)
    if len(calls) < 2:
        return [_safe(c) for c in calls]
    with ThreadPoolExecutor(max_workers=min(len(calls), 8)) as pool:
        return list(pool.map(_safe, calls))


def _safe(call):
    try:
        return call()
    except Exception as error:
        note_error(error)
        return None


def _json(url, data=None, headers=None):
    return json.loads(_get(url, data, headers))


def _q(text):
    return urllib.parse.quote(text)


# Site furniture that is not a game's cover: ad banners (OtakuFans "otkf" GIFs on Kimochi, 971x120 strips on
# Ryuugames), logos, headers. Matched on the image URL, before anything is downloaded.
AD_URL = re.compile(r"/(?:otkf|ads?|banners?|sponsors?|promo)/|/(?:\d+_)?(?:new[-_])?(?:otkf|banner|logo|advert)[^/]*$"
                    r"|[_-]\d{3,4}x\d{2,3}(?:_[a-z]{2})?\.gif$|/ryuu-ui/", re.I)
BANNER_RATIO = 4.5        # wider (or taller) than this is a strip ad, not a cover; real wide covers reach ~3.7
MIN_SIDE = 100


def is_ad(url):
    return bool(AD_URL.search(urllib.parse.urlsplit(url or "").path))


def image_size(data):
    """(width, height) from a PNG, GIF, JPEG or WebP header, or None when it can't be read."""
    import struct
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = data[12:16]
            if kind == b"VP8X":
                return (int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1)
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    except Exception:
        return None
    return None


def download(url):
    if is_ad(url):
        raise ValueError("an ad or site banner, not a cover")
    data = _get(url)
    if len(data) < 1500 or data[:200].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):    # error pages / 1x1 placeholders
        raise ValueError("not an image")
    size = image_size(data)
    if size and all(size):
        w, h = size
        if min(w, h) < MIN_SIDE or max(w / h, h / w) > BANNER_RATIO:
            raise ValueError(f"a {w}x{h} banner or icon, not a cover")
    return data


def has_japanese(text):
    return bool(JAPANESE.search(text or ""))


def plain_digits(text):
    """Full-width letters and digits, and Ⅱ as one character, written the usual way (NFKC would also turn ™ into TM)."""
    return re.sub("[\uff01-\uff5e\u2160-\u217f]+", lambda m: unicodedata.normalize("NFKC", m.group(0)), text or "")


def norm(text):
    return re.sub(r"[^a-z0-9぀-ヿ㐀-鿿]+", "", plain_digits(text).lower())


# ----------------------------------------------------------
# Kana titles as romaji, so "Harukaze" can be matched to DLsite's "はるかぜ！"
# ----------------------------------------------------------

_KANA = ("a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho "
         "ma mi mu me mo ya yu yo ra ri ru re ro wa wo n ga gi gu ge go za ji zu ze zo da ji zu de do "
         "ba bi bu be bo pa pi pu pe po").split()
_KANA_ROWS = {}
for _i, _ch in enumerate("あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
                         "がぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽ"):
    _KANA_ROWS[_ch] = _KANA[_i]
_KANA_ROWS.update({"ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o", "ゔ": "vu"})
_SMALL_Y = {"ゃ": "a", "ゅ": "u", "ょ": "o"}


def romaji(text):
    """Hepburn-ish romaji of a hiragana/katakana text, or None when it holds anything else readable
    (kanji, latin letters): then the reading is unknown and no match is claimed."""
    text = re.split(r"[！!？?～~―\-]|\s-", re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）", "", text or ""))[0].strip()
    text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)      # katakana -> hiragana
    out, double = [], False
    for c in text:
        if c == "っ":
            double = True
        elif c == "ー":
            out.append(out[-1][-1:] if out else "")
        elif c in _SMALL_Y and out:
            base = out.pop()
            if base.endswith("i"):                  # ki + ya -> kya, shi + yo -> sho, ji + yu -> ju
                base = base[:-1]
                out.append(base + ("" if base in ("j", "sh", "ch") else "y") + _SMALL_Y[c])
            else:
                out.append(base + _SMALL_Y[c])
        elif c in _KANA_ROWS:
            syllable = _KANA_ROWS[c]
            if double:
                syllable = syllable[0] + syllable
                double = False
            out.append(syllable)
        elif re.match(r"[A-Za-z0-9㐀-鿿]", c):
            return None
    return "".join(out)


def reading_key(text):
    """Spelling variants of one reading made equal: shi/si, tsu/tu, long vowels, jo/zyo, ..."""
    text = re.sub(r"[^a-z]", "", (text or "").lower())
    for a, b in (("sh", "s"), ("ch", "t"), ("ts", "t"), ("j", "zy"), ("fu", "hu"), ("zyi", "zi"),
                 ("ou", "o"), ("oo", "o"), ("uu", "u"), ("aa", "a"), ("ii", "i"), ("ee", "e")):
        text = text.replace(a, b)
    return text.replace("syi", "si").replace("tyi", "ti")


def no_markup(text):
    """A title from a website, where "<img …>" can't become a tag in a label, tooltip or question of the app."""
    return re.sub(r"<(?=\s*[A-Za-z/!?])", "‹", text or "")


def _cand(source, title, url, **extra):
    return {"source": source, "title": no_markup(html.unescape(title or "")), "url": url, **extra}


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
    """DLsite's own search. Spaces must be "+": "%20" gets 403 Forbidden."""
    page = _get("https://www.dlsite.com/maniax/fsr/=/language/jp/keyword/" + urllib.parse.quote_plus(query)
                + "/per_page/30/from/fs.header").decode("utf-8", "ignore")
    codes = list(dict.fromkeys(re.findall(r"product_id/(RJ\d{6,8})", page)))[:limit]
    return dlsite_candidates(codes)


# ----------------------------------------------------------
# Steam
# ----------------------------------------------------------

# Steam answers about 200 requests in 5 minutes, then refuses (403 / 429) for a while. So every answer is kept
# while Chira runs, and after a refusal Steam is left alone for STEAM_PAUSE; the library asks again for the games
# it missed (LibraryMixin.steam_again).
STEAM_PAUSE = 330
STEAM_KEPT = {}                 # {url: answer}
STEAM_REFUSED = [None]          # time.monotonic() of the last refusal


class SteamBusy(Exception):
    """Steam refuses for now."""


def steam_wait():
    """Seconds until Steam may be asked again (0: now)."""
    return 0 if STEAM_REFUSED[0] is None else max(0, STEAM_REFUSED[0] + STEAM_PAUSE - time.monotonic())


def _steam(path):
    url = "https://store.steampowered.com/api/" + path
    if url in STEAM_KEPT:
        return STEAM_KEPT[url]
    if steam_wait():
        raise SteamBusy("Steam gets too many requests; asked again later")
    try:
        data = _json(url)
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            STEAM_REFUSED[0] = time.monotonic()
        raise
    if not isinstance(data, dict):              # "null" is another way it refuses
        STEAM_REFUSED[0] = time.monotonic()
        raise SteamBusy("Steam gave no answer; asked again later")
    if len(STEAM_KEPT) >= 400:
        STEAM_KEPT.clear()
    STEAM_KEPT[url] = data
    return data


def steam_data(appid):
    """Everything Chira shows of one Steam game, in one request; {} when Steam has no such game."""
    info = _steam(f"appdetails?appids={appid}&l=english&filters=basic,genres,screenshots").get(str(appid)) or {}
    return info.get("data") or {} if info.get("success") else {}


ROMAJI = re.compile(r"(?:(?:[kgnhbpmr]y|sh|ch|ts|[kgsztdnhbpmyrwjf])?[aeiou]|n(?![aeiou])|([kstp])(?=\1))+", re.I)


def romaji_like(text):
    """Could be Japanese in Latin letters: "Sakura no Mori"."""
    words = re.findall(r"[^\W\d_]+", text)
    return len("".join(words)) >= 4 and all(ROMAJI.fullmatch(w) for w in words)


def steam_app(appid, query=None):
    """query: what was searched; the Japanese title is only asked for when it can matter for that."""
    d = steam_data(appid)
    if not d:
        return None
    ja = None
    if query is None or has_japanese(query) or romaji_like(query) or norm(query) == norm(d.get("name")):
        try:
            jp = _steam(f"appdetails?appids={appid}&filters=basic&l=japanese")[str(appid)]["data"]["name"]
            ja = jp if has_japanese(jp) else None
        except Exception as error:
            note_error(error)
    return _cand("Steam", d.get("name", appid), d.get("header_image"), id=str(appid), ja=ja)


def steam_search(query, limit=2):
    data = _steam("storesearch/?cc=us&l=en&term=" + _q(query))
    result = []
    for item in data.get("items", [])[:limit]:
        app = steam_app(item["id"], query)
        if app and app["url"]:
            result.append(app)
    return result


# ----------------------------------------------------------
# F95zone ("latest updates" search). Since late 2026 it wants a login (403 "You have to be logged in"):
# without one (Settings → Forum logins) it is not asked again after the first refusal until the launcher restarts.
# ----------------------------------------------------------

F95_REFUSED = [False]


def f95_search(query, limit=4):
    if F95_REFUSED[0]:
        return []
    try:
        data = _f95_list(query)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            F95_REFUSED[0] = True
            return []
        raise
    items = data.get("msg", {}).get("data", []) if isinstance(data, dict) else []
    return [_cand("F95zone", i.get("title"), i.get("cover"), id=str(i.get("thread_id")))
            for i in items[:limit] if i.get("cover")]


def _f95_list(query):
    return _json("https://f95zone.to/sam/latest_alpha/latest_data.php?cmd=list&cat=games"
                 "&page=1&sort=likes&rows=10&search=" + _q(query))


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
        result.append(_cand(label, title, media.get("source_url"), link=post.get("link"), id=post.get("id")))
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
        if not img or "kimochi-" in img.group(1) or is_ad(img.group(1)):
            continue
        alt = re.search(r'alt="([^"]*)"', inner)
        slug = urllib.parse.unquote(link.rstrip("/").rsplit("/", 1)[-1])
        title = (alt.group(1) if alt and alt.group(1) else slug.replace("-", " "))
        result.append(_cand("Kimochi", title, img.group(1), link=link))
        if len(result) >= limit:
            break
    if not result:      # fall back to any upload that looks like a cover
        for src in re.findall(r'<img[^>]+src="(https://kimochi\.info/wp-content/uploads/[^"]+)"', page):
            if ("kimochi-" not in src and not re.search(r"-\d{2,3}x\d{2,3}\.", src) and not is_ad(src)
                    and re.search(r"/uploads/\d{4}/\d{2}/", src)):
                result.append(_cand("Kimochi", query, src, guess=True))   # title unknown: never auto-picked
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


def candidates(path, queries, progress=None, want=8, off=()):
    """Yield candidate dicts, best first. progress(text) reports the current step; off: sites left out this time."""
    def on(site):
        return allowed(site) and site not in off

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
            if not c or not c.get("url") or c["url"] in seen_urls or is_ad(c["url"]):
                continue
            seen_urls.add(c["url"])
            if c.get("ja") and c["ja"] not in ja_titles:
                ja_titles.append(c["ja"])
            if c["source"] == "DLsite":
                seen_rj.add(c.get("id"))
            count += 1
            yield c

    def run(label, func, *args):
        note(tr("Searching {label}…").format(label=label))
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
        return dlsite_candidates(codes[:3]) if codes and on("DLsite") else []

    # 1. exact ids
    rj, steam = ids_from_path(path)
    if not NSFW:
        rj = []
    if rj:
        if on("DLsite"):
            yield from take(run("DLsite", dlsite_candidates, rj))
        for code in rj[:1]:                 # mirrors, in case DLsite's image is gone
            for label, func in (("Ryuugames", ryuugames_search), ("Otomi", otomi_search),
                                ("Kimochi", kimochi_search)):
                if on(label):
                    yield from take(run(label, func, code))
    for appid in steam if on("Steam") else ():
        yield from take(run("Steam", lambda a=appid: [steam_app(a)]))

    # 2. names
    for q in queries:
        if not q or q.lower() in searched:
            continue
        searched.add(q.lower())
        for label, func in NAME_SOURCES:
            if not on(label) or has_japanese(q) and label in LATIN_ONLY:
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
            if not on(label):
                continue
            items = run(tr("{label} (Japanese)").format(label=label), func, title)
            yield from take(items)
            yield from take(rj_followups(items))

    # 4. web image search when the sites found little
    if count < want and on("Web (Bing)"):
        for q in (ja_titles[:1] + [q for q in queries if q])[:2]:
            items = run("Bing Images", bing_images, f"{q} game")
            yield from take(rj_followups(items))
            yield from take(items)
    note("")


VERSION_TAIL = re.compile(r"[\s_-]+(?:v(?:er)?\.?\s?\d[\w.]*|\d+(?:\.\d+){1,3}[a-z]?)\s*$", re.I)


def bare_title(title):
    """A download site's post title without its tags: "[ENG] Moonlit Shrine (V1.05) (RJ100001)" ->
    "Moonlit Shrine". Brackets of every kind, RJ codes and a trailing version go; a sequel number stays."""
    title = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）", " ", title or "")
    title = CODE_ONLY.sub(" ", title)
    for _ in range(2):
        title = VERSION_TAIL.sub("", title.strip())
    return title.strip()


def plain_name(text):
    """A name as search words: no tags, codes or version, words written together taken apart."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", plain_digits(bare_title(text)))
    text = re.sub(r"(?i)\bv(?:er)?\.?\s?\d[\w.]*|\b\d+(?:\.\d+)+\w*", " ", text.replace("_", " "))
    return re.sub(r"[^\w']+", " ", text).strip()


ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def numbers(name):
    """The numbers in a name, Roman ones too."""
    alone = r"(?<![a-z0-9\u00c0-\u024f])(?:viii|vii|vi|v|iv|iii|ii|ix|x)(?![a-z0-9\u00c0-\u024f])"      # also in 月の庭園II
    return [ROMAN.get(w, w) for w in re.findall(rf"\d+|{alone}", plain_name(name).lower())]


NOT_A_PART = re.compile(r"(?i)(?:[23]d|dx\s?\d+|r-?18|\d+\s?bit)(?![a-z0-9])")


def part_numbers(name):
    """The numbers that make it another part of a series: not 3D, DX11, R18, 64bit or a year."""
    return {n for n in numbers(NOT_A_PART.sub(" ", plain_digits(name))) if int(n) <= 30}


def near_score(title, target):
    """How close a site title is to the search name when they are not equal (0 = not near): one or two
    letters off (a typo, a missing word ending), the name followed by a subtitle, or the name inside a
    slightly longer title. Normalised
    (norm()) strings; short names never count, they match too much."""
    a, b = norm(title), norm(target)
    if not a or not b or a == b or min(len(a), len(b)) < 6:
        return 0.0
    head = (title or "").strip().lower()
    name = (target or "").strip().lower()
    if head.startswith(name) and re.match(r"\s*[~〜～:：\-–—(（\[【「『]", head[len(name):]):
        return 0.85                    # the name, then a subtitle: "Sunset Arcade ~A Long Summer…~"
    from difflib import SequenceMatcher
    ratio = SequenceMatcher(None, a, b).ratio()
    if ratio >= 0.86:
        return ratio
    short, long_ = sorted((a, b), key=len)
    if short in long_ and len(short) / len(long_) >= 0.6:
        return 0.8 + 0.1 * len(short) / len(long_)
    return 0.0


EXTRAS = re.compile(r"\b(?:soundtrack|ost|dlc|art ?book|demo|mod|wallpapers?|bundle|guide)\b", re.I)


def abbreviated(title, name):
    """How likely name (one word) is short for title (0 = it is not): its initials ("DDLC", "FTL: Faster Than Light"), or
    only the word before its colon ("DDLC: a fan's story")."""
    if not re.fullmatch(r"[A-Za-z]{3,6}", name) or EXTRAS.search(title):
        return 0
    parts = [title, *re.split(r"\s*[:：~]\s*|\s[-–—]\s", title)]
    if any("".join(w[0] for w in re.findall(r"\w+", part)).lower() == name.lower() for part in parts):
        return 0.79
    return 0.75 if any(norm(part) == norm(name) for part in parts[1:]) else 0


GUESS_TRIES = 5           # dead image links tried before giving up on a game's near matches


def pick_cover(found, near=(), rejected=(), cancelled=lambda: False):
    """The first cover that downloads: an exact match (found), else the closest near match [(score, candidate)].
    Images the user refused and ads are skipped. Returns (image, candidate, is it a guess), or (None, None, False)."""
    guesses = [c for _score, c in sorted(near, key=lambda n: -n[0])]
    for candidates_, guess in ((found, False), (guesses, True)):
        usable = [c for c in candidates_ if c.get("url") and c["url"] not in rejected and not is_ad(c["url"])]
        for c in usable[:GUESS_TRIES] if guess else usable:
            if cancelled():
                return None, None, False
            try:
                data = download(c["url"])
            except Exception as error:
                note_error(error)
                continue
            if data:
                return data, c, guess
    return None, None, False


def web_guesses(queries):
    """The last resort for a game no site knows: images of a web search for its name, as near matches for
    pick_cover. Those whose caption has the name come first. Nothing for a name that says nothing."""
    from chira_library import says_nothing, squash         # norm() knows no Cyrillic or Korean
    if not allowed("Web (Bing)"):
        return []
    name = next((q for q in queries if q and not says_nothing(q)
                 and len(squash(q)) >= 2), None)
    if not name:
        return []
    images = [c for c in bing_images(f"{name} game", limit=12) if not re.search(r"\.gif(?:$|\?)", c["url"], re.I)]
    if name.isascii() and len(squash(name)) < 4:                # "ib" is in many words
        images = [c for c in images if re.search(rf"\b{re.escape(name)}\b", c["title"], re.I)]
    return [((squash(name) in squash(c["title"])) - n / 100, c) for n, c in enumerate(images)]


def confident(path, queries, near=None):
    """Covers safe to pick without asking, best first: exact ids, exact title matches. near: a list that
    gets the close-but-not-exact title matches [(score, candidate)] (used as a guess, see pick_cover)."""
    found = []
    rj, steam = ids_from_path(path)
    try:
        for appid in steam[:1] if allowed("Steam") else ():
            try:
                app = steam_app(appid)
            except Exception as error:             # Steam refuses: the other sites are still searched
                note_error(error)
                app = None
            if app and app["url"]:
                found.append(app)
        if rj and NSFW:
            if allowed("DLsite"):
                found += dlsite_candidates(rj[:1])
            mirrors = parallel(lambda f=func: f(rj[0]) for label, func in (
                ("Ryuugames", ryuugames_search), ("Otomi", otomi_search), ("Kimochi", kimochi_search)) if allowed(label))
            for items in mirrors:
                found += [c for c in items or [] if rj[0].lower() in
                          f"{c['title']} {c.get('link', '')} {c['url']}".lower()][:1]
        for q in queries[:2]:          # a third name (a sub-folder like "blackscreen") matched wrong games
            target = norm(q)
            short = len(target) < 4                        # many things are called that: only ever a guess
            if short and (near is None or len(target) < 2 or target.isdigit()):
                continue
            sources = [(label, func) for label, func in (
                ("F95zone", f95_search), ("Steam", steam_search), ("GOG", gog_search),
                ("Epic", epic_search), ("itch.io", itch_search), ("VNDB", vndb_search),
                ("Lutris", lutris_search), ("DLsite", dlsite_search), ("Ryuugames", ryuugames_search),
                ("Otomi", otomi_search), ("Kimochi", kimochi_search))
                if allowed(label) and not (has_japanese(q) and label in LATIN_ONLY)]
            key = reading_key(q)
            # "LISA" or "project3" (the exe's name) beside "LISA The Painful": many games are called that
            vague = q != queries[0] and " " not in q.strip() and " " in queries[0].strip() and q.isascii()
            # "Garden" beside "Garden 2" (the folder, or the title in the files): part one is another game
            vague = vague or any(part_numbers(other) - part_numbers(q) for other in queries[:2])
            for items in parallel(lambda f=func: f(q) for _, func in sources):
                for c in items or []:
                    if is_ad(c.get("url")) or c.get("guess"):
                        continue
                    title = norm(bare_title(c["title"]))
                    kana = romaji(c.get("ja") or "") if len(key) >= 4 else None
                    if title == target or norm(c.get("ja")) == target or kana and reading_key(kana) == key:
                        if not vague and not short:
                            found.append(c)
                        elif near is not None:
                            near.append((0.8, c))
                    elif near is not None:
                        score = max(near_score(bare_title(c["title"]), q), near_score(c.get("ja") or "", q),
                                    abbreviated(bare_title(c["title"]), q))
                        if score:
                            near.append((score, c))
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


# ----------------------------------------------------------
# About: a found game's description and screenshots (game page → Overview)
# ----------------------------------------------------------

ABOUT_ORDER = ("Steam", "GOG", "VNDB", "itch.io", "Ryuugames", "Otomi", "F95zone", "DLsite")   # clean store text first
ABOUT_SHOTS = 6
ABOUT_TEXT = 3000


def html_text(markup):
    """Readable lines from an HTML fragment."""
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", markup or "", flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</p>|</h\d>|</li>|</div>|</tr>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    return [re.sub(r"\s+", " ", line).strip() for line in t.splitlines() if line.strip()]


def _cut(lines):
    text = "\n".join(lines).strip()
    if len(text) > ABOUT_TEXT:
        text = text[:ABOUT_TEXT].rsplit(" ", 1)[0] + "…"
    return text


POST_START = re.compile(r"^(?:description|about(?: this game)?|overview|story|synopsis|introduction|"
                        r"info\s*/\s*about.*)\s*:?$", re.I)
POST_STOP = re.compile(r"download|mirror|server\s*\d|password|changelog|screenshots?$|how to install|"
                       r"^(?:title|developer|publisher|release(?:d)? date|version|language|censored|store|"
                       r"genre|size|original title)\s*:", re.I)


def post_description(lines):
    """The story text of a download-site post: after its DESCRIPTION / INFO heading, up to the info table or
    the download links. Without a heading: the longer lines before the first download link."""
    out, started = [], False
    for line in lines:
        if not started and POST_START.match(line):
            started, out = True, []
            continue
        if POST_STOP.search(line) or line.startswith("http"):
            if out:                          # the text is over; before it ("… Free Download"): skip the line
                break
            continue
        if started or len(line) >= 25 or (JAPANESE.search(line) and len(line) >= 10):
            out.append(line)
    return _cut(out)


def dlsite_samples(rj, limit=ABOUT_SHOTS):
    """DLsite's sample images (…_img_smp1.jpg, 2, …): their addresses follow the cover's."""
    base = dlsite_image(rj).replace("_img_main.jpg", "")
    return [f"{base}_img_smp{n}.jpg" for n in range(1, limit + 1)]


def about_steam(c):
    data = steam_data(c["id"])
    text = _cut(html_text(data.get("about_the_game") or data.get("detailed_description") or "")) \
        or data.get("short_description", "")
    shots = [s["path_full"] for s in data.get("screenshots", []) if s.get("path_full")]
    return {"text": text, "shots": shots[:ABOUT_SHOTS],
            "link": f"https://store.steampowered.com/app/{c['id']}/"}


def about_gog(c):
    d = _json(f"https://api.gog.com/products/{int(c['id'])}?expand=description,screenshots")
    desc = d.get("description") or {}
    text = _cut(html_text(desc.get("full") or desc.get("lead") or ""))
    shots = [s["formatter_template_url"].replace("{formatter}", "ggvgl_2x")
             for s in d.get("screenshots") or [] if s.get("formatter_template_url")]
    return {"text": text, "shots": shots[:ABOUT_SHOTS], "link": c.get("link", "")}


def about_vndb(c):
    body = json.dumps({"filters": ["id", "=", c["id"]],
                       "fields": "description,screenshots.url,screenshots.sexual", "results": 1}).encode()
    r = _json("https://api.vndb.org/kana/vn", body, {"Content-Type": "application/json"})["results"][0]
    text = re.sub(r"\[url=[^\]]*\]|\[/url\]|\[/?(?:b|i|u|s|spoiler|raw|quote)\]", "", r.get("description") or "")
    text = re.sub(r"\n?\[(?:From|Source)[^\]]*\]\s*$", "", text.strip())
    shots = [s["url"] for s in r.get("screenshots") or []
             if NSFW or (s.get("sexual") or 0) < VNDB_SAFE_COVER]
    return {"text": _cut(text.splitlines()), "shots": shots[:ABOUT_SHOTS],
            "link": f"https://vndb.org/{c['id']}"}


def about_itch(c):
    page = _get(c["link"]).decode("utf-8", "ignore")
    text = re.search(r'class="formatted_description[^>]*>(.*?)</div>', page, re.S)
    summary = re.search(r'<meta[^>]+(?:property|name)="(?:og:)?description"[^>]*?content="([^"]*)"|'
                        r'<meta[^>]+content="([^"]*)"[^>]*?(?:property|name)="(?:og:)?description"', page)
    shots = re.search(r'class="screenshot_list">(.*?)</div>', page, re.S)
    lines = html_text(text.group(1)) if text else []
    if len(" ".join(lines)) < 40 and summary:              # only pictures there: its one-line summary
        lines = [html.unescape(summary.group(1) or summary.group(2) or "")] + lines
    return {"text": _cut(lines), "link": c["link"],
            "shots": re.findall(r'<a[^>]+href="(https://img\.itch\.zone/[^"]+)"', shots.group(1))[:ABOUT_SHOTS] if shots else []}


def about_post(c):
    site = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(c.get("link") or ""))
    if not c.get("id") or not site.startswith("http"):
        return None
    markup = _json(f"{site}/wp-json/wp/v2/posts/{int(c['id'])}?_fields=content")["content"]["rendered"]
    shots = []
    for url in re.findall(r'<img[^>]+?src="([^"]+)"', markup):
        url = html.unescape(url)
        if url != c.get("url") and not is_ad(url) and "_img_main" not in url and not url.endswith((".gif", ".svg")) \
                and url.startswith("http") and url not in shots:
            shots.append(url)
    rj = RJ_RE.findall(markup)
    return {"text": post_description(html_text(markup)), "shots": shots[:ABOUT_SHOTS],
            "link": c.get("link", ""), "rj": rj[0].upper() if rj else None}


def about_dlsite(c):
    """DLsite's work page: the whole description (its catchphrase and every text block of the "作品内容"
    section, in the page's new layout) and the pictures placed in it, then the standard sample images. Pages
    without those blocks give their short preview text (og:description)."""
    rj = c["id"]
    page = _get(f"https://www.dlsite.com/maniax/work/=/product_id/{rj}.html",
                headers={"Cookie": "adultchecked=1"}).decode("utf-8", "ignore")
    blocks = re.split(r'<div class="c-productContent__text"[^>]*>', page)
    lines = []
    if len(blocks) > 1:
        head = blocks[0][blocks[0].rfind('class="c-productContent"'):]       # the catchphrase heading
        head = head[head.find(">") + 1:]
        lines += [line for line in html_text(head) if not line.startswith(("<", "作品内容"))][-1:]
        for block in blocks[1:]:
            block = re.split(r'<div class="c-productContent(?:__file|__imageList)?"|<div id="w|</section>', block)[0]
            text = html_text(block)
            if text:
                lines += text + [""]
    if lines:
        text = _cut(lines).strip()
    else:
        m = re.search(r'<meta property="og:description" content="([^"]*)"', page)
        text = html.unescape(m.group(1)) if m else ""
        text = re.split(r'\s*"?DLsite[^"]*"? is a download shop|\s*「DLsite', text)[0].strip()
    own = []
    for url in re.findall(r'//img\.dlsite\.jp/modpub/images2/parts/[^"\'\s]+\.(?:jpg|png)', page):
        if "https:" + url not in own:
            own.append("https:" + url)
    return {"text": text, "shots": (own + dlsite_samples(rj))[:ABOUT_SHOTS],
            "link": f"https://www.dlsite.com/maniax/work/=/product_id/{rj}.html"}


F95_INFO = re.compile(r"^(?:thread updated|release date|original title|developers?|publisher|translator|censored|version|os|language|"
                      r"voices?|store|other games|genre|installation|changelog|downloads?|walkthrough)\s*:", re.I)


def _f95_first_post(ident):
    """(whole page, the first post's text) of a thread: the game's own page on the forum."""
    page = _get(f"https://f95zone.to/threads/{int(ident)}/").decode("utf-8", "ignore")
    start = page.find('<div class="bbWrapper">')
    if start < 0:
        return page, ""
    ends = [page.find(mark, start) for mark in ('<div class="js-selectToQuoteEnd">', 'data-content="post-')]
    return page, re.sub(r"<(noscript|button)\b.*?</\1>", "", page[start:min((e for e in ends if e > 0), default=len(page))], flags=re.S)


def _f95_pictures(post):
    """Full-size pictures of a post: the ones shown as they are, then those behind a small preview."""
    shown = [u for u in re.findall(r'<img[^>]+?data-src="(https://attachments\.f95zone\.to/[^"]+)"', post) if "/thumb/" not in u]
    linked = re.findall(r'<a href="(https://attachments\.f95zone\.to/[^"]+\.(?:jpe?g|png|webp))"', post, re.I)
    return [html.unescape(u) for u in dict.fromkeys(shown + linked) if not u.lower().endswith((".gif", ".svg")) and not is_ad(u)]


def about_f95(c):
    """The "Overview" of a game's thread, up to the list of facts (Thread Updated, Developer…)."""
    page, post = _f95_first_post(c["id"])
    lines = [line.replace("\u200b", "").strip() for line in html_text(post)]
    text, started = [], False
    for line in filter(None, lines):
        head = re.match(r"(?:overview|description|story|synopsis|plot|about)\s*(?::\s*|$)", line, re.I)
        if not started and head:
            started, line = True, line[head.end():]
        elif started and F95_INFO.match(line):
            break
        if started and line:
            text.append(line)
    title = re.search(r'<h1[^>]*class="p-title-value[^>]*>(.*?)</h1>', page, re.S)
    title = re.sub(r'<span class="label.*?</span>', "", title.group(1), flags=re.S) if title else ""
    rj = RJ_RE.findall(post)
    pictures = _f95_pictures(post)
    return {"text": _cut(text) or post_description([x for x in lines if not F95_INFO.match(x)]), "title_found": " ".join(html_text(title)),
            "shots": [u for u in pictures[1:] if u != c.get("url") and "_img_main" not in u][:ABOUT_SHOTS],
            "link": f"https://f95zone.to/threads/{int(c['id'])}/", "rj": rj[0].upper() if rj else None}


ABOUT_READERS = {"Steam": about_steam, "itch.io": about_itch, "GOG": about_gog, "VNDB": about_vndb,
                 "Ryuugames": about_post, "Otomi": about_post, "F95zone": about_f95, "DLsite": about_dlsite}


def about_from(c, rj=None):
    """Description and screenshots from one page (a candidate dict: source, id, link, title), or None.
    A post naming its DLsite work borrows DLsite's sample images when it has few of its own."""
    info = ABOUT_READERS[c["source"]](c)
    if not info:
        return None
    rj = rj or info.pop("rj", None)
    info.pop("rj", None)
    title = info.pop("title_found", None) or c.get("title", "")
    if len(info["shots"]) < 4 and rj and allowed("DLsite"):     # a post shows only a few of DLsite's
        info["shots"] = ([u for u in info["shots"] if "img.dlsite.jp" not in u] + dlsite_samples(rj))[:ABOUT_SHOTS]
    return {"source": c["source"], "title": title, **info}


PAGE_SITES = "Steam, GOG, VNDB, DLsite, F95zone, Ryuugames or Otomi"      # read fully; other pages roughly


def page_link(c):
    """The web page a candidate came from (its store or post page), or "" when there is none."""
    if c.get("link"):
        return c["link"]
    source, ident = c.get("source"), c.get("id")
    if not ident:
        return ""
    return {"Steam": f"https://store.steampowered.com/app/{ident}/",
            "VNDB": f"https://vndb.org/{ident}",
            "DLsite": f"https://www.dlsite.com/maniax/work/=/product_id/{ident}.html",
            "F95zone": f"https://f95zone.to/threads/{ident}/"}.get(source, "")


def page_cover(c):
    """The cover picture of a chosen page: the candidate's own image when it came from a search, else the
    store's cover (Steam header, DLsite main image) or the page's link-preview image (og:image). None when
    the page has no usable picture (a generated preview card, a logo)."""
    if c.get("url"):
        return c["url"]
    source, ident = c.get("source"), c.get("id")
    if source != "Web page" and not allowed(source or ""):
        return None
    if source == "Steam" and ident:
        app = steam_app(ident)
        return app and app.get("url")
    if source == "DLsite" and ident:
        return dlsite_image(ident)
    if source == "VNDB" and ident:
        body = json.dumps({"filters": ["id", "=", ident], "fields": "image.url,image.sexual"}).encode()
        found = _json("https://api.vndb.org/kana/vn", body, {"Content-Type": "application/json"})
        image = (found.get("results") or [{}])[0].get("image") or {}
        return image.get("url") if NSFW or (image.get("sexual") or 0) < VNDB_SAFE_COVER else None
    if source == "F95zone" and ident:
        return next(iter(_f95_pictures(_f95_first_post(ident)[1])), None)
    link = page_link(c)
    if not link:
        return None
    page = _get(link).decode("utf-8", "ignore")
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        if re.search(r'(?:property|name)\s*=\s*["\'](?:og:image|twitter:image)["\']', tag, re.I):
            m = re.search(r'content\s*=\s*["\']([^"\']+)', tag, re.I)
            url = html.unescape(m.group(1)) if m else ""
            if url.startswith("//"):
                url = "https:" + url
            if url.startswith("http") and not is_ad(url) and not re.search(
                    r"opengraph-image|logo|icon|avatar|default", url, re.I):
                return url
    return None


def page_of(c):
    """What Chira keeps about the page a cover or description came from: {source, id, link, title}, or
    None when the candidate has no page (a Bing image)."""
    link = page_link(c)
    if not link:
        return None
    return {"source": c.get("source", ""), "id": c.get("id"), "link": link, "title": c.get("title", "")}


def about_webpage(c):
    """Any other page: what it says about itself for link previews (og:description, og:image) and the big
    pictures in it. Rougher than the store readers; only used for a link the user pasted."""
    page = _get(c["link"]).decode("utf-8", "ignore")
    meta = {}
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        key = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)', tag, re.I)
        value = re.search(r'content\s*=\s*["\']([^"\']*)', tag, re.I)
        if key and value:
            meta.setdefault(key.group(1).lower(), html.unescape(value.group(1)))
    text = meta.get("og:description") or meta.get("description") or meta.get("twitter:description") or ""
    shots = []
    for url in [meta.get("og:image", "")] + re.findall(r'<img[^>]+?src="(https?://[^"]+)"', page):
        url = html.unescape(url)
        if url.startswith("http") and not is_ad(url) and not re.search(r"logo|icon|avatar|sprite|\.svg|\.gif|"
                                                                      r"opengraph-image", url, re.I) \
                and url not in shots:
            shots.append(url)
    title = meta.get("og:title") or html.unescape((re.search(r"<title>([^<]*)", page) or [None, ""])[1]).strip()
    return {"text": _cut([text]), "shots": shots[:ABOUT_SHOTS], "link": c["link"], "title_found": title}


ABOUT_READERS["Web page"] = about_webpage


def page_from_link(url):
    """A store / site link the user pasted -> the candidate about_from() reads. Steam, GOG, VNDB, DLsite,
    Ryuugames and Otomi are read properly; any other http(s) page as a "Web page" (about_webpage)."""
    url = (url or "").strip()
    parts = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path
    if host == "store.steampowered.com":
        m = re.search(r"/app/(\d+)", path)
        return m and {"source": "Steam", "id": m.group(1), "link": url, "title": ""}
    if host == "vndb.org":
        m = re.match(r"/(v\d+)", path)
        return m and {"source": "VNDB", "id": m.group(1), "link": url, "title": ""}
    if host.endswith("dlsite.com"):
        m = RJ_RE.search(path)
        return m and {"source": "DLsite", "id": m.group(0).upper(), "link": url, "title": m.group(0).upper()}
    thread = host == "f95zone.to" and re.match(r"/threads/(?:[^/]*\.)?(\d+)(?:/|$)", path)
    if thread:
        return {"source": "F95zone", "id": thread.group(1), "link": f"https://f95zone.to/threads/{thread.group(1)}/", "title": ""}
    if host in ("ryuugames.com", "otomi-games.com"):
        slug = [p for p in path.split("/") if p]
        if not slug:
            return None
        site = "https://" + parts.hostname
        posts = _json(f"{site}/wp-json/wp/v2/posts?slug={_q(slug[-1])}&_fields=id,link,title")
        if isinstance(posts, list) and posts:
            return {"source": "Ryuugames" if "ryuu" in host else "Otomi", "id": posts[0]["id"],
                    "link": posts[0].get("link") or url, "title": html.unescape(posts[0]["title"]["rendered"])}
        return None
    if host == "gog.com":
        slug = [p for p in path.split("/") if p]
        if "game" in slug and slug[-1] != "game":
            words = slug[-1].replace("_", " ").replace("-", " ")
            for c in gog_search(words, limit=8):
                if (c.get("link") or "").rstrip("/").endswith("/" + slug[-1]):
                    return c
        return None
    if parts.scheme in ("http", "https") and "." in host:
        return {"source": "Web page", "id": host, "link": parts.geturl(), "title": host}
    return None


def about(found, path=""):
    """Description and screenshot addresses for a game from the exact matches confident() found:
    {"source", "title", "link", "text", "shots": [urls]} or None. Store text first (Steam, VNDB), then the
    download sites' posts, then DLsite; a post naming its DLsite work borrows DLsite's sample images."""
    order = {name: i for i, name in enumerate(ABOUT_ORDER)}
    picks = sorted((c for c in found if c.get("source") in order and allowed(c["source"])),
                   key=lambda c: order[c["source"]])
    rj = (ids_from_path(path)[0] or [None])[0] if path else None
    for c in picks:
        try:
            info = about_from(c, rj)
        except Exception as error:
            note_error(error)
            continue
        if info and (info["text"] or info["shots"]):
            return info
    if rj and allowed("DLsite"):
        try:
            return {"source": "DLsite", "title": rj, **about_dlsite({"id": rj})}
        except Exception as error:
            note_error(error)
    return None


def usable_translation(text):
    """text when it is a translation: Japanese characters left in it are a failure, unless the language asked
    for is written with them."""
    return text if text and (LANGUAGE.startswith(("zh", "ja")) or not has_japanese(text)) else None


def translate(text, target=None):
    """Machine translation (Google's free endpoint, no key) into the chosen language. None on failure."""
    target = i18n.LANGUAGES.get(target or LANGUAGE, ("", "", target or LANGUAGE))[2]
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
        if usable_translation(english):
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
    return [g["description"] for g in steam_data(appid).get("genres") or []]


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
    """{source: [tags]} from sites where this exact game was found (by id or exact title).
    Sites are asked at the same time: each is a few network round trips, so one after another they
    were most of the time spent per game."""
    rj, steam = ids_from_path(path)
    found = {}                          # source -> tags, filled by the tasks (one task per source, so no clash)

    def add(source, func, *args):
        if not allowed(source):
            return
        if progress:
            progress(source)
        try:
            tags = func(*args)
        except Exception as error:
            note_error(error)
            return
        if tags:
            found.setdefault(source, [])
            found[source] += [t for t in tags if t not in found[source]]

    # 1. exact ids (and the Steam title, which is one more name to search with)
    first = []
    if rj and NSFW:
        first += [lambda: add("DLsite", dlsite_genres, rj[0]),
                  lambda: add("Ryuugames", _wp_tags, "https://www.ryuugames.com", rj[0], rj[0]),
                  lambda: add("Otomi", _wp_tags, "https://otomi-games.com", rj[0], rj[0])]
    if steam:
        first.append(lambda: add("Steam", steam_genres, steam[0]))
    app_title = []
    if steam:
        first.append(lambda: app_title.append((steam_app(steam[0]) or {}).get("title")))
    parallel(first)
    queries = [t for t in app_title if t and t not in queries] + list(queries)

    # 2. names: every site walks the queries by itself and stops at its first hit
    targets = [(q, _clean_title(q)) for q in queries[:3]]
    targets = [(q, t) for q, t in targets if len(t) >= 4]

    def by_title(label, search, take, latin_only=True):
        def task():
            for q, target in targets:
                if label in found or not allowed(label):
                    return
                if latin_only and has_japanese(q):
                    continue
                try:
                    for item in search(q):
                        if _clean_title(item["title"]) == target:
                            take(item)
                            break
                except Exception as error:
                    note_error(error)
        return task

    def store(label, func, key):
        return lambda item: add(label, func, item[key])

    tasks = []
    if "Steam" not in found:
        tasks.append(by_title("Steam", steam_search, store("Steam", steam_genres, "id")))
    tasks.append(by_title("GOG", gog_search, lambda i: i.get("tags") and add("GOG", lambda: i["tags"])))
    tasks.append(by_title("Epic", epic_search, lambda i: i.get("tags") and add("Epic", lambda: i["tags"])))
    tasks.append(by_title("itch.io", itch_search, store("itch.io", itch_tags, "link")))
    if NSFW:
        tasks.append(by_title("F95zone", lambda q: f95_search(q, limit=6),
                              store("F95zone", f95_thread_tags, "id"), latin_only=False))

        def wp(label, site):
            def task():
                for q, target in targets:
                    if label in found or not allowed(label):
                        return
                    add(label, _wp_tags, site, q, None, target)
            return task
        tasks.append(wp("Ryuugames", "https://www.ryuugames.com"))
        tasks.append(wp("Otomi", "https://otomi-games.com"))

    def vndb():
        for q, _ in targets:
            if "VNDB" in found:
                return
            add("VNDB", vndb_tags, q)
    tasks.append(vndb)
    parallel(tasks)
    return found
