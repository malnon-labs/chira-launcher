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
