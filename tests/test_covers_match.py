"""Cover matching: ads and site banners are never taken as covers, download-site titles are matched by their bare
name (the "Moonlit Shrine" case), and sites switched off in Settings are not asked."""
import struct
import unittest
from unittest import mock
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


class Steam(unittest.TestCase):

    def setUp(self):
        covers.STEAM_KEPT.clear()
        covers.STEAM_REFUSED[0] = None
        self.addCleanup(covers.STEAM_KEPT.clear)
        self.addCleanup(covers.STEAM_REFUSED.__setitem__, 0, None)
        self.asked = []

    def answer(self, url, *_):
        self.asked.append(url)
        if "storesearch" in url:
            return {"items": [{"id": 70}, {"id": 71}]}
        ident = url.split("appids=")[1].split("&")[0]
        return {ident: {"success": True, "data": {"name": {"70": "Half-Life"}.get(ident, "Other"), "header_image": "https://s/h.jpg",
                                                  "about_the_game": "Text", "genres": [{"description": "Action"}],
                                                  "screenshots": [{"path_full": "https://s/1.jpg"}]}}}

    def test_cover_tags_and_description_share_their_requests(self):
        with mock.patch.object(covers, "_json", self.answer):
            for _ in range(3):
                app = covers.steam_search("Half-Life")[0]
            self.assertEqual(covers.steam_genres(app["id"]), ["Action"])
            self.assertEqual(covers.about_steam(app)["text"], "Text")
        self.assertEqual(len(self.asked), 4)               # the search, two games, one Japanese title

    def test_after_a_refusal_steam_is_left_alone_for_a_while(self):
        import urllib.error
        refuse = mock.Mock(side_effect=urllib.error.HTTPError("u", 403, "no", {}, None))
        with mock.patch.object(covers, "_json", refuse):
            with self.assertRaises(urllib.error.HTTPError):
                covers.steam_search("Half-Life")
            with self.assertRaises(covers.SteamBusy):
                covers.steam_search("Portal")
        self.assertEqual(refuse.call_count, 1)
        self.assertGreater(covers.steam_wait(), 300)

    def test_no_answer_counts_as_a_refusal(self):
        with mock.patch.object(covers, "_json", return_value=None), self.assertRaises(covers.SteamBusy):
            covers.steam_search("Half-Life")
        self.assertGreater(covers.steam_wait(), 300)

    def test_the_japanese_title_is_asked_for_a_romaji_name(self):
        self.assertTrue(covers.romaji_like("Sakura no Mori"))
        self.assertFalse(covers.romaji_like("Half-Life"))
        self.assertFalse(covers.romaji_like("Moonlit Shrine"))

    def test_an_itch_page_gives_text_and_pictures(self):
        page = ('<meta name="description" content="A tiny game &amp; more"/><div class="formatted_description user_formatted">'
                '<p><span></span></p></div><div class="screenshot_list"><a href="https://img.itch.zone/a/original/b.png">'
                '<img src="https://img.itch.zone/small.png"></a></div>')
        with mock.patch.object(covers, "_get", return_value=page.encode()):
            about = covers.about_itch({"link": "https://x.itch.io/y"})
        self.assertEqual((about["text"], about["shots"]), ("A tiny game & more", ["https://img.itch.zone/a/original/b.png"]))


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

    def test_a_steam_id_does_not_stop_the_other_sites_when_steam_refuses(self):
        covers.gog_search = lambda q: [covers._cand("GOG", "Great Game", "https://g/x.png")]
        with mock.patch.object(covers, "steam_app", side_effect=covers.SteamBusy()):
            found = covers.confident("/g/RY-3700350 Great Game/g.exe", ["Great Game"])
        self.assertEqual([c["source"] for c in found], ["GOG"])

    def test_the_exe_names_namesake_is_only_a_guess(self):
        covers.itch_search = lambda q: [covers._cand("itch.io", "lisa", "https://i/l.png")] if q == "LISA" else []
        near = []
        self.assertEqual(covers.confident("/g/x/LISA.exe", ["LISA The Painful", "LISA"], near), [])
        self.assertEqual([c["title"] for _, c in near], ["lisa"])
        self.assertEqual(len(covers.confident("/g/x/LISA.exe", ["LISA"])), 1)

    def test_part_one_is_only_a_guess_for_its_sequel(self):
        covers.steam_search = lambda q: [covers._cand("Steam", "Lantern Garden", "https://s/1.png")]
        for queries in (["Lantern Garden 2", "Lantern Garden"], ["Lantern Garden", "Lantern Garden II"]):
            near = []
            self.assertEqual(covers.confident("/g/x/Lantern Garden.exe", queries, near), [], queries)
            self.assertIn("Lantern Garden", [c["title"] for _, c in near])
        for queries in (["Lantern Garden"], ["Lantern Garden v2", "Lantern Garden"], ["Lantern Garden 64bit", "Lantern Garden"],
                        ["Lantern Garden", "LanternGarden3D"], ["Lantern Garden DX11", "Lantern Garden"], ["Lantern Garden R18", "Lantern Garden"]):
            self.assertEqual(len(covers.confident("/g/x/Lantern Garden.exe", queries)), 1, queries)

    def test_japanese_sequels_are_not_part_one(self):
        covers.vndb_search = lambda q: [covers._cand("VNDB", "月の庭園", "https://s/1.png")]
        for name in ("月の庭園Ⅱ", "月の庭園２", "月の庭園II", "月の庭園2"):
            near = []
            self.assertEqual(covers.confident("/g/x/Game.exe", [name], near), [], name)
            self.assertEqual(covers.confident("/g/x/Game.exe", [name, "月の庭園"], near), [], name)
        self.assertEqual(len(covers.confident("/g/x/Game.exe", ["月の庭園"])), 1)

    def test_the_sequel_itself_is_still_exact(self):
        covers.steam_search = lambda q: [covers._cand("Steam", "Lantern Garden 2", "https://s/2.png")]
        found = covers.confident("/g/x/Lantern Garden.exe", ["Lantern Garden 2", "Lantern Garden"])
        self.assertEqual([c["title"] for c in found], ["Lantern Garden 2"])

    def test_a_title_cannot_carry_markup(self):
        self.assertEqual(covers._cand("x", "a &lt;img src=\"//h/x.png\"&gt; I <3 it", "u")["title"],
                         "a ‹img src=\"//h/x.png\"> I <3 it")

    def test_switched_off_site_is_not_asked(self):
        covers.OFF.add("Ryuugames")
        asked = []
        covers.ryuugames_search = lambda q: asked.append(q) or list(RYUU_POSTS)
        self.assertEqual(covers.confident("/g/Moonlit Shrine/Game.exe", ["Moonlit Shrine"]), [])
        self.assertEqual(asked, [])
        self.assertFalse(covers.allowed("Ryuugames"))
        self.assertTrue(covers.allowed("Steam"))


