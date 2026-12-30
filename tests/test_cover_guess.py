"""Covers set without asking: the closest near match is used right away, marked as a guess the user can refuse."""
import contextlib
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import _env  # noqa: F401
import chira_covers as covers
import chira_library as lib
import chira_ui_library as ui_library
import test_launcher_gui as gui


def cand(title, url, source="VNDB"):
    return covers._cand(source, title, url, link=f"https://site.invalid/{title}")


@contextlib.contextmanager
def run_in_place():
    """The background fetch without threads or an event loop."""
    class Thread:
        def __init__(self, target, daemon=None):
            self.start = target
    here = SimpleNamespace(post=lambda call: call())
    with mock.patch.object(ui_library, "bridge", lambda: here), \
            mock.patch.object(ui_library, "threading", SimpleNamespace(Thread=Thread)):
        yield


class PickCover(unittest.TestCase):

    def pick(self, found, near=(), rejected=(), broken=()):
        asked = []

        def download(url):
            asked.append(url)
            if url in broken:
                raise OSError("404")
            return b"img:" + url.encode()
        with mock.patch.object(covers, "download", download), mock.patch.object(covers, "note_error"):
            return covers.pick_cover(found, near, rejected), asked

    def test_an_exact_match_is_no_guess(self):
        (data, chosen, guess), asked = self.pick([cand("A", "u1")], [(0.9, cand("B", "u2"))])
        self.assertEqual((data, chosen["url"], guess, asked), (b"img:u1", "u1", False, ["u1"]))

    def test_the_closest_near_match_that_loads_is_a_guess(self):
        near = [(0.8, cand("C", "u3")), (0.95, cand("B", "u2")), (0.87, cand("D", "u4"))]
        (data, chosen, guess), asked = self.pick([], near, broken={"u2"})
        self.assertEqual((chosen["url"], guess, asked), ("u4", True, ["u2", "u4"]))

    def test_refused_images_and_ads_are_never_used(self):
        near = [(0.95, cand("B", "u2")), (0.9, cand("Ad", "https://x/banners/a.png"))]
        (data, chosen, guess), asked = self.pick([cand("A", "u1")], near, rejected={"u1", "u2"})
        self.assertEqual((data, chosen, guess, asked), (None, None, False, []))

    def test_only_a_few_dead_images_are_tried(self):
        near = [(0.9, cand(str(n), f"u{n}")) for n in range(50)]
        _, asked = self.pick([], near, broken={f"u{n}" for n in range(50)})
        self.assertLessEqual(len(asked), 5)


class ShortNames(unittest.TestCase):
    """Names under 4 letters and initials: matches are guesses, never certain."""

    def look(self, query, *titles):
        near = []
        searches = {name: (lambda q, _n=name: []) for name in ("gog_search", "epic_search", "itch_search", "lutris_search", "steam_search")}
        with mock.patch.multiple(covers, NSFW=False, **searches), mock.patch.object(
                covers, "vndb_search", lambda q: [cand(t, t) for t in titles]):
            found = covers.confident("/g/x.exe", [query], near)
        return [c["title"] for c in found], [c["title"] for _s, c in sorted(near, key=lambda n: -n[0])]

    def test_a_very_short_name_is_a_guess(self):
        self.assertEqual(self.look("Ob", "Kira", "Ob", "Oboe"), ([], ["Ob"]))

    def test_initials_find_the_game_but_not_its_extras(self):
        self.assertEqual(self.look("LSG", "LSG: Lost Star Garden - Soundtrack", "LSG: Lost Star Garden", "Lost Star"), ([], ["LSG: Lost Star Garden"]))
        self.assertEqual(self.look("KKWS", "Our Time", "Kind Kind Winter Shrine!", "Kind Kind Winter Shrine 2"), ([], ["Kind Kind Winter Shrine!"]))
        self.assertEqual(self.look("KWS", "KWS: A Fan Story", "Kind Winter Shrine")[1], ["Kind Winter Shrine", "KWS: A Fan Story"])
        self.assertEqual(self.look("Kind", "Kira Is Not Dead"), ([], ["Kira Is Not Dead"]))        # it may be; it is marked
        self.assertEqual(self.look("12", "12"), ([], []))

    def test_short_names_are_searched_with(self):
        with mock.patch.object(lib, "game_titles", lambda exe: []), mock.patch.object(lib, "search_query", lambda e: ["Ob", "x"]):
            self.assertEqual(lib.cover_queries({"path": "/g/x.exe"}), ["Ob"])

    def test_an_image_search_for_a_short_name_wants_it_as_a_word(self):
        images = [cand("oboe players", "u1", "Web (Bing)"), cand("Ob - the game", "u2", "Web (Bing)")]
        with mock.patch.object(covers, "bing_images", lambda q, limit: images):
            self.assertEqual([c["url"] for _s, c in covers.web_guesses(["Ob"])], ["u2"])


