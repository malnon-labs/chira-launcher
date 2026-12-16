"""Library search: other names and typos."""
import unittest

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_search as search

GAMES = [
    {"name": "Lantern Walk", "path": "/g/nov1/Lantern/Game.exe", "engine": "Unity"},
    {"name": "Starry Cafe", "path": "/g/oct2/hk/Game.exe", "name_original": "ほしぞらきっさ",
     "name_romaji": "Hoshizora Kissa", "site_name": "Starry Sky Coffee House"},
    {"name": "Hero Core", "path": "/g/hc/hc.exe", "keywords": ["metroidvania", "shooter"]},
    {"name": "Café Noir", "path": "/g/cn/cn.exe", "name_original": "サクラ"},
]


def found(query, tags=()):
    texts = [search.haystack(g, tags) for g in GAMES]
    return [g["name"] for g, hit in zip(GAMES, search.matches(query, texts)) if hit]


class Search(unittest.TestCase):

    def test_words_in_any_order_from_name_folder_and_engine(self):
        self.assertEqual(found("walk lantern"), ["Lantern Walk"])
        self.assertEqual(found("unity nov1"), ["Lantern Walk"])

    def test_other_names_find_the_game(self):
        for query in ("ほしぞら", "hoshizora kissa", "coffee house"):
            self.assertEqual(found(query), ["Starry Cafe"], query)

    def test_kana_is_found_by_its_romaji_and_by_either_kana(self):
        self.assertEqual(found("sakura"), ["Café Noir"])
        self.assertEqual(found("さくら"), ["Café Noir"])

    def test_accents_and_full_width_letters_do_not_matter(self):
        self.assertEqual(found("cafe noir"), ["Café Noir"])
        self.assertEqual(found("ｈｅｒｏ"), ["Hero Core"])

    def test_a_title_typed_without_its_spaces(self):
        self.assertEqual(found("lanternwalk"), ["Lantern Walk"])

    def test_ai_keywords_are_searched(self):
        self.assertEqual(found("metroidvania"), ["Hero Core"])

    def test_one_typo_is_forgiven_even_while_still_typing(self):
        for query in ("lantrn", "lanetrn", "lantem", "hoshizroa"):
            self.assertTrue(found(query), query)
        self.assertEqual(found("metroidvnaia"), ["Hero Core"])

    def test_typos_are_not_guessed_in_folder_paths(self):
        self.assertEqual(found("exa"), [])
        self.assertEqual(found("gane"), [])                      # every game has a Game.exe or the like
        self.assertEqual(found("untiy"), [])                     # engine names are matched as typed

    def test_typos_are_not_guessed_when_the_word_exists(self):
        self.assertEqual(found("core"), ["Hero Core"])          # not "cafe" or "care"

    def test_short_words_and_nonsense_match_nothing(self):
        self.assertEqual(found("hxr"), [])
        self.assertEqual(found("zzzzzzzz"), [])

    def test_an_empty_query_keeps_everything(self):
        self.assertEqual(len(found("  ")), len(GAMES))


if __name__ == "__main__":
    unittest.main()