class PickerSites(unittest.TestCase):
    """Find cover & name: the sites ticked in the window itself."""

    def test_a_site_left_out_this_time_is_not_asked(self):
        from unittest import mock
        asked = []
        sources = [(name, lambda q, name=name: asked.append(name) or [covers._cand(name, q, f"https://{name}/x.webp")])
                   for name in ("Steam", "GOG")]
        with mock.patch.object(covers, "NAME_SOURCES", sources), mock.patch.object(covers, "JA_SOURCES", []):
            found = list(covers.candidates("/g/Moonlit Shrine/Game.exe", ["Moonlit Shrine"], off={"Steam", "Web (Bing)"}))
        self.assertEqual((asked, [c["source"] for c in found]), (["GOG"], ["GOG"]))

    def test_the_choice_is_remembered_and_searches_again(self):
        from types import SimpleNamespace
        from unittest import mock
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication, QCheckBox, QWidget
        QApplication.instance() or QApplication([])
        import chira_dialogs as dialogs
        main = QWidget()
        main.profiles, main.library = {"ui": {}}, SimpleNamespace(cover=lambda path: None)
        with mock.patch.object(dialogs.CoverPicker, "search") as search, mock.patch.object(dialogs, "write_json"):
            picker = dialogs.CoverPicker(main, {"path": "/g/Game.exe", "name": "Moonlit Shrine"})
            menu = picker.sites_button.menu()
            menu.aboutToShow.emit()
            next(b for b in menu.findChildren(QCheckBox) if b.text() == "Steam").setChecked(False)
            search.reset_mock()
            menu.aboutToHide.emit()
            search.assert_called_once()
        self.assertEqual(main.profiles["ui"]["picker_sites_off"], ["Steam"])
        self.assertIn("/", picker.sites_button.text())
        picker.deleteLater()
        QApplication.sendPostedEvents(picker, QEvent.DeferredDelete)       # now, while its parent `main` still lives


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
