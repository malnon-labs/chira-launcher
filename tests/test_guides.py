"""Steam guides and PCGamingWiki pages, in the shape the sites send them."""
import json
import unittest
import urllib.error
from unittest import mock

import _env  # noqa: F401
import chira_forums as forums
import chira_guides as guides

GUIDES = '''<a class="workshopItemCollection ugc" data-appid="5" data-publishedfileid="11"><div class="workshopItemTitle">
 All berries </div><div class="workshopItemShortDesc">Where they are</div></a>
<a class="workshopItemCollection ugc" data-appid="5" data-publishedfileid="12"><div class="workshopItemTitle">100% save file</div></a>'''
GUIDE = '''<div class="guideTopDescription" id="x">Short</div><div class="subSection detailBox" id="1"><div class="subSectionTitle">Intro</div>
<div class="subSectionDesc"><b>Hello</b> <img src="https://x/y.png"><a href="https://steamcommunity.com/linkfilter/?u=https%3A%2F%2Fmega.nz%2Ffile%2Fa">save</a>
</div> <div style="clear: both"></div> </div><script>evil()</script><div class="commentthread">rude</div>'''
WIKI = '''<h2><span class="mw-headline" id="Game_data">Game data</span></h2>
<h3><span class="mw-headline" id="Save_game_data_location">Save game data location</span><span class="mw-editsection"><a>edit</a></span></h3>
<table class="x"><tr><td>Windows</td><td>Saves<sup class="reference">[1]</sup></td></tr></table>
<h2><span class="mw-headline" id="Issues_fixed">Issues fixed</span></h2><h3><span class="mw-headline" id="Stutter">Stutter</span></h3><p>Set X</p>
<h2><span class="mw-headline" id="Video">Video</span></h2><p>FOV</p>'''


class Guides(unittest.TestCase):

    def setUp(self):
        guides._pages.clear()

    def pages(self, *answers):
        return mock.patch.object(forums.Session, "page", side_effect=list(answers))

    def test_guides_that_fit_the_topic_come_first(self):
        with self.pages(GUIDES):
            found = guides.find_posts(guides.STEAM, "5", "saves")
        self.assertEqual([(g["id"], g["title"]) for g in found], [("12", "100% save file"), ("11", "All berries")])

    def test_a_guide_is_plain_text_with_the_real_links(self):
        with self.pages(GUIDE):
            guide = guides.read_post(guides.STEAM, {"id": "11"})
        for bad in ("evil", "<img", "rude", "linkfilter"):
            self.assertNotIn(bad, guide["html"])
        self.assertIn("Hello", guide["html"])
        self.assertEqual([url for _, url in guide["files"]], ["https://mega.nz/file/a"])

    def test_wiki_sections_by_topic_and_the_page_is_asked_once(self):
        with self.pages(json.dumps({"parse": {"text": WIKI}})) as asked:
            titles = {k: [p["title"] for p in guides.find_posts(guides.WIKI, "Celeste", k)] for k in ("saves", "fixes", "guides")}
            post = guides.find_posts(guides.WIKI, "Celeste", "saves")[0]
            text = guides.read_post(guides.WIKI, post)["html"]
        self.assertEqual(titles, {"saves": ["Game data › Save game data location"], "fixes": ["Issues fixed › Stutter"], "guides": ["Video"]})
        self.assertEqual(post["url"], "https://www.pcgamingwiki.com/wiki/Celeste#Save_game_data_location")
        self.assertIn("<td>Saves</td>", text)
        self.assertEqual(asked.call_count, 1)

    def test_a_busy_site_is_asked_again(self):
        busy = urllib.error.HTTPError("u", 429, "busy", {}, None)
        with self.pages(busy, busy, "ok", busy, busy), mock.patch.object(guides.time, "sleep") as sleep:
            self.assertEqual(guides._page(guides.WIKI, "/x"), "ok")
            with self.assertRaises(guides.NoAnswer):            # Steam: one more try, then the browser
                guides._page(guides.STEAM, "/x")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [4, 12, 4])


    def test_nothing_is_asked_once_the_window_is_closed(self):
        busy = urllib.error.HTTPError("u", 503, "busy", {}, None)
        still = [True]
        with self.pages(busy, "late") as asked, mock.patch.object(guides.time, "sleep", lambda s: still.clear()):
            with self.assertRaises(forums.Stopped):
                forums.while_open(lambda: bool(still), lambda: guides._page(guides.WIKI, "/x"))
        self.assertEqual(asked.call_count, 1)
        session = forums.Session(guides.WIKI)
        with mock.patch.object(session.opener, "open") as sent, self.assertRaises(forums.Stopped):
            forums.while_open(lambda: False, lambda: session.open("a request"))
        sent.assert_not_called()

    def test_the_table_of_contents_is_no_section(self):
        parts = guides._cut_wiki('<h2 id="mw-toc-heading">Contents</h2><ul><li>Video</li></ul>' + WIKI)
        self.assertNotIn("Contents", [p["title"] for p in parts])

if __name__ == "__main__":
    unittest.main()
