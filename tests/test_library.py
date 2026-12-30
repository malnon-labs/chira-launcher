import json
import os
import tempfile
import unittest
from pathlib import Path

from _env import HOME  # noqa: F401  (sets HOME first)
import chira_library as lib
import chira_engines as engines


class Names(unittest.TestCase):

    def test_skip_exe_words(self):
        self.assertTrue(lib.skip_exe("Setup.exe"))
        self.assertTrue(lib.skip_exe("unins000.exe"))
        self.assertTrue(lib.skip_exe("UnityCrashHandler64.exe"))
        self.assertTrue(lib.skip_exe("python.exe"))
        self.assertTrue(lib.skip_exe("vc_redist.x64.exe"))
        self.assertTrue(lib.skip_exe("mtool_helper.exe"))
        self.assertFalse(lib.skip_exe("Setupper.exe"))
        self.assertFalse(lib.skip_exe("Pythonista.exe"))
        self.assertFalse(lib.skip_exe("ToolKing.exe"))

    def test_clean_name_keeps_real_words(self):
        self.assertEqual(lib.clean_name("Eng Kingdom"), "Eng Kingdom")
        self.assertEqual(lib.clean_name("Demo Disc"), "Demo Disc")
        self.assertEqual(lib.clean_name("NieR Replicant ver.1.22474487139"), "NieR Replicant")
        self.assertEqual(lib.clean_name("Some_Game-EN-Uncen"), "Some Game")
        self.assertEqual(lib.clean_name("[Ryuugames] Cool Game (EN) v1.0.3"), "Cool Game")
        self.assertEqual(lib.clean_name("Game Name Demo"), "Game Name")


    def test_generic_exe_named_after_its_folder(self):
        group = Path("/g/yumenikki")
        self.assertEqual(lib.display_name(group / "RPG_RT.exe", group), "yumenikki")      # exe in the top folder
        self.assertEqual(lib.display_name(Path("/g/spelunky_1_1/Spelunky.exe"), Path("/g/spelunky_1_1")),
                         "Spelunky")                                                    # a real name stays
        self.assertEqual(lib.display_name(Path("/g/Valheim/Valheim/valheim.exe"), Path("/g/Valheim")), "Valheim")

