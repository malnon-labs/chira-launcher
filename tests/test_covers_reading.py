"""Kana titles are read as romaji so a folder named 'Harukaze' matches DLsite's 'はるかぜ！ -…-'."""
import unittest

from _env import HOME  # noqa: F401  (throwaway HOME first)
import chira_covers as covers


class Reading(unittest.TestCase):
    def same(self, title, folder):
        reading = covers.romaji(title)
        return reading is not None and covers.reading_key(reading) == covers.reading_key(folder)

    def test_matches(self):
        self.assertTrue(self.same("はるかぜ！ -二人の旅人と春の田舎生活-", "Harukaze"))
        self.assertTrue(self.same("ドラゴンバスター", "Doragon Basutaa"))
        self.assertTrue(self.same("きょうと", "Kyoto"))
        self.assertTrue(self.same("しゅうかつ", "Shukatsu"))

    def test_long_marks_with_nothing_before_them(self):
        self.assertEqual(covers.romaji("ーーはる"), "haru")
        self.assertEqual(covers.romaji("ーーー"), "")

    def test_not_matching(self):
        self.assertFalse(self.same("はるかぜ", "Harukane"))

    def test_kanji_has_no_reading(self):
        self.assertIsNone(covers.romaji("漢字ゲーム"))
        self.assertIsNone(covers.romaji("Latin"))


if __name__ == "__main__":
    unittest.main()
