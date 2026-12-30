"""Game threads on forums, with the user's own login: find a game's thread and the posts in it about saves, guides,
fixes, translations or mods, read a post, get its files.

Both forums run XenForo, whose search can look inside one thread: two pages answer what reading hundreds would.
The login is a cookies file the user exported from their browser. It is as good as a password, so only that forum's
cookies are kept, in a file only the user can read, and they are sent over https to that forum alone. Requests are
made only when the user asks for something (and by the cover search, for F95zone), one at a time with a pause
between them. Nothing is ever posted.

F95zone sends links to other sites through its own signed addresses (/dl/…) and hides a second one as a trap for
programs. Those are the user's to open, in the browser: they are listed, never requested, and hidden ones are dropped.

No Qt here: the calls block, run them in a thread.
"""
import html
import html.parser
import http.cookiejar
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

import chira_covers as covers
from chira_i18n import QT_TR_NOOP, tr
from chira_settings import CONFIG_DIR

LOGIN_DIR = CONFIG_DIR / "logins"
ACCEPT = {"Accept": "text/html,application/xhtml+xml,application/json", "Accept-Language": "en-US,en;q=0.5"}
LEFT_OUT = 5                   # searches with one word left out, at most
PAUSE = 0.7                    # seconds between two requests to one forum


class Forum(NamedTuple):
    name: str
    host: str

    @property
    def url(self):
        return "https://" + self.host


FORUMS = (Forum("F95zone", "f95zone.to"), Forum("ULMF", "ulmf.org"))

# What the posts in a thread are searched for: (key, label, search text, what a fitting post mentions)
KINDS = (
    ("saves", QT_TR_NOOP("Saves"), '"save file" | "save files" | "full save" | "my save" | savegame | "save data" | "100% save"',
     r"\bsaves?\b|savegame|savedata|100 ?%|full ?clear"),
    ("guides", QT_TR_NOOP("Guides"), 'walkthrough | guide | "how to unlock"', r"walk-?through|\bguides?\b|how to"),
    ("fixes", QT_TR_NOOP("Fixes"), 'fix | fixed | crash | workaround | "black screen"',
     r"\bfix(ed|es)?\b|crash|work-?around|black screen|solution"),
    ("translations", QT_TR_NOOP("Translations"), 'translation | translated | "english patch" | MTL',
     r"translat|english patch|\bmtl\b"),
    ("mods", QT_TR_NOOP("Mods"), 'mod | unlocker | cheat', r"\bmods?\b|unlock|cheat"),
)
NOT_THE_GAME = re.compile(r"\b(mod|cheat mod|tool|tutorial|request|collection|comics?|asset|others)\b", re.I)    # thread labels


class LoginNeeded(Exception):
    """The forum doesn't show this without a (working) login."""


# ----------------------------------------------------------
# Logins
# ----------------------------------------------------------

