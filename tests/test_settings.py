import json
import os
import tempfile
import unittest
from pathlib import Path

from _env import HOME, linux_only  # noqa: F401  (sets HOME first)
import chira_settings as settings
from chira_settings import P
import chira_library as lib


class SettingsFile(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "settings.json"
        self.saved = dict(P.data)

    def tearDown(self):
        P.data = self.saved
        self.tmp.cleanup()

    def test_defaults_have_nothing_personal(self):
        s = settings.Settings().load(self.file)
        self.assertEqual(s.data["games_dirs"], [])
        for key in ("shared_prefix", "prefix_dir", "unity_tools_dir"):
            self.assertTrue(s.data[key].startswith(str(settings.DATA_DIR)), key)
        self.assertIsNone(s.openvr_runtime)
        self.assertIsNone(s.openxr_runtime_json)
        self.assertFalse(s.data["setup_done"])

    def test_bad_values_ignored_and_round_trip(self):
        self.file.write_text(json.dumps({"games_dirs": "not a list", "shared_prefix": 5, "setup_done": True,
                                         "unknown": 1}))
        s = settings.Settings().load(self.file)
        self.assertEqual(s.data["games_dirs"], [])
        self.assertEqual(s.data["shared_prefix"], settings.DEFAULTS["shared_prefix"])
        self.assertTrue(s.data["setup_done"])
        s.set(games_dirs=["/g"])
        s.save(self.file)
        self.assertEqual(settings.Settings().load(self.file).data["games_dirs"], ["/g"])
        with self.assertRaises(KeyError):
            s.set(nope=1)

    def test_a_damaged_file_comes_back_from_its_copy(self):
        s = settings.Settings().load(self.file)
        s.set(games_dirs=["/my/games"])
        s.save(self.file)
        text = self.file.read_text()
        for broken in (text[:len(text) // 2], "", "[]"):
            self.file.write_text(broken)
            s = settings.Settings().load(self.file)
            self.assertEqual(s.data["games_dirs"], ["/my/games"], broken)
            self.assertEqual(s.recovered, {str(self.file)})

    def test_a_damaged_file_without_a_copy_is_not_overwritten(self):
        self.file.write_text('{"games_dirs": ["/my')
        s = settings.Settings().load(self.file)
        self.assertEqual(s.unreadable, {str(self.file)})
        self.assertFalse(s.save(self.file))
        self.assertEqual(self.file.read_text(), '{"games_dirs": ["/my')

    def test_a_copy_that_cannot_be_written_does_not_fail_the_save(self):
        from unittest import mock
        s = settings.Settings().load(self.file)
        s.set(games_dirs=["/g"])
        real = settings._write

        def locked(path, text):
            if path.name.endswith(".bak"):
                raise PermissionError(13, "in use")
            real(path, text)
        with mock.patch.object(settings, "_write", locked):
            self.assertTrue(s.save(self.file))
        self.assertEqual(json.loads(self.file.read_text())["games_dirs"], ["/g"])

    def test_settings_of_an_older_version_get_their_copy_at_the_start(self):
        self.file.write_text('{"games_dirs": ["/g"]}')
        settings.Settings().load(self.file)
        self.assertEqual(json.loads((Path(self.tmp.name) / "settings.json.bak").read_text()), {"games_dirs": ["/g"]})

    def test_a_file_windows_holds_for_a_moment_is_tried_again(self):
        from unittest import mock
        target, new = Path(self.tmp.name) / "a", Path(self.tmp.name) / "b"
        new.write_text("new")
        real, calls = os.replace, []

        def busy(a, b):
            calls.append(a)
            if len(calls) < 3:
                raise PermissionError(13, "in use")
            real(a, b)
        with mock.patch.object(settings.os, "replace", busy), mock.patch.object(settings, "WINDOWS", True), \
                mock.patch.object(settings.time, "sleep"):
            settings.replace_file(new, target)
        self.assertEqual(target.read_text(), "new")
        with mock.patch.object(settings.os, "replace", side_effect=PermissionError(13, "no")) as tried, \
                mock.patch.object(settings, "WINDOWS", False), self.assertRaises(PermissionError):
            settings.replace_file(target, new)
        self.assertEqual(tried.call_count, 1)

    @linux_only
    def test_optional_runtimes_only_when_present(self):
        rt = Path(self.tmp.name) / "xrizer"
        rt.mkdir()
        js = Path(self.tmp.name) / "runtime.json"
        js.write_text("{}")
        P.set(openvr_runtime=str(rt), openxr_runtime_json=str(js))
        import chira_common as common
        self.assertEqual([k for k, _ in common.vr_modes()],
                         ["off", "session", "xrizer", "openxr", "openxr_oculus"])
        P.set(openvr_runtime=str(rt) + "-missing", openxr_runtime_json="")
        self.assertEqual([k for k, _ in common.vr_modes()], ["off", "session"])

    def test_library_groups_follow_games_dirs(self):
        root = Path(self.tmp.name) / "Games"
        (root / "nov7" / "Game").mkdir(parents=True)
        P.set(games_dirs=[str(root)])
        self.assertEqual(lib.group_of(root / "nov7" / "Game" / "g.exe"), "nov7")
        self.assertEqual(lib.group_of(root / "g.exe"), "Games")
        self.assertEqual(lib.group_path("nov7"), root / "nov7")
        self.assertEqual(lib.group_of("/elsewhere/Studio/Game/g.exe"), "Studio")


class FolderMove(unittest.TestCase):
    """The folders of an older app id move to the current one once (fake ids, inside the test HOME)."""

    def make_old(self, old_id):
        old = settings.app_dirs(old_id)
        for d in old.values():
            d.mkdir(parents=True)
        prefix = old["data"] / "prefixes" / "shared"
        (old["config"] / "settings-v2.json").write_text(json.dumps({"shared_prefix": str(prefix)}))
        (old["config"] / "launcher.lock").write_text("999999999\nhost\n")      # stale: no such pid
        (old["data"] / "covers").mkdir()
        (old["cache"] / "logs").mkdir()
        return old

    def test_moves_everything_and_rewrites_paths(self):
        old = self.make_old("old-a")
        self.assertEqual(settings.migrate_folders(("gone", "old-a"), "new-a"), "old-a")
        new = settings.app_dirs("new-a")
        self.assertFalse(any(d.exists() for d in old.values()))
        self.assertTrue((new["data"] / "covers").is_dir() and (new["cache"] / "logs").is_dir())
        saved = json.loads((new["config"] / "settings-v2.json").read_text())
        self.assertEqual(saved["shared_prefix"], str(new["data"] / "prefixes" / "shared"))
        self.assertFalse((new["config"] / "launcher.lock").exists())
        self.assertIsNone(settings.migrate_folders(("old-a",), "new-a"))          # only once

    def test_new_folder_already_there_wins(self):
        self.make_old("old-b")
        settings.app_dirs("new-b")["config"].mkdir(parents=True)
        self.assertIsNone(settings.migrate_folders(("old-b",), "new-b"))
        self.assertTrue(settings.app_dirs("old-b")["config"].is_dir())

    def test_running_old_launcher_is_left_alone(self):
        old = self.make_old("old-c")
        (old["config"] / "launcher.lock").write_text(f"{os.getppid()}\nhost\n")   # a live process
        self.assertIsNone(settings.migrate_folders(("old-c",), "new-c"))
        self.assertTrue(old["config"].is_dir())
        self.assertFalse(settings.app_dirs("new-c")["config"].exists())


if __name__ == "__main__":
    unittest.main()


class OpencodeRelease(unittest.TestCase):

    def test_newest_stable_release_with_our_download(self):
        import chira_opencode as oc
        asset = [{"name": "opencode-linux-x64.tar.gz"}]
        releases = [{"tag_name": "v1.19.5", "assets": asset},            # what GitHub marks "latest"
                    {"tag_name": "v2.2.7", "assets": asset},
                    {"tag_name": "v2.3.0", "prerelease": True, "assets": asset},
                    {"tag_name": "v2.10.0", "assets": [{"name": "opencode-darwin-arm64.zip"}]},
                    {"tag_name": "process-daemon-v0.5.0", "assets": asset}]
        self.assertEqual(oc.pick_newest(releases, "opencode-linux-x64.tar.gz")["tag_name"], "v2.2.7")
        self.assertIsNone(oc.pick_newest([], "opencode-linux-x64.tar.gz"))
        self.assertGreater(oc.version_tuple("v2.2.7"), oc.version_tuple("1.19.5"))
