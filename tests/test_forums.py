"""Forum threads with the user's login. The pages are made up, in XenForo's shape."""
import json
import os
import re
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from _env import linux_only
import chira_covers as covers
import chira_forums as forums

F95, ULMF = forums.FORUMS
LINE = "{domain}\tTRUE\t/\tFALSE\t0\t{name}\t{value}\n"


def cookies_txt():
    return ("# Netscape HTTP Cookie File\n" + LINE.format(domain="f95zone.to", name="xf_csrf", value="c")
            + "#HttpOnly_" + LINE.format(domain="f95zone.to", name="xf_user", value="secret")
            + LINE.format(domain="mybank.example", name="session", value="bank"))


def row(url, title, snippet="", date="2026-01-02", number="7", label=""):
    label = f'<span class="label label--red" dir="auto">{label}</span><span class="label-append">&nbsp;</span>' if label else ""
    return (f'<li class="block-row block-row--separated"><h3 class="contentRow-title">\n<a href="{url}">{label}{title}</a></h3>'
            f'<div class="contentRow-snippet">{snippet}</div><li>Post #{number}</li>'
            f'<time class="u-dt" datetime="{date}T10:00:00+0200">x</time></li>')


POST = '''<article class="message" data-content="post-50"><h4><span itemprop="name">Ann</span></h4>
<article class="message-body"><div class="bbWrapper">Full save<script>evil()</script> <img src="https://x/y.png">
<span class="u-hidden js-noSelectToQuote"><a href="https://f95zone.to/dl/50/?u=1&amp;k=trap">MEGA</a></span>
<a href="https://f95zone.to/dl/50/?u=1&amp;k=good" onclick="x()">mega.nz/…</a> <a href="javascript:alert(1)">no</a></div>
<div class="js-selectToQuoteEnd">&nbsp;</div></article>
<section><a href="/attachments/all-saves-zip.123/">all-saves.zip</a> <a href="/attachments/shot-png.124/">shot.png</a>
<a href="https://attachments.f95zone.to/2026/01/1_guide.pdf"></a></section></article>
<article class="message" data-content="post-51"><div class="bbWrapper">another
<a href="/attachments/other-zip.9/">other.zip</a></div></article>'''


class Base(unittest.TestCase):

    def setUp(self):
        patch = mock.patch.object(forums, "LOGIN_DIR", Path(tempfile.mkdtemp()) / "logins")
        patch.start()
        self.addCleanup(forums.connect)
        self.addCleanup(patch.stop)
        forums.connect()

    def answers(self, *pages):
        self.asked = []
        pages = list(pages)
        return mock.patch.object(forums.Session, "page",
                                 lambda s, path, form=None: self.asked.append((path, form)) or pages.pop(0))


class Logins(Base):

    def test_only_the_forums_own_cookies_are_kept(self):
        self.assertEqual(forums.add_logins(cookies_txt()), [F95])
        kept = forums.login_file(F95).read_text()
        self.assertIn("secret", kept)
        self.assertNotIn("bank", kept)
        self.assertFalse(forums.has_login(ULMF))

    @linux_only
    def test_only_the_user_can_read_the_file(self):
        forums.add_logins(cookies_txt())
        self.assertEqual(forums.login_file(F95).stat().st_mode & 0o777, 0o600)

    def test_an_add_ons_json_works_too_and_visitors_cookies_do_not(self):
        data = [{"domain": ".ulmf.org", "name": "xf_session", "value": "s", "path": "/", "expirationDate": 1.5}]
        self.assertEqual(forums.add_logins(json.dumps(data)), [ULMF])
        self.assertEqual(forums.add_logins(LINE.format(domain="f95zone.to", name="xf_csrf", value="c")), [])
        self.assertEqual(forums.add_logins("not cookies"), [])
        self.assertEqual(forums.add_logins('{"a": '), [])

    def sent(self, url):
        request = urllib.request.Request(url)
        forums._jar(F95).add_cookie_header(request)
        return request.get_header("Cookie") or ""

    def test_the_login_goes_to_that_forum_over_https_only(self):
        forums.add_logins(cookies_txt())
        self.assertIn("secret", self.sent("https://f95zone.to/search/"))
        self.assertIn("secret", self.sent("https://attachments.f95zone.to/a.zip"))
        for url in ("http://f95zone.to/", "https://ulmf.org/", "https://f95zone.to.it/", "https://evilf95zone.to/"):
            self.assertEqual(self.sent(url), "", url)

    def test_covers_and_downloads_use_the_login_until_it_is_removed(self):
        self.assertIs(covers.opener_for("https://f95zone.to/x"), urllib.request.urlopen)
        covers.F95_REFUSED[0] = True
        forums.add_logins(cookies_txt())
        self.assertFalse(covers.F95_REFUSED[0])
        self.assertIsNot(covers.opener_for("https://attachments.f95zone.to/x"), urllib.request.urlopen)
        self.assertIs(covers.opener_for("https://example.org/f95zone.to"), urllib.request.urlopen)
        forums.remove_login(F95)
        self.assertIs(covers.opener_for("https://f95zone.to/x"), urllib.request.urlopen)
        self.assertFalse(forums.has_login(F95))