def forum_of(url):
    """The forum a page or file belongs to, or None."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return next((f for f in FORUMS if host == f.host or host.endswith("." + f.host)), None)


def login_file(forum):
    return LOGIN_DIR / f"{forum.host}.txt"


def read_cookies(text):
    """[(domain, path, expires, name, value)] from a cookies.txt (Netscape) or a JSON export of a browser add-on."""
    out = []
    if text.lstrip().startswith(("[", "{")):
        try:
            data = json.loads(text)
        except ValueError:
            return []
        for c in data.get("cookies", []) if isinstance(data, dict) else data:
            if isinstance(c, dict) and c.get("name") and c.get("domain"):
                when = c.get("expirationDate") or c.get("expires") or 0
                out.append((str(c["domain"]), str(c.get("path") or "/"), int(when) if isinstance(when, (int, float)) else 0,
                            str(c["name"]), str(c.get("value", ""))))
        return out
    for line in text.splitlines():
        parts = line.removeprefix("#HttpOnly_").split("\t")
        if len(parts) == 7 and not parts[0].startswith("#"):
            when = parts[4].split(".")[0]
            out.append((parts[0], parts[2] or "/", int(when) if when.isdigit() else 0, parts[5], parts[6]))
    return out


def add_logins(text):
    """Keep the forum logins found in an exported cookies file. Returns the forums it had one for."""
    cookies, found = read_cookies(text), []
    for forum in FORUMS:
        mine = [c for c in cookies if c[0].lower().lstrip(".") in (forum.host, "www." + forum.host)
                and not re.search(r"[\t\r\n]", "".join((c[1], c[3], c[4])))]
        if not any(name in ("xf_user", "xf_session") for _, _, _, name, _ in mine):
            continue
        LOGIN_DIR.mkdir(parents=True, exist_ok=True)
        target = login_file(forum)
        temporary = target.with_suffix(".new")
        temporary.unlink(missing_ok=True)
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            f.writelines("\t".join((domain, "TRUE", path, "TRUE", str(expires), name, value)) + "\n"
                         for domain, path, expires, name, value in mine)
        os.replace(temporary, target)
        found.append(forum)
    connect()
    return found


def remove_login(forum):
    login_file(forum).unlink(missing_ok=True)
    connect()


def has_login(forum):
    return login_file(forum).is_file()


def _jar(forum):
    jar = http.cookiejar.CookieJar()
    try:
        text = login_file(forum).read_text(encoding="utf-8")
    except OSError:
        text = ""
    for domain, path, expires, name, value in read_cookies(text):
        # secure: never over http; the expiry of a session cookie (0) and of an old export is the forum's to judge
        jar.set_cookie(http.cookiejar.Cookie(0, name, value, None, False, "." + domain.lstrip("."), True, True, path, True,
                                             True, None, True, None, None, {}))
    return jar


class Stopped(Exception):
    """Nobody waits for the answer any more: the window was closed, or something else was chosen in it."""


_asking = threading.local()


def while_open(is_open, work):
    """work(), whose requests here and in chira_guides stop as soon as is_open() is false."""
    _asking.is_open = is_open
    try:
        return work()
    finally:
        del _asking.is_open


def check_open():
    if not getattr(_asking, "is_open", lambda: True)():
        raise Stopped


class Session:
    """One forum's connection: its cookies, and one request at a time."""

    def __init__(self, forum):
        self.forum = forum
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar(forum)))
        self.lock = threading.RLock()
        self.last = 0.0
        self.token = None

    def open(self, request, timeout=covers.TIMEOUT):
        with self.lock:
            wait = self.last + PAUSE - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            check_open()
            try:
                return self.opener.open(request, timeout=timeout)
            finally:
                self.last = time.monotonic()

    def page(self, path, form=None):
        """A page of the forum as text."""
        data = urllib.parse.urlencode(form).encode() if form else None
        try:
            return covers._get(urllib.parse.urljoin(self.forum.url, path), data, ACCEPT, open_url=self.open).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise LoginNeeded(self.forum.name) from error
            raise

    def search(self, **form):
        """A results page. The search answers only a form with the token of the same session."""
        with self.lock:
            for fresh in (False, True):
                if self.token is None or fresh:
                    found = re.search(r'name="_xfToken" value="([^"]+)"', self.page("/search/"))
                    if not found:
                        raise LoginNeeded(self.forum.name)
                    self.token = html.unescape(found.group(1))
                try:
                    return self.page("/search/search", {**form, "_xfToken": self.token})
                except (urllib.error.HTTPError, LoginNeeded):
                    if fresh:                   # not an old token: the forum means it
                        raise


_sessions = {}


def session(forum):
    if forum.host not in _sessions:
        _sessions[forum.host] = Session(forum)
    return _sessions[forum.host]


def connect():
    """Start-up and after a login changed: every request to a forum with a login uses it (covers, tags, downloads)."""
    _sessions.clear()
    covers.OPENERS.clear()
    covers.F95_REFUSED[0] = False
    for forum in FORUMS:
        if has_login(forum):
            covers.OPENERS[forum.host] = lambda request, timeout=covers.TIMEOUT, forum=forum: session(forum).open(request, timeout)


def logged_in(forum):
    """Does the forum accept the login? (one request)"""
    return 'data-logged-in="true"' in session(forum).page("/search/")


# ----------------------------------------------------------
# Threads and posts
# ----------------------------------------------------------

def _text(markup):
    markup = re.sub(r"</?em\b[^>]*>", "", markup)                 # the searched word, marked inside a longer one
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def _rows(page):
    """The hits of a results page: [{"url", "title", "labels", "snippet", "date", "number"}]."""
    out = []
    for row in re.split(r'<li class="block-row', page)[1:]:
        link = re.search(r'contentRow-title">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', row, re.S)
        if not link:
            continue
        labels = [_text(x) for x in re.findall(r'<span class="label (?!label-append)[^"]*"[^>]*>(.*?)</span>', link.group(2), re.S)]
        title = re.sub(r'<span class="label[^"]*"[^>]*>.*?</span>', " ", link.group(2), flags=re.S)
        snippet = re.search(r'contentRow-snippet">(.*?)</div>', row, re.S)
        date = re.search(r'<time[^>]*datetime="(\d{4}-\d\d-\d\d)', row)
        number = re.search(r"Post #([\d,.]+)", row)
        out.append({"url": html.unescape(link.group(1)), "title": _text(title), "labels": labels,
                    "snippet": _text(snippet.group(1)) if snippet else "", "date": date.group(1) if date else "",
                    "number": number.group(1) if number else ""})
    return out