class CoverNames(unittest.TestCase):
    """Search names for covers: the game's own title first, release junk cleaned off."""

    def test_builds_and_editions_are_cleaned(self):
        for text, name in (("RimWorld1-5-4104Win64", "RimWorld"), ("our-life-1.5-pc", "our-life"), ("Deus Ex GOTY", "Deus Ex"),
                           ("The Witcher 3 Wild Hunt GOTY Edition", "The Witcher 3 Wild Hunt"), ("Area51", "Area51"),
                           ("Left4Dead2", "Left4Dead2"), ("Get Out of My PC", "Get Out of My PC"), ("Some Game v1.0 PC", "Some Game"), ("My PC Building Game", "My PC Building Game"), ("9-1-1", "9-1-1")):
            self.assertEqual(lib.clean_name(text), name)

    def test_more_release_junk_is_cleaned(self):
        self.assertEqual(lib.clean_name("星空喫茶（ver1.00） sh hj"), "星空喫茶")
        self.assertEqual(lib.clean_name("lanternwalk- -windows-x64"), "lanternwalk")
        self.assertEqual(lib.clean_name("GCP dlsite trial"), "GCP")
        self.assertEqual(lib.clean_name("Complicated Kitsune and Paper Cranes-1.4"),
                         "Complicated Kitsune and Paper Cranes")
        self.assertEqual(lib.clean_name("ほしぞらきっさ 体験版"), "ほしぞらきっさ")
        self.assertEqual(lib.clean_name("Sunset Arcade: Demo Version"), "Sunset Arcade")
        self.assertEqual(lib.clean_name("Eng Kingdom"), "Eng Kingdom")              # real words stay

    def test_titles_from_the_game_files(self):
        root = Path(tempfile.mkdtemp())
        mz = root / "mz"
        (mz / "data").mkdir(parents=True)
        (mz / "data" / "System.json").write_text(json.dumps({"gameTitle": "ほしぞら！喫茶店"}), encoding="utf-8")
        self.assertEqual(lib.game_titles(mz / "Game.exe"), ["ほしぞら！喫茶店"])
        ace = root / "ace"
        ace.mkdir()
        (ace / "Game.ini").write_bytes("[Game]\r\nTitle=図書館の秘密\r\n".encode("cp932"))
        self.assertEqual(lib.game_titles(ace / "Game.exe"), ["図書館の秘密"])
        unity = root / "unity"
        (unity / "Wool_Data").mkdir(parents=True)
        (unity / "Wool_Data" / "app.info").write_text("Studio\nWool you love me")
        self.assertEqual(lib.game_titles(unity / "Wool.exe"), ["Wool you love me"])
        renpy = root / "renpy"
        (renpy / "game").mkdir(parents=True)
        (renpy / "game" / "options.rpy").write_text('define config.name = _("Spring Breeze")\n')
        self.assertEqual(lib.game_titles(renpy / "SummerWitch.exe"), ["Spring Breeze"])
        generic = root / "generic"
        (generic / "data").mkdir(parents=True)
        (generic / "data" / "System.json").write_text(json.dumps({"gameTitle": "Project1"}))
        self.assertEqual(lib.game_titles(generic / "Game.exe"), [])

    def test_cover_queries_put_the_game_title_first(self):
        root = Path(tempfile.mkdtemp()) / "HoshizoraKissa"
        (root / "www" / "data").mkdir(parents=True)
        (root / "www" / "data" / "System.json").write_text(json.dumps({"gameTitle": "ほしぞら！喫茶店"}))
        entry = {"path": str(root / "Game.exe"), "name": "HoshizoraKissa"}
        q = lib.cover_queries(entry)
        self.assertEqual(q[0], "ほしぞら！喫茶店")
        self.assertIn("Hoshizora Kissa", q)


class NameSources(unittest.TestCase):

    def test_every_name_with_where_it_came_from(self):
        root = Path(tempfile.mkdtemp()) / "[Kimochi] HoshizoraKissa_Ver1.03"
        (root / "www" / "data").mkdir(parents=True)
        (root / "www" / "data" / "System.json").write_text(json.dumps({"gameTitle": "ほしぞら！喫茶店"}))
        names = lib.name_sources({"path": str(root / "Game.exe"), "name": "HoshizoraKissa"})
        self.assertEqual(names[0], ("Game files", "ほしぞら！喫茶店"))
        self.assertIn(("Library name", "HoshizoraKissa"), names)
        self.assertIn(("Folder, words split", "Hoshizora Kissa"), names)
        self.assertIn(("Folder, as it is", "[Kimochi] HoshizoraKissa_Ver1.03"), names)
        self.assertNotIn("Game", [n for _, n in names])                 # the exe's generic name is left out


