import json
import tempfile
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_covers as covers
import chira_saves as saves

DOUJIN_PAGE = """<script>ld_blog_vars.articles.push({
       id : '31875828',
       permalink : 'https://doujin-savedata.blog.jp/archives/31875828.html',
       title : '爆乳怪異帖2〜夢魔と終わらない搾精病棟〜　セーブデータ　[RJ01671334]',
       date : '2026-11-08 17:00:05'
     });</script>
<script>ld_blog_vars.articles.push({ permalink : 'https://doujin-savedata.blog.jp/', title : '同人ゲーム　セーブデータ' });</script>"""

WP_POSTS = [{"title": {"rendered": "PC &#8211; Hollow Knight"}, "link": "https://a/pc-hk", "date": "2020-02-05T00:00"},
            {"title": {"rendered": "Hollow Knight 100% Completed PS4 Save"}, "link": "https://a/ps4", "date": ""},
            {"title": {"rendered": "Lego Batman 3"}, "link": "https://a/lego", "date": ""}]


class Saves(unittest.TestCase):

    def setUp(self):
        self.calls = []
        self.real_get, self.real_json, self.nsfw = covers._get, covers._json, covers.NSFW

        def fake_get(url, *a, **k):
            self.calls.append(url)
            return DOUJIN_PAGE.encode()

        def fake_json(url, *a, **k):
            self.calls.append(url)
            return WP_POSTS

        covers._get, covers._json = fake_get, fake_json

    def tearDown(self):
        covers._get, covers._json, covers.NSFW = self.real_get, self.real_json, self.nsfw

    def test_queries_order(self):
        e = {"path": "/g/[RJ01671334] Game/Game.exe", "name": "Bakunyuu", "name_original": "爆乳怪異帖2〜夢魔〜"}
        self.assertEqual(saves.queries(e)[:3], [("rj", "RJ01671334"), ("japanese", "爆乳怪異帖2〜夢魔〜"),
                                                ("japanese", "爆乳怪異帖2")])
        self.assertEqual(saves.queries(e)[-1], ("name", "Bakunyuu"))

    def test_adult_site_only_when_switch_on(self):
        e = {"path": "/g/RJ01671334/Game.exe", "name": "Hollow Knight"}
        covers.NSFW = False
        saves.search(e)
        self.assertFalse(any("doujin-savedata" in u for u in self.calls))
        labels = [label for label, _ in saves.browser_searches("RJ01671334", "Hollow Knight", "ホロウ")]
        self.assertFalse(any("f95zone" in l or "doujin-savedata" in l for l in labels))
        self.assertIn("Hollow Knight save download", labels)
        self.assertFalse(any("100%" in l for l in labels))
        covers.NSFW = True
        result = saves.search(e)
        self.assertTrue(any("doujin-savedata" in u for u in self.calls))
        self.assertEqual(result["hits"][0]["site"], "doujin-savedata")
        self.assertEqual(result["hits"][0]["date"], "2026-11-08")
        self.assertEqual(sum(h["site"] == "doujin-savedata" for h in result["hits"]), 1)   # blog home ignored

    def test_browser_searches_adult(self):
        covers.NSFW = True
        for engine, host in (("Google", "google.com"), ("Bing", "bing.com"), ("DuckDuckGo", "duckduckgo.com"),
                             ("Yandex", "yandex.com")):
            found = saves.browser_searches("RJ01671334", "Summer Witch", "なつまじょ", engine)
            engine_items = found[:found.index(("", ""))]
            self.assertEqual(len(engine_items), 4)
            self.assertTrue(all(host in u for _, u in engine_items))
            f95 = [u for l, u in found if "f95zone" in l]
            self.assertEqual(len(f95), 1)
            self.assertIn("site%3Af95zone.to+Summer+Witch+save", f95[0])
        self.assertIn("safe=off", saves.browser_searches("x", engine="Google")[0][1])
        self.assertIn("doujin-savedata.blog.jp: RJ01671334", [l for l, _ in found])
        covers.NSFW = False
        self.assertIn("safe=active", saves.browser_searches("x", engine="Google")[0][1])
        self.assertEqual(len(saves.browser_searches("x", "X")[:saves.browser_searches("x", "X").index(("", ""))]), 1)

    def test_console_and_unrelated_posts_dropped(self):
        covers.NSFW = False
        result = saves.search({"path": "/g/HK/hk.exe", "name": "Hollow Knight"})
        titles = [h["title"] for h in result["hits"]]
        self.assertIn("PC – Hollow Knight", titles)
        self.assertNotIn("Hollow Knight 100% Completed PS4 Save", titles)
        self.assertNotIn("Lego Batman 3", titles)

    def test_errors_reported_not_raised(self):
        def boom(*a, **k):
            raise OSError("offline")
        covers._json = boom
        covers.NSFW = False
        result = saves.search({"path": "/g/HK/hk.exe", "name": "Hollow Knight"})
        self.assertEqual(result["hits"], [])
        self.assertTrue(result["errors"])

    def test_save_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Game"
            (root / "www" / "save").mkdir(parents=True)
            (root / "Save01.rvdata2").write_text("")
            folders = saves.save_folders(root / "Game.exe")
            self.assertEqual(folders[0], root)
            self.assertIn(root / "www" / "save", folders)


if __name__ == "__main__":
    unittest.main()