def thread_id(url):
    found = re.search(r"/threads/(?:[^/]*\.)?(\d+)(?:/|$)", urllib.parse.urlsplit(url).path)
    return found.group(1) if found else None


def plain_name(text):
    """A name as search words: no tags, codes or version, words written together taken apart."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", covers.bare_title(text))
    text = re.sub(r"(?i)\bv(?:er)?\.?\s?\d[\w.]*|\b\d+(?:\.\d+)+\w*", " ", text.replace("_", " "))
    return re.sub(r"[^\w']+", " ", text).strip()


ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def numbers(name):
    """The numbers in a name, Roman ones too."""
    return [ROMAN.get(w, w) for w in re.findall(r"\d+|\b(?:viii|vii|vi|v|iv|iii|ii|ix|x)\b", plain_name(name).lower())]


def nearness(title, name):
    """0…1: how much a thread's title is the name, for one that is not the same. Another number is another game."""
    if numbers(title) != numbers(name):
        return 0
    title, name = covers.bare_title(title), plain_name(name)
    return max(covers.near_score(title, name), SequenceMatcher(None, covers.norm(title), covers.norm(name)).ratio())


def find_threads(forum, words, names=()):
    """Threads of the game with that name, the likely one first: [{"id", "url", "title", "labels", "exact", "close"}].
    exact: the title is one of the names. close: it is not, but no other thread comes near.

    The forum's search wants every word (and knows no "or" for titles). So when it finds nothing, the game's other names are
    tried, then the name with one word left out, keeping only titles that are much like the name. words that are none of the
    names were typed by the user: they go first, and a thread that only another name found is never exact."""
    typed = covers.norm(words) not in [covers.norm(n) for n in names if n]
    names = [n for n in (words, *names) if n]
    found, by_other_name = {}, set()

    def look(keywords, fits=lambda title: True):
        for row in _rows(session(forum).search(**{"keywords": keywords, "c[title_only]": "1", "o": "relevance"})):
            ident = thread_id(row["url"])
            if ident and ident not in found and fits(row["title"]):
                found[ident] = {"id": ident, "url": f"{forum.url}/threads/{ident}/", "title": row["title"],
                                "labels": row["labels"], "exact": False, "close": False}

    def is_side(thread):
        return bool(NOT_THE_GAME.search(" ".join(thread["labels"])))

    def missing():
        return all(map(is_side, found.values()))

    tried = {words.lower()}

    def other_names():
        for name in [plain_name(n) for n in names]:
            if missing() and name and name.lower() not in tried and len(tried) < 3:
                before = set(found)
                tried.add(name.lower())
                look(name)
                if typed and name != plain_name(words):
                    by_other_name.update(set(found) - before)

    def word_left_out():
        some = plain_name(words).split()
        out = sorted(range(len(some)), key=lambda i: (len(some[i]) > 3, i), reverse=True)     # the last long word first: "… English"
        for i in out[:LEFT_OUT] if len(some) > 1 else ():
            rest = " ".join(some[:i] + some[i + 1:])
            if missing() and len(rest) > 3:
                look(rest, lambda title: nearness(title, words) >= 0.7)

    look(words)
    for step in (word_left_out, other_names) if typed else (other_names, word_left_out):
        step()

    def score(thread):
        bare, side = covers.bare_title(thread["title"]), is_side(thread)
        same = any(covers.norm(bare) == covers.norm(covers.bare_title(n)) for n in names)
        thread["exact"] = same and not side and thread["id"] not in by_other_name
        return (same, not side, max(nearness(bare, n) for n in names))
    ranked = sorted(((score(t), t) for t in found.values()), key=lambda pair: pair[0], reverse=True)
    main = [(rank[2], t) for rank, t in ranked if rank[1]]
    if main and not main[0][1]["exact"]:
        main[0][1]["close"] = main[0][0] >= 0.8 and (len(main) == 1 or main[0][0] - main[1][0] > 0.05)
    return [t for _rank, t in ranked]