class Threads(Base):

    TOKEN = '<input type="hidden" name="_xfToken" value="1,a&amp;b">'

    def test_the_games_own_thread_comes_before_mods_and_sequels(self):
        page = (row("/threads/moonlit-shrine-2.12/", "Moonlit Shrine 2 [v1]") + row("/threads/mod.13/", "Moonlit Shrine", label="Mod")
                + row("/threads/moonlit-shrine-v1.11/", "Moonlit Shrine [v1.05] [Kite]", label="RPGM"))
        with self.answers(self.TOKEN, page):
            found = forums.find_threads(F95, "Moonlit Shrine")
        self.assertEqual([t["id"] for t in found], ["11", "13", "12"])
        self.assertEqual([t["exact"] for t in found], [True, False, False])
        self.assertEqual(found[0]["labels"], ["RPGM"])
        self.assertEqual(self.asked[1][1]["_xfToken"], "1,a&b")
        self.assertEqual(self.asked[1][1]["c[title_only]"], "1")

    def test_an_imprecise_name_still_finds_the_game(self):
        """The made-up forum wants every word in the title, as the real one does."""
        titles = {"11": "Kind! Winter Shrine! [v1.10] [Kite]", "12": "Winter Harbor Kind Of Love [Final] [Pine]"}

        def page(_self, path, form=None):
            if form is None:
                return self.TOKEN
            asked.append(form["keywords"])
            wanted = set(re.findall(r"\w+", form["keywords"].lower()))
            return "".join(row(f"/threads/x.{i}/", t) for i, t in titles.items() if wanted <= set(re.findall(r"\w+", t.lower())))
        for words in ("Kind Winter Shrines", "Kind Winter Shrine English", "Kind Wintry Shrine", "KindWinterShrine"):
            asked = []
            with mock.patch.object(forums.Session, "page", page):
                found = forums.find_threads(F95, words)
            self.assertEqual([t["id"] for t in found], ["11"], words)
            self.assertTrue(found[0]["exact"] or found[0]["close"], words)
            self.assertLessEqual(len(asked), 4)

    def strict(self, titles):
        """A made-up forum that wants every word in the title. titles: {id: (title, label)}."""
        def page(_self, path, form=None):
            if form is None:
                return self.TOKEN
            wanted = set(re.findall(r"\w+", form["keywords"].lower()))
            return "".join(row(f"/threads/x.{i}/", t, label=label) for i, (t, label) in titles.items()
                           if wanted <= set(re.findall(r"\w+", t.lower())))
        return mock.patch.object(forums.Session, "page", page)

    def test_a_typed_name_comes_before_the_librarys(self):
        titles = {"11": ("Kind Winter Shrine [Kite]", ""), "12": ("Lost Harbor [Pine]", "")}
        with self.strict(titles):
            found = forums.find_threads(F95, "Kind Wintry Shrine", ["Lost Harbor"])
            self.assertEqual((found[0]["id"], found[0]["close"]), ("11", True))
            found = forums.find_threads(F95, "Something Else Entirely", ["Lost Harbor"])
            self.assertFalse(found[0]["exact"])                    # not what was typed: never certain
            self.assertTrue(forums.find_threads(F95, "Lost Harbour", ["Lost Harbour", "Lost Harbor"])[0]["exact"])

    def test_a_roman_number_is_another_game_too(self):
        for title, name in (("Winter Shrine II", "Winter Shrine"), ("Winter Shrine", "Winter Shrine III"), ("Winter Shrine 2", "Winter Shrine III")):
            self.assertEqual(forums.nearness(title, name), 0, (title, name))
        self.assertGreater(forums.nearness("Kind Winter Shrine II", "Kind Wintry Shrine 2"), 0.8)

    def test_a_mod_does_not_end_the_search_and_odd_writing_is_understood(self):
        titles = {"11": ("Kind Winter Shrine [Kite]", ""), "12": ("Kind Winter Shrines Cheat", "Mod")}
        with self.strict(titles):
            for words in ("Kind Winter Shrines", "Kind_Winter_Shrine", "Kind Winter Shrine v1.10 English"):
                self.assertEqual(forums.find_threads(F95, words)[0]["id"], "11", words)

    def test_a_part_of_the_name_is_close_but_a_sequel_is_not(self):
        for title, close in (("Kind! Winter Shrine!", True), ("Winter Shrine 2", False)):
            forums.connect()
            with self.answers(self.TOKEN, row("/threads/x.11/", title + " [v1] [Kite]")):
                found = forums.find_threads(F95, "Winter Shrine")
            self.assertEqual((found[0]["exact"], found[0]["close"]), (False, close), title)
        two = row("/threads/x.11/", "Kind Winter Shrine") + row("/threads/y.12/", "Cold Winter Shrine")
        forums.connect()
        with self.answers(self.TOKEN, two):                        # which of them? the user says
            self.assertFalse(any(t["close"] for t in forums.find_threads(F95, "Winter Shrine")))

    def test_posts_that_say_save_come_first_and_other_threads_go(self):
        page = (row("/threads/x.11/post-1", "X", "I like it") + row("/threads/y.99/post-2", "Y", "save")
                + row("/threads/x.11/post-3", "X", 'my <em class="textHighlight">save</em>s, 100%'))
        with self.answers(self.TOKEN, page):
            posts = forums.find_posts(F95, "11", "saves")
        self.assertEqual([p["id"] for p in posts], ["3", "1"])
        self.assertEqual(posts[0]["snippet"], "my saves, 100%")
        self.assertEqual(posts[0]["url"], "https://f95zone.to/threads/x.11/post-3")

    def test_an_old_token_is_asked_for_again_once(self):
        import urllib.error
        tries = []

        def page(session, path, form=None):
            if form is None:
                return self.TOKEN
            tries.append(form)
            if len(tries) == 1:
                raise urllib.error.HTTPError("u", 400, "old", {}, None)
            return row("/threads/x.11/post-1", "X", "save")
        with mock.patch.object(forums.Session, "page", page):
            self.assertEqual(len(forums.find_posts(F95, "11", "saves")), 1)
        self.assertEqual(len(tries), 2)

    def test_a_forum_that_shows_no_search_wants_a_login(self):
        with self.answers("<html>log in</html>"), self.assertRaises(forums.LoginNeeded):
            forums.find_posts(F95, "11", "saves")

    def test_a_post_is_plain_text_with_its_own_files(self):
        with self.answers(POST):
            post = forums.read_post(F95, {"id": "50", "url": "u"})
        self.assertEqual(post["author"], "Ann")
        for bad in ("evil", "<img", "javascript", "onclick", "trap", "another"):
            self.assertNotIn(bad, post["html"])
        self.assertIn("k=good", post["html"])
        self.assertEqual([name for name, _ in post["files"]], ["Link: mega.nz/…", "all-saves.zip", "1_guide.pdf"])
        self.assertFalse(any("trap" in url for _, url in post["files"]))

    def test_signed_outside_links_are_never_requested(self):
        import chira_saveinstall as sv
        url = "https://f95zone.to/dl/50/?u=1&k=good"
        with mock.patch.object(forums.Session, "open", side_effect=AssertionError("requested")):
            self.assertFalse(forums.is_attachment(url))
            with self.assertRaises(sv.NeedsBrowser):
                sv.download(url, tempfile.mkdtemp())
            with self.assertRaises(ValueError):
                forums.download(url, tempfile.mkdtemp())

    def served(self, data, url, **headers):
        import email.message
        import io
        answer = io.BytesIO(data)
        answer.geturl = lambda: url
        answer.headers = email.message.Message()
        for name, value in headers.items():
            answer.headers[name.replace("_", "-")] = value
        return mock.patch.object(forums.Session, "open", return_value=answer)

    def test_a_cut_off_download_is_an_error_and_leaves_nothing(self):
        folder = tempfile.mkdtemp()
        url = "https://attachments.f95zone.to/mod.zip"
        with self.served(b"partial", url, Content_Length="1000"), self.assertRaises(ValueError):
            forums.download(url, folder)
        self.assertEqual(os.listdir(folder), [])

    def test_a_file_served_without_a_redirect_gets_its_real_name(self):
        url = "https://ulmf.org/attachments/my-save-zip.123/"
        with self.served(b"x", url):
            self.assertEqual(forums.download(url, tempfile.mkdtemp()).name, "my-save.zip")
        folder = Path(tempfile.mkdtemp())
        with self.served(b"x", url, Content_Disposition='attachment; filename="../../Full save.zip"'):
            path = forums.download(url, folder)
        self.assertEqual(path.parent, folder)
        self.assertTrue(path.name.endswith("Full save.zip"), path.name)

    def test_broken_markup_brings_no_picture_and_no_file_address(self):
        for bad in ('<<x>img src="file://host/share/a.png">', '<img src="file:///etc/passwd" ', '<<b>script>x</script>',
                    '<b style="background:url(file://h/a)">t</b>', '<a href="file://host/share">t</a>',
                    '&lt;img src="file://h/a"&gt;', '<!--<img src="x">-->', '<div><svg><img src="x"></svg></div>'):
            clean = forums.clean_post(bad, F95.url)
            self.assertNotRegex(clean, r"<(img|script|svg)|<\w+ (?!href=\"https?:)", bad)

    def test_a_hidden_part_never_takes_the_rest_of_the_post_along(self):
        for markup, text in (('a<div>x<span class="u-hidden">trap</div>real', "axreal"), ('a<wbr class="u-hidden">real', "areal"),
                             ('<ul><li class="u-hidden">trap<li>r</ul>real', "rreal"),
                             ('<p>a</p><p class="u-hidden">trap<p>real</p>', "areal"),
                             ('<li class="u-hidden"><ul><li>trap</li><li>trap</li></ul>trap</li>real', "real"),
                             ('<span class="u-hidden"/>trap</span>real', "real"), ('<svg/>real', "real"),
                             ('<div class="u-hidden"><b>trap</div>real</b>', "real")):
            self.assertEqual(re.sub("<[^>]+>", "", forums.clean_post(markup, F95.url)), text, markup)

    def test_a_malformed_link_does_not_spoil_the_post(self):
        clean = forums.clean_post('before <a href="http://[broken">link</a> after', F95.url)
        self.assertEqual(clean, "before link after")

    def test_a_download_never_replaces_a_file(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "a.pdf").write_text("mine")
        url = "https://attachments.f95zone.to/2026/a.pdf"
        with self.served(b"new", url, Content_Length="3"):
            path = forums.download(url, folder)
        self.assertEqual((path.name, path.read_text(), (folder / "a.pdf").read_text()), ("a (1).pdf", "new", "mine"))
        self.assertEqual(len(os.listdir(folder)), 2)