class WebGuess(unittest.TestCase):
    """The last resort: an image search, asked only when no site knows the game."""

    def ask(self, queries, images=()):
        asked = []
        with mock.patch.object(covers, "bing_images", lambda q, limit=6: asked.append(q) or list(images)):
            return [c["url"] for _score, c in
                    sorted(covers.web_guesses(queries), key=lambda n: -n[0])], asked

    def test_images_that_name_the_game_come_first_and_no_gifs(self):
        images = [cand("Top 10 games", "u1"), cand("Moonlit Shrine cover art", "u2"), cand("Moonlit Shrine", "u3.gif?w=9"),
                  cand("moonlit-shrine.jpg", "u4")]
        urls, asked = self.ask(["Moonlit Shrine", "Other"], images)
        self.assertEqual((urls, asked), (["u2", "u4", "u1"], ["Moonlit Shrine game"]))

    def test_a_name_that_says_nothing_is_not_searched(self):
        self.assertEqual(self.ask(["Game", "build2", "12"], [cand("x", "u")]), ([], []))
        for name in ("図書館", "Лунный храм", "달빛 신사"):
            self.assertEqual(self.ask(["build2", name], [cand("x", "u"), cand(name, "u2")]), (["u2", "u"], [name + " game"]))

    def test_the_sites_switch_turns_it_off(self):
        covers.OFF.add("Web (Bing)")
        self.addCleanup(covers.OFF.clear)
        self.assertEqual(self.ask(["Moonlit Shrine"], [cand("x", "u")]), ([], []))

    def test_adult_images_only_with_the_switch(self):
        for on, word in ((False, "adlt=strict"), (True, "adlt=off")):
            seen = []
            with mock.patch.object(covers, "NSFW", on), \
                    mock.patch.object(covers, "_get", lambda url: seen.append(url) or b""):
                covers.web_guesses(["Moonlit Shrine"])
            self.assertIn(word, seen[0])