def find_posts(forum, thread, kind=None, words="", newest=False):
    """Posts of a thread about a kind (KINDS), or with the user's own words:
    [{"id", "url", "snippet", "date", "number"}]."""
    entry = next((k for k in KINDS if k[0] == kind), None)
    query = words.strip() or (entry[2] if entry else "")
    if not query:
        return []
    page = session(forum).search(**{"keywords": query, "c[thread]": thread, "search_type": "post",
                                    "o": "date" if newest else "relevance"})
    posts = []
    for row in _rows(page):
        ident = re.search(r"/post-(\d+)|/posts/(\d+)", row["url"])
        if thread_id(row["url"]) not in (None, str(thread)):
            continue
        number = (ident.group(1) or ident.group(2)) if ident else None      # none: the thread's first post
        posts.append({"id": number, "url": urllib.parse.urljoin(forum.url, row["url"]), "snippet": row["snippet"],
                      "date": row["date"], "number": row["number"] or ("1" if number is None else "")})
    if entry and not words.strip() and not newest:
        posts.sort(key=lambda p: -min(len(re.findall(entry[3], p["snippet"], re.I)), 3))     # stable: the forum's order stays
    return posts


KEEP_TAGS = {"p", "b", "strong", "i", "em", "u", "s", "ul", "ol", "li", "blockquote", "pre", "code", "div", "h3", "h4",
             "table", "tr", "td", "th"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
DROP_TAGS = {"script", "style", "noscript", "svg", "button", "iframe", "video", "audio", "object", "template"}      # with what is in them


def outside_link(url):
    """One of the forum's signed addresses of another site: for the browser only."""
    return forum_of(url) is not None and urllib.parse.urlsplit(url).path.startswith("/dl/")


def web_address(base, href):
    """href as a full http(s) address, or "" for anything else (also a malformed one)."""
    try:
        url = urllib.parse.urljoin(base, (href or "").strip())
        parts = urllib.parse.urlsplit(url)
        return url if parts.scheme in ("http", "https") and parts.hostname else ""
    except ValueError:
        return ""


class _Post(html.parser.HTMLParser):
    """Rebuilds a post from its text and a few harmless tags, all written anew: nothing of the page's own markup is
    passed on. Hidden parts (the forum's traps) are left out. links: [(address, text)]."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.links, self.link = base, [], [], None
        self.open = []                 # the tags open now
        self.dropping = None           # the place in self.open of the element being left out

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in VOID_TAGS:
            if tag == "br" and self.dropping is None:
                self.out.append("<br>")
            return
        if self.dropping is not None:
            if tag in ("p", "li") and self.open[self.dropping:] == [tag]:      # a new one ends the hidden one before it
                self.open.pop()
                self.dropping = None
            else:
                self.open.append(tag)
                return
        self.open.append(tag)
        if tag in DROP_TAGS or "u-hidden" in (attrs.get("class") or "").split():
            self.dropping = len(self.open) - 1
        elif tag == "a":
            self.end_link()
            address = web_address(self.base, attrs.get("href"))
            if address:
                self.link = [address, ""]
                self.out.append(f'<a href="{html.escape(address)}">')
        elif tag in KEEP_TAGS:
            self.out.append('<table cellpadding="4">' if tag == "table" else f"<{tag}>")

    def handle_startendtag(self, tag, attrs):
        if tag not in DROP_TAGS:
            self.handle_starttag(tag, attrs)            # as browsers do: "<span/>" is an open span

    def handle_endtag(self, tag):
        if tag in self.open:
            place = len(self.open) - 1 - self.open[::-1].index(tag)
            del self.open[place:]
            if self.dropping is not None:
                if place > self.dropping:
                    return
                hidden, self.dropping = self.dropping, None       # it ended, or what it is in did
                if place == hidden:
                    return
        elif self.dropping is not None:
            return
        if tag == "a":
            self.end_link()
        elif tag in KEEP_TAGS:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self.dropping is None:
            self.out.append(html.escape(data))
            if self.link:
                self.link[1] += data

    def end_link(self):
        if self.link:
            self.links.append((self.link[0], re.sub(r"\s+", " ", self.link[1]).strip()))
            self.out.append("</a>")
            self.link = None


def _parse(markup, base):
    post = _Post(base)
    post.feed(markup)
    post.close()
    post.end_link()
    return post


def clean_post(markup, base):
    """A post as simple HTML: text, lists, quotes and links. Pictures, scripts, styles and attributes go."""
    return "".join(_parse(markup, base).out).strip()


IMAGE = re.compile(r"\.(png|jpe?g|gif|webp|avif|bmp)$", re.I)
FILE_HOSTS = re.compile(r"(^|\.)(mega\.nz|pixeldrain\.com|mediafire\.com|gofile\.io|workupload\.com|drive\.google\.com|"
                        r"dropbox\.com|catbox\.moe)$", re.I)


def _files(forum, markup):
    """[(name, url)] of the files a post carries, and of its links to file hosts (outside_link: any other site)."""
    out = {}
    for url, text in _parse(markup, forum.url).links:
        parts = urllib.parse.urlsplit(url)
        slug = re.fullmatch(r"/attachments/(?:([^/]*)\.)?\d+/?", parts.path)
        if forum_of(url) == forum and (parts.hostname.startswith("attachments.") or slug):
            name = text if slug else ""
            if not re.search(r"\.\w{2,9}$", name):         # else the name in the address
                name = _slug_name(parts.path)
            if not IMAGE.search(name):
                out.setdefault(url, name or tr("File"))
        elif outside_link(url):
            out.setdefault(url, tr("Link: {name}").format(name=text or "?"))
        elif FILE_HOSTS.search(parts.hostname):
            out.setdefault(url, parts.hostname if not text or text.startswith("http") else f"{text} ({parts.hostname})")
    return [(name, url) for url, name in out.items()]


def _slug_name(path):
    """The file name in an attachment's address: "/attachments/my-save-zip.123/" is my-save.zip."""
    slug = re.search(r"/attachments/([^/]*)\.\d+/?$", path)
    if slug:
        return re.sub(r"-(\w{2,9})$", r".\1", urllib.parse.unquote(slug.group(1)))
    return urllib.parse.unquote(path.rstrip("/").rsplit("/", 1)[-1])


def read_post(forum, post):
    """{"html", "files": [(name, url)], "author"} of one post."""
    page = session(forum).page(post["url"])
    if post["id"]:
        start = page.find(f'data-content="post-{post["id"]}"')
    else:
        start = page.find('data-content="post-')
    if start < 0:
        raise LookupError(tr("The post is not on the page any more"))
    article = page[start:]                         # to the next post: a post has an <article> of its own inside
    following = article.find('data-content="post-', 20)
    article = article[:following] if following > 0 else article
    body = re.search(r'(?s)<div class="bbWrapper">(.*?)(?:<div class="js-selectToQuoteEnd">|</article>)', article)
    author = re.search(r'itemprop="name">([^<]+)<|class="username[^"]*"[^>]*>(?:<span[^>]*>)?([^<]+)<', article)
    return {"html": clean_post(body.group(1), forum.url) if body else "", "files": _files(forum, article),
            "author": html.unescape(next(filter(None, author.groups()), "")).strip() if author else ""}


def is_attachment(url):
    """A file on the forum itself, which Chira may download with the user's login."""
    forum = forum_of(url)
    parts = urllib.parse.urlsplit(url)
    return forum is not None and (parts.hostname.startswith("attachments.") or parts.path.startswith("/attachments/"))


MAX_FILE = 1024 * 1024 * 1024


def download(url, folder):
    """Save a file a post carries into folder, never over another file. Returns its Path."""
    forum = forum_of(url)
    if not is_attachment(url):
        raise ValueError(f"not a file of a forum: {url[:80]}")
    try:
        with session(forum).open(urllib.request.Request(url, headers={"User-Agent": covers.UA})) as answer:
            covers.check_web(answer.geturl())
            name = answer.headers.get_filename() or _slug_name(urllib.parse.urlsplit(answer.geturl()).path)
            name = re.sub(r"[^\w.\- ()\[\]]", "_", name).lstrip(".") or "file"
            folder = Path(folder)
            folder.mkdir(parents=True, exist_ok=True)
            target, n = folder / name, 1
            while target.exists() or target.with_name(target.name + ".part").exists():
                target, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
            part, size = target.with_name(target.name + ".part"), 0
            try:
                with open(part, "xb") as out:
                    while chunk := answer.read(256 * 1024):
                        size += len(chunk)
                        if size > MAX_FILE:
                            raise ValueError(tr("the file is larger than 1 GB: get it in the browser"))
                        out.write(chunk)
                length = answer.headers.get("Content-Length") or ""
                if length.isdigit() and size < int(length):
                    raise ValueError(tr("the download was cut off before the end: try again"))
                os.replace(part, target)
            finally:
                part.unlink(missing_ok=True)
            return target
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise LoginNeeded(forum.name) from error
        raise


connect()