class Window(Base):

    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        import chira_common
        chira_common.set_bridge(chira_common.Bridge())
        import chira_ui_forums
        self.ui = chira_ui_forums
        adult = mock.patch.object(covers, "NSFW", True)
        adult.start()
        self.addCleanup(adult.stop)

    def test_without_adult_sites_only_the_other_two_are_there(self):
        import chira_guides as guides
        entry = {"name": "Celeste", "path": "/g/c.exe", "cover_page": {"source": "Steam", "id": "504230"}}
        guide = {"id": "1", "url": "u", "title": "All berries", "snippet": "where", "date": "", "number": ""}
        with mock.patch.object(covers, "NSFW", False), mock.patch.object(guides, "find_posts", return_value=[guide]) as find, \
                mock.patch.object(guides, "read_post", return_value={"html": "<p>text</p>", "author": "Ann", "files": []}):
            w = self.ui.ForumDialog(None, entry, kind="guides", ui={})
            self.assertEqual([w.forum_box.itemText(i) for i in range(w.forum_box.count())], ["Steam guides", "PCGamingWiki"])
            self.wait(lambda: w.list.count())
            self.assertEqual(find.call_args.args[1], "504230")               # the Steam page is known: no search
            self.assertTrue(w.logins_button.isHidden())
            w.list.setCurrentRow(0)
            self.wait(lambda: "text" in w.post_view.toPlainText())
            self.assertIn("All berries · Ann", w.post_view.toPlainText())
            w.close()

    def test_only_what_is_needed_shows(self):
        thread = {"id": "11", "url": "u", "title": "Moonlit Shrine", "labels": []}
        with mock.patch.object(self.ui.ForumDialog, "start"):
            w = self.ui.ForumDialog(None, {"name": "Moonlit Shrine", "path": "/g/Game.exe"}, ui={})
        self.addCleanup(w.deleteLater)
        self.assertTrue(w.files_row.isHidden() and w.find_row.isHidden())
        with mock.patch.object(w, "find_posts") as posts, mock.patch.object(w, "find_threads") as find:
            w.show_threads([])                                       # not found: ask for another name
            self.assertFalse(w.find_row.isHidden())
            w.search_thread()                                        # the one Search button looks for the game then
            self.assertEqual((find.call_count, posts.call_count), (1, 0))
            w.show_threads([{**thread, "exact": True}])
            self.assertTrue(w.find_row.isHidden())
            w.search_thread()
            self.assertEqual((find.call_count, posts.call_count), (1, 2))
            w.wrong_game.click()
            self.assertFalse(w.find_row.isHidden())
            w.query.setText("Another Name")
            w.search_thread()                                        # Search means the name just typed
            self.assertEqual((find.call_count, posts.call_count), (2, 2))
            w.show_threads([{**thread, "exact": False}])             # only other names: choose, or search again
            self.assertFalse(w.find_row.isHidden())
        w.show_files([("saves.zip", "https://f95zone.to/attachments/saves-zip.1/")])
        self.assertFalse(w.files_row.isHidden())
        w.show_files([])
        self.assertTrue(w.files_row.isHidden())

    def test_the_save_window_opens_a_forum_whatever_was_used_last(self):
        with mock.patch.object(self.ui.ForumDialog, "start"):
            w = self.ui.ForumDialog(None, {"name": "X", "path": "/g/x.exe"}, ui={"forum": "PCGamingWiki"}, forum=True)
        self.assertEqual(w.forum, F95)
        w.close()

    def wait(self, ok):
        end = time.time() + 10
        while not ok() and time.time() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(ok())

    def test_a_thread_its_posts_and_a_file(self):
        thread = {"id": "11", "url": "u", "title": "Moonlit Shrine", "labels": [], "exact": True}
        post = {"id": "50", "url": "p", "snippet": "my save", "date": "2026-01-02", "number": "7"}
        content = {"html": "<p>hello</p>", "author": "Ann", "files": [
            ("saves.zip", "https://f95zone.to/attachments/saves-zip.1/"), ("guide.pdf", "https://attachments.f95zone.to/guide.pdf"),
            ("Link: mega", "https://f95zone.to/dl/50/?k=1")]}
        entry = {"name": "Moonlit Shrine", "path": "/g/Game.exe"}
        with mock.patch.object(forums, "find_threads", return_value=[thread]) as find, \
                mock.patch.object(forums, "find_posts", return_value=[post]), \
                mock.patch.object(forums, "read_post", return_value=content):
            w = self.ui.ForumDialog(None, entry, ui={})
            self.wait(lambda: w.list.count())
            self.assertEqual(entry["forum_threads"]["F95zone"]["id"], "11")
            w.list.setCurrentRow(0)
            self.wait(lambda: "hello" in w.post_view.toPlainText())
            labels = []
            for i in range(3):
                w.files.setCurrentIndex(i)
                labels.append(w.get_button.text())
            self.assertEqual(labels, ["Get this save", "Download", "Get this save"])
            w.kind_box.setCurrentIndex(w.kind_box.findData("mods"))         # a mod is no save
            self.wait(lambda: w.list.count())
            w.list.setCurrentRow(0)
            self.wait(lambda: "hello" in w.post_view.toPlainText())
            self.assertEqual(w.get_button.text(), "Download")
            w.close()
            find.reset_mock()
            again = self.ui.ForumDialog(None, entry, ui={})                 # the thread is remembered
            self.wait(lambda: again.list.count())
            find.assert_not_called()
            again.close()

    def test_a_close_name_is_opened_said_and_not_remembered(self):
        thread = {"id": "11", "url": "u", "title": "Kind! Winter Shrine!", "labels": [], "exact": False, "close": True}
        entry = {"name": "Winter Shrine", "path": "/g/Game.exe", "cover_page": {"title": "[ENG] Kind! Winter Shrine! (RJ100001)"}}
        content = {"html": "<p>hello</p>", "author": "Ann", "files": [("Link: mega", "https://f95zone.to/dl/1/?k=1")]}
        with mock.patch.object(forums, "find_threads", return_value=[thread]) as find, \
                mock.patch.object(forums, "find_posts", return_value=[]), \
                mock.patch.object(forums, "read_post", return_value=content) as read:
            w = self.ui.ForumDialog(None, entry, ui={})
            self.wait(lambda: w.list.count())
            self.assertIn("[ENG] Kind! Winter Shrine! (RJ100001)", find.call_args.args[2])     # its name on another site helps
            self.assertIn("Kind! Winter Shrine!", w.status.text())
            self.assertNotIn("forum_threads", entry)
            w.list.setCurrentRow(0)                              # nothing on the topic: the thread's first post is offered
            self.wait(lambda: "hello" in w.post_view.toPlainText())
            self.assertIsNone(read.call_args.args[1]["id"])
            self.assertNotEqual(w.get_button.text(), "Get this save")          # its links are the game itself
            w.close()

    def test_an_unsure_thread_is_remembered_only_when_chosen(self):
        thread = {"id": "11", "url": "u", "title": "Other", "labels": [], "exact": False, "close": False}
        entry = {"name": "Winter Shrine", "path": "/g/Game.exe"}
        post = {"id": "50", "url": "p", "snippet": "s", "date": "2026-01-02", "number": "7"}
        with mock.patch.object(forums, "find_threads", return_value=[thread]), mock.patch.object(forums, "find_posts", return_value=[post]):
            w = self.ui.ForumDialog(None, entry, ui={})
            self.wait(lambda: w.thread_box.count())
            w.kind_box.setCurrentIndex(w.kind_box.findData("mods"))
            self.wait(lambda: w.list.count())
            self.assertNotIn("forum_threads", entry)
            w.thread_box.activated.emit(0)                       # the same one picked in the list
            self.wait(lambda: "forum_threads" in entry)
            w.close()

    def test_the_post_view_loads_nothing(self):
        from PySide6.QtCore import QUrl
        view = self.ui.QuietBrowser()
        self.assertIsNone(view.loadResource(3, QUrl("file:///etc/hostname")))
        # an empty picture: for None, Qt opens the file by its name itself
        self.assertEqual(view.loadResource(2, QUrl("file:///etc/hostname")).width(), 1)

    def test_a_file_links_tooltip_is_text(self):
        from PySide6.QtCore import Qt
        dialog = self.ui.ForumDialog(None, {"name": "Moonlit Shrine", "path": "/g/Game.exe"})
        self.addCleanup(dialog.deleteLater)
        dialog.show_files([("a", "https://mega.nz/<img src='/x.png'>")])
        self.assertNotIn("<img", dialog.files.itemData(0, Qt.ToolTipRole))

    def test_a_late_answer_stays_with_the_forum_it_was_asked_from(self):
        import threading
        go = threading.Event()
        self.addCleanup(go.set)
        thread = {"id": "11", "url": "u", "title": "Moonlit Shrine", "labels": [], "exact": True}
        entry = {"name": "Moonlit Shrine", "path": "/g/Game.exe"}

        def posts(*_args, **_kw):
            go.wait(10)
            return [{"id": "50", "url": "p", "snippet": "s", "date": "2026-01-02", "number": "7"}]
        with mock.patch.object(forums, "find_threads", side_effect=lambda f, *a, **k: [thread] if f == F95 else []), \
                mock.patch.object(forums, "find_posts", side_effect=posts) as asked:
            w = self.ui.ForumDialog(None, entry, ui={})
            self.wait(lambda: asked.called)
            w.name_edit.setText("") if hasattr(w, "name_edit") else None
            w.forum_box.setCurrentIndex(1)
            go.set()
            end = time.time() + 0.5
            while time.time() < end:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertNotIn("ULMF", entry.get("forum_threads") or {})
            self.assertEqual(w.list.count(), 0)
            w.close()

    def test_a_login_removed_during_its_test_stays_removed(self):
        import threading
        go = threading.Event()
        self.addCleanup(go.set)
        forums.add_logins(cookies_txt())
        with mock.patch.object(forums, "logged_in", side_effect=lambda *a: go.wait(10)) as asked:
            w = self.ui.ForumLoginsDialog(None)
            w.test(F95)
            self.wait(lambda: asked.called)
            w.remove(F95)
            text = w.rows[F95][0].text()
            go.set()
            end = time.time() + 0.5
            while time.time() < end:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertEqual(w.rows[F95][0].text(), text)
            w.close()

    def test_a_missing_login_is_explained(self):
        with mock.patch.object(forums, "find_threads", side_effect=forums.LoginNeeded("F95zone")):
            w = self.ui.ForumDialog(None, {"name": "X", "path": "/g/Game.exe"}, ui={})
            self.wait(lambda: "login" in w.status.text())
            w.close()


if __name__ == "__main__":
    unittest.main()