class PageLinks(unittest.TestCase):

    def test_store_links_become_pages(self):
        import chira_covers as covers
        self.assertEqual(covers.page_from_link("https://store.steampowered.com/app/892970/Valheim/")["id"], "892970")
        self.assertEqual(covers.page_from_link("vndb.org/v17")["id"], "v17")
        dl = covers.page_from_link("https://www.dlsite.com/maniax/work/=/product_id/RJ100005.html")
        self.assertEqual((dl["source"], dl["id"]), ("DLsite", "RJ100005"))
        web = covers.page_from_link("https://example.org/games/some-game")
        self.assertEqual((web["source"], web["link"]), ("Web page", "https://example.org/games/some-game"))
        self.assertIsNone(covers.page_from_link(""))
        self.assertIsNone(covers.page_from_link("not a link"))

    def test_a_squashed_exe_name_takes_the_top_folders_spelling(self):
        import chira_library as lib
        root = Path(tempfile.mkdtemp())
        for top, exe in (("Hero Core", "herocore gm5.exe"), ("Castle of Elite", "castle gm7.exe"),
                         ("Iji", "iji.exe"), ("Summer Pack", "Moonlit Shrine.exe")):
            (root / top).mkdir()
            path = root / top / exe
            want = {"Summer Pack": "Moonlit Shrine"}.get(top, top)
            self.assertEqual(lib.display_name(path, root / top), want)

    def test_find_about_tries_the_chosen_page_then_the_cover_page_then_a_search(self):
        import chira_covers as covers
        import chira_library as lib
        asked = []

        def about_from(page, rj=None):
            asked.append(page["source"])
            return {"source": page["source"], "text": "", "shots": []} if page["source"] == "Steam" \
                else {"source": page["source"], "text": "From the cover page", "shots": []}
        real = covers.about_from, covers.about, covers.confident, covers.NSFW
        covers.about_from, covers.NSFW = about_from, True
        covers.about = lambda found, path: {"source": "VNDB", "text": "Searched", "shots": []}
        covers.confident = lambda path, queries, near=None: []
        try:
            entry = {"path": "/g/Game/Game.exe", "name": "Game",
                     "about_page": {"source": "Steam", "id": "1"},
                     "cover_page": {"source": "Ryuugames", "id": 2, "link": "https://r/x/"}}
            info, images = lib.find_about(entry)
            self.assertEqual((asked, info["text"], images), (["Steam", "Ryuugames"], "From the cover page", []))
            asked.clear()
            info, _ = lib.find_about(entry, use_cover_page=False)          # chosen page empty → search
            self.assertEqual((asked, info["text"]), (["Steam"], "Searched"))
        finally:
            covers.about_from, covers.about, covers.confident, covers.NSFW = real

    def test_dlsite_gives_its_whole_description(self):
        import chira_covers as covers
        page = ('<meta property="og:description" content="Short preview only">'
                '<div class="c-productContent"><h3><span>Catch the fox!</span></h3>'
                '<div class="c-productContent__text">◇About◇<br />\nLine one<br />\n<br />\n'
                'https://ci-en.dlsite.com/creator/1</div>'
                '<div class="c-productContent__imageList"><img src="//img.dlsite.jp/modpub/images2/parts/'
                'RJ01001000/RJ01000004/a.jpg"></div>'
                '<div class="c-productContent__text">Score check after each game!</div></div>')
        real_get, real_samples = covers._get, covers.dlsite_samples
        covers._get = lambda url, headers=None: page.encode()
        covers.dlsite_samples = lambda rj: []
        try:
            info = covers.about_dlsite({"id": "RJ01000004"})
        finally:
            covers._get, covers.dlsite_samples = real_get, real_samples
        for part in ("Catch the fox!", "◇About◇", "Line one", "ci-en.dlsite.com", "Score check"):
            self.assertIn(part, info["text"])
        self.assertNotIn("Short preview", info["text"])
        self.assertNotIn("class=", info["text"])
        self.assertEqual(info["shots"], ["https://img.dlsite.jp/modpub/images2/parts/RJ01001000/RJ01000004/a.jpg"])

    def test_the_page_a_cover_came_from(self):
        import chira_covers as covers
        self.assertEqual(covers.page_link({"source": "Steam", "id": "892970"}),
                         "https://store.steampowered.com/app/892970/")
        self.assertEqual(covers.page_link({"source": "Ryuugames", "id": 5, "link": "https://r/x/"}), "https://r/x/")
        self.assertIsNone(covers.page_of({"source": "Web (Bing)", "title": "a picture", "url": "https://i/x.jpg"}))
        self.assertEqual(covers.page_of({"source": "DLsite", "id": "RJ01", "title": "T"})["link"],
                         "https://www.dlsite.com/maniax/work/=/product_id/RJ01.html")


class NearTitles(unittest.TestCase):

    def test_near_score(self):
        import chira_covers as covers
        self.assertGreater(covers.near_score("Neighbor's Club Secret Activities",
                                             "Nieghbor's Club Secret Activities"), 0)   # a typo
        self.assertGreater(covers.near_score("Golden Cat Princess Remastered", "Golden Cat Princess"), 0)
        self.assertEqual(covers.near_score("Golden Cat Princess", "Golden Cat Princess"), 0)  # exact: not "near"
        self.assertEqual(covers.near_score("Spring Breeze", "Winter Witch Saga"), 0)
        self.assertEqual(covers.near_score("Gal", "Gals"), 0)                            # too short to trust
        self.assertGreater(covers.near_score("Sunset Arcade ~A Long Summer~", "Sunset Arcade"), 0)
        self.assertGreater(covers.near_score("ほしぞらきっさ～なつのよる～", "ほしぞらきっさ"), 0)


