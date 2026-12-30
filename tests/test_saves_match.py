"""The posts of save sites that are really about the game searched for."""
import unittest
import urllib.error
from unittest import mock

import _env  # noqa: F401
import chira_saves as saves


class Relevant(unittest.TestCase):

    def test_another_games_saves_are_not_offered(self):
        for title, name in (("PC – The Wolf Among Us", "Among Us"), ("Save for Injustice: Gods Among Us", "Among Us"), ("PC – Vivisector: Beast Inside", "INSIDE"),
                            ("PC – Nights of Azure 2: Bride of the New Moon", "To the Moon")):
            self.assertFalse(saves.relevant({"title": title}, name), title)

    def test_the_games_own_are(self):
        for title, name in (("PC – Limbo", "LIMBO"), ("Slay the Spire 100% Completed Save", "SlayTheSpire"),
                            ("PC – LISA: The Painful", "LISA The Painful"), ("PC – FTL: Faster Than Light", "FTL"),
                            ("Batman Arkham City Save Game", "Batman: Arkham City - Game of the Year Edition"),
                            ("The Witcher 3 Wild Hunt Save Game", "The Witcher 3: Wild Hunt - Complete Edition"),
                            ("PC – Marvel’s Spider-Man", "Spider-Man"), ("Sid Meier's Civilization VI", "Civilization VI"),
                            ("Tom Clancy's The Division", "The Division"), ("The Elder Scrolls V Skyrim", "Skyrim"),
                            ("Kite Studio – Moonlit Shrine", "Moonlit Shrine")):
            self.assertTrue(saves.relevant({"title": title}, name), title)

    def test_an_odd_title_takes_no_time(self):
        import time
        start = time.perf_counter()
        for odd in (" " * 5000, "-" * 5000, "- " * 2500, "'s " * 1500):
            saves.closeness("PC" + odd + "x", "Moonlit Shrine")
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_the_exact_game_comes_before_its_sequel(self):
        titles = ["PC – Half-Life: Alyx", "PC – Half-Life 2", "PC – Half-Life"]
        self.assertEqual(sorted(titles, key=lambda t: saves.closeness(t, "Half-Life"))[0], "PC – Half-Life")


class Patience(unittest.TestCase):

    def test_only_the_site_that_did_not_answer_is_asked_again(self):
        asked = []

        def site(label, _url, text):
            asked.append(label)
            if label == "SaveGame.Pro" and asked.count(label) < 3:
                raise TimeoutError("timed out")
            return [{"site": label, "title": text, "url": "u", "date": ""}] if label == "SaveGame.Pro" else []
        with mock.patch.object(saves, "_wordpress", site), mock.patch.object(saves, "GAP", 0):
            found = saves.patient_search({"path": "/g/x.exe", "name": "Moonlit Shrine"}, "Moonlit Shrine", waits=(0, 0, 0))
        self.assertEqual(len(found["hits"]), 1)
        self.assertEqual((asked.count("SaveGame.Pro"), asked.count("Saves for Games")), (3, 1))

    def test_a_refusal_is_still_told_after_the_others_were_asked_again(self):
        asked = []

        def site(label, _url, text):
            asked.append(label)
            if label == "SaveGame.Pro":
                raise urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
            if asked.count(label) < 2:
                raise TimeoutError("timed out")
            return []
        with mock.patch.object(saves, "_wordpress", site), mock.patch.object(saves, "GAP", 0):
            found = saves.patient_search({"path": "/g/x.exe", "name": "Moonlit Shrine"}, "Moonlit Shrine", waits=(0, 0, 0))
        self.assertEqual([e.split(":")[0] for e in found["errors"]], ["SaveGame.Pro"])

    def test_nothing_is_asked_once_the_window_is_closed(self):
        asked = []
        with mock.patch.object(saves, "_wordpress", lambda *a: asked.append(a) or []), mock.patch.object(saves, "GAP", 0):
            saves.search({"path": "/g/x.exe", "name": "Moonlit Shrine"}, "Moonlit Shrine", is_open=lambda: not asked)
        self.assertEqual(len(asked), 1)

    def test_a_dead_site_is_waited_for_once_in_a_run(self):
        waited = []

        def site(label, _url, _text):
            if label == "SaveGame.Pro":
                raise TimeoutError("timed out")
            return []
        given_up, entry = set(), {"path": "/g/x.exe", "name": "Moonlit Shrine"}
        with mock.patch.object(saves, "_wordpress", site), mock.patch.object(saves, "GAP", 0):
            for _game in range(2):
                found = saves.patient_search(entry, "Moonlit Shrine", waited.append, waits=(0, 0), given_up=given_up)
                self.assertTrue(found["errors"])
        self.assertEqual(sum("trying again" in text for text in waited), 2)

    def test_an_answer_that_takes_too_long_may_come_later(self):
        self.assertTrue(saves.passing(saves.covers.TooSlow("the answer takes too long")))

    def test_a_refusal_is_final_and_a_busy_site_is_not(self):
        for code, again in ((403, False), (404, False), (429, True), (503, True)):
            self.assertEqual(saves.passing(urllib.error.HTTPError("u", code, "x", {}, None)), again)


if __name__ == "__main__":
    unittest.main()