class GuessedCover(unittest.TestCase):

    def setUp(self):
        gui.write_profiles()
        self.w = gui.fresh()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.close)
        self.entry = self.w.library.get(gui.GAME_A)
        self.file = lib.cover_path(self.entry["path"])
        self.file.unlink(missing_ok=True)
        self.addCleanup(self.file.unlink, missing_ok=True)
        self.png = gui.png_bytes_for_test()
        self.guess = {"url": "https://site.invalid/c.png", "title": "Alpha Remastered", "source": "VNDB"}

    def fetch_done(self, data=None, guess=None, page=None):
        path = self.entry["path"]
        self.w.cover_job, self.w.cover_about = True, set()
        self.w.cover_pending = {path: (self.entry, True, False, False)}
        self.w.cover_stats = {"total": 1, "done": 0, "covers": 0, "tagged": 0, "wanted_covers": 1, "wanted_tags": 0}
        self.w.cover_one_done(path, (data, None, None, guess, page, None))
        self.w.cover_job = False

    def test_a_guess_is_set_and_marked(self):
        self.fetch_done(self.png, self.guess)
        self.assertEqual(self.file.read_bytes(), self.png)
        self.assertEqual(self.entry["cover_guess"], self.guess)
        self.assertNotIn("cover_user_set", self.entry)

    def test_an_exact_cover_is_not_marked(self):
        self.fetch_done(self.png)
        self.assertNotIn("cover_guess", self.entry)

    def test_a_removed_or_picked_cover_is_never_replaced(self):
        self.entry["cover_user_set"] = True
        self.fetch_done(self.png, self.guess)
        self.assertFalse(self.file.exists())
        self.assertNotIn("cover_guess", self.entry)

    def test_wrong_cover_drops_the_image_for_good_and_looks_again(self):
        self.fetch_done(self.png, self.guess, {"source": "VNDB", "link": "https://site.invalid/"})
        asked = []
        self.w.auto_covers = lambda entries=None, force=False: asked.append((entries, force))
        self.w.wrong_cover(self.entry)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.entry["cover_rejected"], [self.guess["url"]])
        for key in ("cover_guess", "cover_page", "cover_user_set", "cover_tried"):
            self.assertNotIn(key, self.entry)
        self.assertEqual(asked, [([self.entry], True)])

    def test_a_cover_the_user_picks_or_removes_is_no_guess(self):
        for change in (lambda: self.w.save_cover(self.entry, self.png), lambda: self.w.remove_cover(self.entry)):
            self.entry.pop("cover_user_set", None)
            self.file.unlink(missing_ok=True)
            self.fetch_done(self.png, self.guess)
            change()
            self.assertNotIn("cover_guess", self.entry)

    def test_a_suggestion_from_an_older_version_is_used_at_the_next_start(self):
        self.entry.update(cover_suggestion=dict(self.guess), cover_tried=time.time(), site_tags=["x"], site_name="Alpha")
        del self.w.auto_covers                       # the real one, with the network replaced
        with mock.patch.object(covers, "confident", lambda *a: []), \
                mock.patch.object(covers, "download", lambda url: self.png), run_in_place():
            self.w.auto_covers([self.entry])
        self.assertEqual(self.file.read_bytes(), self.png)
        self.assertEqual(self.entry["cover_guess"], self.guess)
        self.assertNotIn("cover_suggestion", self.entry)

    def fetch(self, near=(), web=(), found=()):
        """A real background fetch of the one game; returns how often the image search was asked."""
        self.entry.update(site_tags=["x"], site_name="Alpha")
        self.w.__dict__.pop("auto_covers", None)
        searched = []

        def confident(path, queries, close=None):
            if close is not None:
                close.extend(near)
            return list(found)
        with mock.patch.object(covers, "confident", confident), \
                mock.patch.object(covers, "web_guesses", lambda q: searched.append(q) or list(web)), \
                mock.patch.object(covers, "download", lambda url: self.png), run_in_place():
            self.w.auto_covers([self.entry], force=True)
        return len(searched)

    def test_the_image_search_is_only_the_last_resort(self):
        web = [(1, covers._cand("Web (Bing)", "Alpha", "https://web.invalid/a.jpg"))]
        self.assertEqual(self.fetch(near=[(0.9, cand("Alpha 2", "u2"))], web=web), 0)
        self.assertEqual(self.entry["cover_guess"]["url"], "u2")
        self.file.unlink()
        self.assertEqual(self.fetch(web=web), 1)
        self.assertEqual(self.entry["cover_guess"]["source"], "Web (Bing)")
        self.assertNotIn("cover_page", self.entry)

    def test_a_refused_web_image_gives_way_to_the_next(self):
        web = [(2, cand("Alpha", "w1", "Web (Bing)")), (1, cand("Alpha", "w2", "Web (Bing)"))]
        self.entry["cover_rejected"] = ["w1"]
        self.fetch(web=web)
        self.assertEqual(self.entry["cover_guess"]["url"], "w2")

    def test_a_cover_the_user_removed_is_not_searched_for(self):
        self.entry["cover_user_set"] = True
        self.assertEqual(self.fetch(web=[(1, cand("Alpha", "w1"))]), 0)
        self.assertFalse(self.file.exists())

    def test_a_removed_cover_with_an_old_suggestion_is_left_alone(self):
        self.entry.update(cover_suggestion=dict(self.guess), cover_user_set=True, cover_tried=time.time(),
                          site_tags=["x"], site_name="Alpha")
        del self.w.auto_covers
        with mock.patch.object(covers, "confident", side_effect=AssertionError("searched")), run_in_place():
            self.w.auto_covers([self.entry])
        self.assertFalse(self.file.exists())

    def test_an_old_suggestion_that_did_not_load_waits_for_the_normal_retry(self):
        self.entry.update(cover_suggestion=dict(self.guess), site_tags=["x"], site_name="Alpha")
        self.fetch_done()
        self.assertEqual(self.entry["cover_suggestion"]["url"], self.guess["url"])
        self.w.__dict__.pop("auto_covers", None)
        with mock.patch.object(covers, "confident", side_effect=AssertionError("searched")), run_in_place():
            self.w.auto_covers([self.entry])                      # not at every start
        self.entry["cover_rejected"] = [self.guess["url"]]
        self.fetch_done()
        self.assertNotIn("cover_suggestion", self.entry)

    def test_an_old_suggestion_from_a_site_that_is_off_is_not_used(self):
        self.entry["cover_suggestion"] = dict(self.guess, source="F95zone")
        with mock.patch.object(covers, "NSFW", False):
            self.fetch()
        self.assertFalse(self.file.exists())

    def test_wrong_cover_during_a_fetch_looks_again_when_it_ends(self):
        for busy in ("pending", "stopping"):
            self.w.cover_cancel.clear()
            self.entry["cover_guess"] = dict(self.guess)
            self.w.cover_job, self.w.cover_later, self.w.cover_pending = True, [], {}
            if busy == "pending":
                self.w.cover_pending = {self.entry["path"]: ()}
            else:
                self.w.cover_cancel.set()
            self.w.wrong_cover(self.entry)
            self.assertEqual(self.w.cover_later, [self.entry["path"]], busy)
        self.w.cover_job, self.w.cover_pending = False, {}

    def test_removing_a_guess_forgets_its_page(self):
        self.fetch_done(self.png, self.guess, {"source": "VNDB", "link": "https://site.invalid/"})
        self.w.remove_cover(self.entry)
        self.assertNotIn("cover_page", self.entry)

    def test_an_error_page_is_no_cover(self):
        with mock.patch.object(covers, "_get", lambda url: b"\n<!DOCTYPE html>" + b"no hotlinks " * 300), \
                mock.patch.object(covers, "note_error"):
            self.assertEqual(covers.pick_cover([cand("A", "https://x.invalid/a.jpg")]), (None, None, False))

    def test_a_start_renames_no_game(self):
        self.entry["name"] = "My old name"
        self.w.migrate_library()
        self.assertEqual(self.entry["name"], "My old name")

    def test_name_rules_leave_a_game_on_a_missing_disk_alone(self):
        gone = self.w.library.add("/not/there/GCP/Game.exe")
        gone["name"] = "Golden Cat Princess"
        self.w.rederive_names()
        self.assertEqual(gone["name"], "Golden Cat Princess")

    def test_the_page_menu_offers_wrong_cover_only_for_a_guess(self):
        from PySide6.QtWidgets import QMenu

        def texts():
            menu = QMenu()
            self.w.build_page_menu(menu)
            return [a.text() for a in menu.actions()]
        self.fetch_done(self.png)
        self.assertFalse([t for t in texts() if t.startswith("Wrong cover")])
        self.file.unlink()
        self.fetch_done(self.png, self.guess)
        self.assertEqual(len([t for t in texts() if t.startswith("Wrong cover")]), 1)

    def test_a_guess_and_the_refused_images_survive_remove_and_add(self):
        self.entry.update(cover_guess=dict(self.guess), cover_rejected=["u9"], rating=3)
        path = self.entry["path"]
        self.w.library.remove(path)
        again = self.w.library.add(path)
        self.assertEqual((again["cover_guess"], again["cover_rejected"]), (self.guess, ["u9"]))

    def test_a_guess_does_not_choose_the_description(self):
        asked = []
        entry = {"path": "/g/Game/Game.exe", "name": "Game", "cover_guess": self.guess,
                 "cover_page": {"source": "VNDB", "id": "v1", "link": "https://site.invalid/"}}
        with mock.patch.object(covers, "about_from", lambda page, rj=None: asked.append(page)), \
                mock.patch.object(covers, "confident", lambda *a: []), \
                mock.patch.object(covers, "about", lambda *a: None):
            lib.find_about(entry)
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