class Scan(unittest.TestCase):

    def test_symlinked_folders_and_loops(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            real = tmp / "real" / "GameA"
            real.mkdir(parents=True)
            (real / "GameA.exe").write_bytes(b"MZ" * 100)
            lib_dir = tmp / "lib"
            lib_dir.mkdir()
            (lib_dir / "GameA_link").symlink_to(real)
            (lib_dir / "loop").symlink_to(lib_dir)
            found = lib.scan_folder(lib_dir)
            self.assertEqual([d.name for d, _ in found], ["GameA_link"])


class Storage(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        lib.UNREADABLE.clear()
        lib.RECOVERED.clear()
        lib._backed_up.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_wrong_type_not_overwritten(self):
        f = self.dir / "library.json"
        f.write_text("[1, 2]")
        self.assertEqual(lib.load_json(f, {}, expect=dict), {})
        self.assertFalse(lib.save_json(f, {"games": {}}))
        self.assertEqual(f.read_text(), "[1, 2]")

    def test_bak_survives_a_wipe(self):
        f = self.dir / "library.json"
        big = {"games": {f"/g/{n}.exe": {"name": "x" * 50} for n in range(100)}}
        lib.save_json(f, big)            # run 1, first save: no old file
        lib._backed_up.clear()           # run 2
        lib.save_json(f, {"games": {}})  # an accidental wipe
        lib._backed_up.clear()           # run 3
        lib.save_json(f, {"games": {}})
        bak = json.loads((self.dir / "library.json.bak").read_text())
        self.assertEqual(len(bak["games"]), 100)
        self.assertTrue(list((self.dir / "backups").glob("library.*.json")))

    def test_no_temp_files_left(self):
        f = self.dir / "x.json"
        lib.atomic_write(f, "{}")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["x.json"])

    def test_save_error_reported(self):
        seen = []
        lib.ON_SAVE_ERROR = lambda p, e: seen.append(p)
        try:
            ro = self.dir / "ro"
            ro.mkdir()
            ro.chmod(0o500)
            if os.access(ro, os.W_OK):          # running as root: can't test
                self.skipTest("directory is writable anyway")
            self.assertFalse(lib.save_json(ro / "sub" / "a.json", {}))
            self.assertTrue(seen)
        finally:
            lib.ON_SAVE_ERROR = None
            (self.dir / "ro").chmod(0o700)


class LibraryClass(unittest.TestCase):

    def setUp(self):
        lib.UNREADABLE.clear()
        lib._backed_up.clear()
        lib.LIBRARY_FILE.unlink(missing_ok=True)

    def test_removed_persists_and_relink_moves_cover(self):
        OLD, NEW = str(Path("/g/old/Game.exe")), str(Path("/g/new/Game.exe"))
        L = lib.Library()
        L.add(OLD, save=False)
        L.games[OLD].update(rating=5, notes="good")
        cover = lib.cover_path(OLD)
        cover.parent.mkdir(parents=True, exist_ok=True)
        cover.write_bytes(b"img")
        L.relink(OLD, NEW)
        self.assertEqual(L.games[NEW]["rating"], 5)
        self.assertTrue(lib.cover_path(NEW).is_file())
        L.remove(NEW)
        again = lib.Library()
        self.assertIn(NEW, again.removed)
        self.assertNotIn(NEW, again.games)

    def test_bad_entries_repaired(self):
        lib.LIBRARY_FILE.parent.mkdir(parents=True, exist_ok=True)
        lib.LIBRARY_FILE.write_text(json.dumps({"games": {"/g/A.exe": {"rating": 3}, "/g/B.exe": "junk"}}))
        L = lib.Library()
        self.assertEqual(L.games["/g/A.exe"]["name"], "A")
        self.assertEqual(L.games["/g/A.exe"]["path"], "/g/A.exe")
        self.assertNotIn("/g/B.exe", L.games)


class Engines(unittest.TestCase):

    def test_wwise_pck_is_not_godot(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            exe = tmp / "Thing.exe"
            exe.write_bytes(b"MZ" + b"\0" * 2000)
            (tmp / "sounds.pck").write_bytes(b"AKPK" + b"\0" * 100)
            self.assertNotEqual(engines.detect(exe)["engine"], "Godot")
            (tmp / "Thing.pck").write_bytes(b"GDPC" + b"\0" * 100)
            self.assertEqual(engines.detect(exe)["engine"], "Godot")

    def test_unity_vr_simulator_found_in_il2cpp_and_mono(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            exe = tmp / "Game.exe"
            exe.write_bytes(b"MZ" + b"\0" * 2000)
            (tmp / "UnityPlayer.dll").write_bytes(b"MZ")
            meta = tmp / "Game_Data" / "il2cpp_data" / "Metadata"
            meta.mkdir(parents=True)
            (meta / "global-metadata.dat").write_bytes(b"\0" * 100 + b"XRInteractionManager")
            self.assertNotIn(engines.VR_SIMULATOR, engines.detect(exe)["notes"])
            # the name across a read-chunk border is still found
            (meta / "global-metadata.dat").write_bytes(b"x" * ((8 << 20) - 5) + b"XRDeviceSimulator" + b"\0" * 10)
            self.assertIn(engines.VR_SIMULATOR, engines.detect(exe)["notes"])
            (meta / "global-metadata.dat").unlink()
            managed = tmp / "Game_Data" / "Managed"
            managed.mkdir()
            (managed / "Unity.XR.Interaction.Toolkit.dll").write_bytes(b"MZ..XRDeviceSimulator..")
            info = engines.detect(exe)
            self.assertIn(engines.VR_SIMULATOR, info["notes"])
            self.assertIn("VR simulator", engines.label(info))

    def test_vr_simulator_in_renamed_or_nested_unity_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            renamed = tmp / "a"                                   # Data/ instead of <exe>_Data/
            (renamed / "Data" / "Managed").mkdir(parents=True)
            (renamed / "UnityPlayer.dll").write_bytes(b"MZ")
            (renamed / "Data" / "Managed" / "Unity.XR.Interaction.Toolkit.dll").write_bytes(b"XRDeviceSimulator")
            (renamed / "Game.exe").write_bytes(b"MZ" + b"\0" * 200)
            self.assertIn(engines.VR_SIMULATOR, engines.detect(renamed / "Game.exe")["notes"])
            nested = tmp / "b"                                    # GameStart.exe + Game_Data/<the Unity game>
            inner = nested / "Game_Data"
            (inner / "Real_Data" / "Managed").mkdir(parents=True)
            (inner / "UnityPlayer.dll").write_bytes(b"MZ")
            (inner / "Real_Data" / "Managed" / "Unity.XR.Interaction.Toolkit.dll").write_bytes(b"XRDeviceSimulator")
            (nested / "GameStart.exe").write_bytes(b"MZ" + b"\0" * 200)
            info = engines.detect(nested / "GameStart.exe")
            self.assertTrue(info["engine"].startswith("Unity"))
            self.assertIn(engines.VR_SIMULATOR, info["notes"])


if __name__ == "__main__":
    unittest.main()


class Status(unittest.TestCase):

    def test_status_defaults_follow_play(self):
        self.assertEqual(lib.status_of({}), "not_started")
        self.assertEqual(lib.status_of({"play_count": 1}), "playing")
        self.assertEqual(lib.status_of({"last_played": 5}), "playing")

    def test_status_set_by_hand_wins(self):
        self.assertEqual(lib.status_of({"play_count": 3, "status": "dropped"}), "dropped")
        self.assertEqual(lib.status_of({"play_count": 3, "status": "not_started"}), "not_started")
        self.assertEqual(lib.status_of({"status": "bogus"}), "not_started")
