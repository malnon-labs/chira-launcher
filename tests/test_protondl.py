"""GE-Proton / UMU-Proton download: a local web server stands in for GitHub."""
import hashlib
import http.server
import io
import json
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

from _env import HOME, linux_only  # noqa: F401  (throwaway HOME first)
import chira_protondl as pd


def make_tarball(path, folder="GE-Proton99-1-x86_64", with_proton=True):
    with tarfile.open(path, "w:gz") as t:
        if with_proton:
            data = b"#!/bin/sh\n"
            info = tarfile.TarInfo(f"{folder}/proton")
            info.size = len(data)
            info.mode = 0o755
            t.addfile(info, io.BytesIO(data))
        else:
            info = tarfile.TarInfo(f"{folder}/readme")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class ProtonDownload(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.web = Path(tempfile.mkdtemp(prefix="chira-web-"))
        handler = lambda *a, **k: Handler(*a, directory=str(cls.web), **k)       # noqa: E731
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.target = Path(tempfile.mkdtemp(prefix="chira-compat-"))
        self.saved = (pd.target_dir, dict(pd.KINDS))
        pd.target_dir = lambda: self.target
        self.web_release("GE-Proton99-1-x86_64")

    def tearDown(self):
        pd.target_dir, kinds = self.saved
        pd.KINDS.clear()
        pd.KINDS.update(kinds)

    def web_release(self, stem, digest=None, with_sums=True, prerelease=False, folder=None, with_proton=True):
        tar = self.web / f"{stem}.tar.gz"
        make_tarball(tar, folder or stem, with_proton)
        good = hashlib.sha512(tar.read_bytes()).hexdigest()
        (self.web / f"{stem}.sha512sum").write_text(f"{digest or good}  {stem}.tar.gz\n")
        assets = [{"name": f"{stem}.tar.gz", "size": tar.stat().st_size,
                   "browser_download_url": f"{self.base}/{stem}.tar.gz"}]
        if with_sums:
            assets.append({"name": f"{stem}.sha512sum", "size": 10,
                           "browser_download_url": f"{self.base}/{stem}.sha512sum"})
        (self.web / "releases.json").write_text(json.dumps(
            [{"tag_name": stem, "prerelease": prerelease, "draft": False, "assets": assets}]))
        label, text, _api, pattern = pd.KINDS["ge"]
        pd.KINDS["ge"] = (label, text, f"{self.base}/releases.json", pattern)

    def leftovers(self):
        return sorted(p.name for p in self.target.iterdir())

    @linux_only
    def test_installs_and_checks(self):
        steps = []
        name, new = pd.install("ge", lambda *a: steps.append(a[0]))
        self.assertEqual((name, new), ("GE-Proton99-1-x86_64", True))
        proton = self.target / name / "proton"
        self.assertTrue(proton.is_file() and proton.stat().st_mode & 0o100)       # runnable
        self.assertEqual(self.leftovers(), [name])                                # no temp folder left
        self.assertTrue(any("Downloading" in s for s in steps))
        self.assertEqual(pd.install("ge"), (name, False))                         # second time: already there

    def test_bad_checksum_installs_nothing(self):
        self.web_release("GE-Proton99-2-x86_64", digest="0" * 128)
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            pd.install("ge")
        self.assertEqual(self.leftovers(), [])

    def test_no_checksum_file_is_refused(self):
        self.web_release("GE-Proton99-3-x86_64", with_sums=False)
        with self.assertRaises(RuntimeError):
            pd.install("ge")
        self.assertEqual(self.leftovers(), [])

    def test_archive_without_proton_is_refused(self):
        self.web_release("GE-Proton99-4-x86_64", with_proton=False)
        with self.assertRaisesRegex(RuntimeError, "Proton build"):
            pd.install("ge")
        self.assertEqual(self.leftovers(), [])

    def test_cancel_leaves_nothing(self):
        with self.assertRaisesRegex(RuntimeError, "Cancelled"):
            pd.install("ge", cancelled=lambda: True)
        self.assertEqual(self.leftovers(), [])

    def test_pick_release_skips_prereleases_and_unsummed(self):
        pat = pd.KINDS["umu"][3]
        mk = lambda tag, pre, sums: {"tag_name": tag, "prerelease": pre, "assets": [               # noqa: E731
            {"name": f"{tag}.tar.gz"}] + ([{"name": f"{tag}.sha512sum"}] if sums else [])}
        found = pd.pick_release([mk("UMU-Proton-11-0", True, True), mk("UMU-Proton-10.0-5", False, False),
                                 mk("UMU-Proton-10.0-4", False, True)], pat)
        self.assertEqual(found[0], "UMU-Proton-10.0-4")
        self.assertIsNone(pd.pick_release([], pat))

    def test_parse_sha512(self):
        h = "a" * 128
        self.assertEqual(pd.parse_sha512(f"{h}  x.tar.gz\n", "x.tar.gz"), h)
        self.assertEqual(pd.parse_sha512(f"{h} *x.tar.gz", "x.tar.gz"), h)
        self.assertEqual(pd.parse_sha512(h, "x.tar.gz"), h)
        self.assertIsNone(pd.parse_sha512(f"{h}  other.tar.gz", "x.tar.gz"))
        self.assertIsNone(pd.parse_sha512("not a digest", "x"))


class OldProtons(unittest.TestCase):
    """Settings → Games → Proton versions: the downloaded builds, their size, who uses them, and deleting one."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "compatibilitytools.d"
        for name in ("GE-Proton9-1", "GE-Proton10-2"):
            (self.root / name / "files").mkdir(parents=True)
            (self.root / name / "proton").write_text("#!/bin/sh\n")
            (self.root / name / "files" / "big").write_bytes(b"x" * 1000)
        (self.root / "not-a-proton").mkdir()

    def test_only_folders_with_a_proton_script_are_listed_with_their_size(self):
        found = pd.installed([self.root, self.root.parent / "missing"])
        self.assertEqual([p.name for p in found], ["GE-Proton10-2", "GE-Proton9-1"])
        self.assertGreaterEqual(pd.folder_size(found[0]), 1000)

    def test_which_games_use_a_build(self):
        profiles = {"games": {"/g/a.exe": {"runtime": "GE-Proton9-1"}, "/g/b.exe": {"runtime": "wine"},
                              "/g/c.exe": "broken"},
                    "defaults": {"runtime": "GE-Proton9-1"}}
        self.assertEqual(pd.used_by("GE-Proton9-1", profiles), ["/g/a.exe"])
        self.assertTrue(pd.is_default("GE-Proton9-1", profiles))
        self.assertEqual(pd.used_by("GE-Proton10-2", profiles), [])

    def test_delete_removes_only_a_build_folder_inside_the_roots(self):
        roots = [self.root]
        pd.remove(self.root / "GE-Proton9-1", roots)
        self.assertFalse((self.root / "GE-Proton9-1").exists())
        for bad in (self.root / "not-a-proton", self.root, self.root.parent, self.root / ".." / "x"):
            with self.assertRaises(ValueError):
                pd.remove(bad, roots)
        self.assertTrue((self.root / "not-a-proton").is_dir())

    def test_a_linked_build_loses_only_its_link(self):
        elsewhere = Path(tempfile.mkdtemp()) / "Proton-x"
        elsewhere.mkdir()
        (elsewhere / "proton").write_text("#!/bin/sh\n")
        (self.root / "Proton-x").symlink_to(elsewhere)
        pd.remove(self.root / "Proton-x", [self.root])
        self.assertFalse((self.root / "Proton-x").exists())
        self.assertTrue((elsewhere / "proton").exists())


if __name__ == "__main__":
    unittest.main()
