"""A game's description from its F95zone thread. The page is made up, in the forum's shape."""
import unittest
from unittest import mock

import _env  # noqa: F401
import chira_covers as covers

IMG = "https://attachments.f95zone.to/2026/04/"
PAGE = f'''<html><head><meta property="og:title" content="RPGM - Completed - Kind! Winter Shrine! [v1.10] [Kite]"/></head>
<h1 class="p-title-value"><span class="label label--rpgm">RPGM</span><span class="label-append">&nbsp;</span>Kind! Winter Shrine! [v1.10] [Kite]</h1>
<article class="message" data-content="post-1"><div class="bbWrapper"><div><script>{{"lightbox_close": "Close"}}</script>
<img src="data:x" data-src="{IMG}1_cover.jpg"><noscript><img src="{IMG}1_cover.jpg"></noscript></div><br />
<b>Overview</b>:<br />A shrine in the snow.<br />Download the stars, says the priest.<br />&#8203;<br />
<b>Thread Updated</b>: 2026-04-19<br /><b>Developer</b>: Kite<br /><b>Installation</b>:<br />Unpack and run this file, that is all there is.<br />
<a href="https://f95zone.to/dl/1/?k=1">MEGA</a> <a href="{IMG}2_a.png"><img data-src="{IMG}thumb/2_a.png"></a>
<a href="{IMG}3_guide.pdf">guide</a> <a href="{IMG}4_b.jpg"><img data-src="{IMG}thumb/4_b.jpg"></a></div></article>
<article class="message" data-content="post-2"><div class="bbWrapper">Overview:<br />rude <a href="{IMG}9_no.jpg">x</a></div></article>'''
LINK = "https://f95zone.to/threads/kind-winter-shrine-v1-10-kite.77/"


class F95About(unittest.TestCase):

    def page(self, text=PAGE):
        return mock.patch.multiple(covers, NSFW=True, _get=mock.Mock(return_value=text.encode()))

    def test_the_overview_and_the_pictures_of_the_first_post(self):
        with self.page():
            info = covers.about_from({"source": "F95zone", "id": "77", "title": "", "url": IMG + "1_cover.jpg"})
        self.assertEqual(info["text"], "A shrine in the snow.\nDownload the stars, says the priest.")
        self.assertEqual(info["shots"], [IMG + "2_a.png", IMG + "4_b.jpg"])
        self.assertEqual((info["source"], info["title"]), ("F95zone", "Kind! Winter Shrine! [v1.10] [Kite]"))
        self.assertEqual(info["link"], "https://f95zone.to/threads/77/")

    def test_an_overview_on_the_line_of_its_heading(self):
        with self.page(PAGE.replace("</b>:<br />A shrine", "</b>: A shrine")):
            self.assertTrue(covers.about_from({"source": "F95zone", "id": "77"})["text"].startswith("A shrine in the snow."))

    def test_nothing_but_the_overview(self):
        end = PAGE.index("<b>Thread Updated</b>")
        signed = PAGE[:end] + '<div class="js-selectToQuoteEnd">&nbsp;</div></div>Bob and 200 others RJ100009' + PAGE[PAGE.index("</article>"):]
        with self.page(signed):
            self.assertNotIn("Bob", covers.about_from({"source": "F95zone", "id": "77"})["text"])
        story = "A shrine in the snow.<br />Download the stars, says the priest.<br />&#8203;<br />"
        with self.page(PAGE.replace(story, "")):
            self.assertNotIn("Thread Updated", covers.about_from({"source": "F95zone", "id": "77"})["text"])
        with self.page(PAGE.replace("<b>Overview</b>:", "<b>Overview</b>")):
            self.assertEqual(covers.about_from({"source": "F95zone", "id": "77"})["text"].count("\n"), 1)

    def test_a_switched_off_site_is_not_asked_for_a_cover(self):
        with self.page() as asked, mock.patch.object(covers, "NSFW", False):
            self.assertIsNone(covers.page_cover(covers.page_from_link(LINK)))
            covers._get.assert_not_called()

    def test_a_pasted_thread_link_is_read_as_a_thread(self):
        for link in (LINK, LINK + "page-3#post-9", "f95zone.to/threads/77/"):
            page = covers.page_from_link(link)
            self.assertEqual((page["source"], page["id"]), ("F95zone", "77"), link)
        self.assertNotEqual((covers.page_from_link("https://f95zone.to/latest/") or {}).get("source"), "F95zone")
        with self.page():
            self.assertEqual(covers.page_cover(covers.page_from_link(LINK)), IMG + "1_cover.jpg")

    def test_it_is_used_after_the_stores_and_only_with_adult_sites(self):
        found = [{"source": "F95zone", "id": "77", "title": "Kind! Winter Shrine!"}]
        with self.page():
            self.assertEqual(covers.about(found)["source"], "F95zone")
        with self.page(), mock.patch.object(covers, "NSFW", False):
            self.assertIsNone(covers.about(found))
        self.assertLess(covers.ABOUT_ORDER.index("Steam"), covers.ABOUT_ORDER.index("F95zone"))


if __name__ == "__main__":
    unittest.main()
