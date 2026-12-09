"""Cover matching: ads and site banners are never taken as covers, download-site titles are matched by their bare
name (the "Moonlit Shrine" case), and sites switched off in Settings are not asked."""
import struct
import unittest
import zlib

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_covers as covers
import chira_saves as saves


def png(w, h):
    head = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return head + struct.pack(">I", zlib.crc32(head[12:])) + b"\0" * 2000


def gif(w, h):
    return b"GIF89a" + struct.pack("<HH", w, h) + b"\0" * 2000


def jpeg(w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHH", 17, 8, h, w) + b"\0" * 12
    return b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\0" + b"\0" * 9 + sof + b"\0" * 2000


# Real titles and image URLs (Ryuugames and Kimochi, 2026-12-08)
RYUU_POSTS = [
    {"source": "Ryuugames", "title": "[ENG] Moonlit Shrine (V1.05) (RJ100001)",
     "url": "https://www.ryuugames.com/wp-content/uploads/2026/08/RJ100001.jpg"},
    {"source": "Ryuugames", "title": "MoonlitShrine2 ~City of Paper Lanterns~ (V25.08.11) (V2.07) (RJ01000002)",
     "url": "https://www.ryuugames.com/wp-content/uploads/2024/06/MoonlitShrine2-City-of-Paper-Lanterns.webp"},
]
KIMOCHI_PAGE = """
<div class="sidebar"><img src="https://kimochi.info/wp-content/uploads/otkf/otkf_lg_3.gif"></div>
<div><img src="https://kimochi.info/wp-content/uploads/2024/06/RJ01000002_img_main.webp"></div>
"""


class AdsAndBanners(unittest.TestCase):

    def test_ad_and_logo_urls(self):
        for url in ("https://kimochi.info/wp-content/uploads/otkf/otkf_lg_3.gif",
                    "https://www.ryuugames.com/wp-content/uploads/2025/06/new-banner.gif",
                    "https://www.ryuugames.com/wp-content/uploads/2025/03/new_banner-150x125.gif",
                    "https://www.ryuugames.com/wp-content/uploads/2020/11/11_logo-black-300x99-1.png",
                    "https://www.ryuugames.com/wp-content/uploads/2026/09/4526_196_x_971x120_en.gif",
                    "https://www.ryuugames.com/wp-content/uploads/ryuu-ui/misaki-tobisawa-original.png"):
            self.assertTrue(covers.is_ad(url), url)
        for url in ("https://cdn.akamai.steamstatic.com/steam/apps/1/header.jpg",
                    "https://x.org/wp-content/uploads/2024/01/The-Banner-Saga.jpg",
                    "https://www.ryuugames.com/wp-content/uploads/2026/08/RJ100001.jpg"):
            self.assertFalse(covers.is_ad(url), url)

    def test_image_size(self):
        self.assertEqual(covers.image_size(png(560, 420)), (560, 420))
        self.assertEqual(covers.image_size(gif(1092, 135)), (1092, 135))
        self.assertEqual(covers.image_size(jpeg(460, 215)), (460, 215))
        self.assertIsNone(covers.image_size(b"<html>nope</html>" * 200))

    def test_download_refuses_strip_banners_and_icons(self):
        saved = covers._get
        try:
            for data, ok in ((gif(1092, 135), False), (png(64, 64), False), (png(560, 420), True),
                             (jpeg(460, 215), True), (png(800, 218), True)):     # 3.7:1 is a real wide cover
                covers._get = lambda url, d=data: d
                if ok:
                    self.assertEqual(covers.download("https://x/a.png"), data)
                else:
                    with self.assertRaises(ValueError):
                        covers.download("https://x/a.png")
        finally:
            covers._get = saved

    def test_kimochi_fallback_skips_ads_and_is_never_auto_picked(self):
        saved = covers._get
        covers._get = lambda url: KIMOCHI_PAGE.encode()
        try:
            found = covers.kimochi_search("Moonlit Shrine")
        finally:
            covers._get = saved
        self.assertEqual([c["url"] for c in found],
                         ["https://kimochi.info/wp-content/uploads/2024/06/RJ01000002_img_main.webp"])
        self.assertTrue(found[0]["guess"])


class BareTitles(unittest.TestCase):

    def test_tags_codes_and_versions_go(self):
        for title, bare in (("[ENG] Moonlit Shrine (V1.05) (RJ100001)", "Moonlit Shrine"),
                            ("Moonlit Shrine [v1.05] [Studio Kite]", "Moonlit Shrine"),
                            ("RJ100001 Moonlit Shrine ver1.2", "Moonlit Shrine"),
                            ("【English】The Three Charms", "The Three Charms"),
                            ("Cool Game v1.0.3", "Cool Game"),
                            ("Hotel 2", "Hotel 2")):
            self.assertEqual(covers.bare_title(title), bare)


class Confident(unittest.TestCase):
    """The automatic fetch takes the Ryuugames post whose bare title is the game's name, not the sequel."""

    def setUp(self):
        self.saved = {name: getattr(covers, name) for name in (
            "NSFW", "f95_search", "steam_search", "gog_search", "epic_search", "itch_search", "vndb_search",
            "lutris_search", "dlsite_search", "ryuugames_search", "otomi_search", "kimochi_search")}
        for name in self.saved:
            if name.endswith("_search"):
                setattr(covers, name, lambda q: [])
        covers.ryuugames_search = lambda q: list(RYUU_POSTS)
        covers.kimochi_search = lambda q: [covers._cand("Kimochi", q, "https://k/uploads/2024/06/x.webp", guess=True)]
        covers.NSFW = True
        covers.OFF.clear()

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(covers, name, value)
        covers.OFF.clear()

    def test_a_download_site_title(self):
        found = covers.confident("/g/Moonlit Shrine/Game.exe", ["Moonlit Shrine"])
        self.assertEqual([c["url"] for c in found], [RYUU_POSTS[0]["url"]])

    def test_switched_off_site_is_not_asked(self):
        covers.OFF.add("Ryuugames")
        asked = []
        covers.ryuugames_search = lambda q: asked.append(q) or list(RYUU_POSTS)
        self.assertEqual(covers.confident("/g/Moonlit Shrine/Game.exe", ["Moonlit Shrine"]), [])
        self.assertEqual(asked, [])
        self.assertFalse(covers.allowed("Ryuugames"))
        self.assertTrue(covers.allowed("Steam"))


class SitesDialogAdult(unittest.TestCase):

    def test_adult_sites_hidden_and_their_choice_kept(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from chira_dialogs import SitesDialog
        saved = covers.NSFW
        covers.NSFW = False
        try:
            d = SitesDialog(None, {"Kimochi", "GOG"}, set())
            self.assertNotIn("Kimochi", d.boxes["covers"])
            self.assertNotIn("doujin-savedata.blog.jp", d.boxes["saves"])
            self.assertIn("Steam", d.boxes["covers"])
            self.assertEqual(d.sites_off()["covers"], ["GOG", "Kimochi"])     # hidden Kimochi stays off
            covers.NSFW = True
            d = SitesDialog(None, {"Kimochi"}, set())
            self.assertFalse(d.boxes["covers"]["Kimochi"].isChecked())
        finally:
            covers.NSFW = saved


class SaveSitesOff(unittest.TestCase):

    def test_switched_off_save_site_is_skipped(self):
        saved = saves._wordpress, saves.OFF.copy(), covers.NSFW
        asked = []
        saves._wordpress = lambda label, site, query, limit=6: asked.append(label) or []
        covers.NSFW = False
        saves.OFF.clear()
        saves.OFF.add("SaveGame.Pro")
        try:
            saves.search({"path": "/g/Cool Game/Game.exe", "name": "Cool Game"})
        finally:
            saves._wordpress, covers.NSFW = saved[0], saved[2]
            saves.OFF.clear()
            saves.OFF.update(saved[1])
        self.assertNotIn("SaveGame.Pro", asked)
        self.assertIn("SaveGameDownload", asked)


if __name__ == "__main__":
    unittest.main()
