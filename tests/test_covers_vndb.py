"""VNDB covers with adult sites off: only clearly safe covers are offered."""
import unittest

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_covers as covers


def fake_json(results):
    return lambda *a, **k: {"results": results}


def vn(title, sexual):
    return {"id": "v1", "title": title, "alttitle": None, "image": {"url": "https://x/" + title, "sexual": sexual}}


class VndbSafeCovers(unittest.TestCase):

    def setUp(self):
        self.saved = covers._json, covers.NSFW
        covers._json = fake_json([vn("safe", 0), vn("almost safe", 0.07), vn("suggestive", 0.63), vn("explicit", 0.93)])

    def tearDown(self):
        covers._json, covers.NSFW = self.saved

    def titles(self):
        return [c["title"] if isinstance(c, dict) else c.title for c in covers.vndb_search("x")]

    def test_adult_sites_off(self):
        covers.NSFW = False
        self.assertEqual(self.titles(), ["safe", "almost safe"])

    def test_adult_sites_on_keeps_everything(self):
        covers.NSFW = True
        self.assertEqual(len(self.titles()), 4)


class PageCover(unittest.TestCase):
    """A VNDB page chosen by link follows the adult-sites switch like every other VNDB cover."""

    def test_an_explicit_cover_only_with_adult_sites_on(self):
        from unittest import mock
        answer = {"results": [{"image": {"url": "https://t.vndb.org/x.jpg", "sexual": 2}}]}
        page = {"source": "VNDB", "id": "v1"}
        with mock.patch.object(covers, "_json", return_value=answer):
            with mock.patch.object(covers, "NSFW", False):
                self.assertIsNone(covers.page_cover(page))
            with mock.patch.object(covers, "NSFW", True):
                self.assertEqual(covers.page_cover(page), "https://t.vndb.org/x.jpg")


if __name__ == "__main__":
    unittest.main()
