import io
import json
import os
import tempfile
import unittest
from unittest import mock
import zipfile
from pathlib import Path

from _env import fake_dll, linux_only  # noqa: F401  (sets HOME first)
import chira_launchcore as core


def proton_tree(root, name="GE-Proton11-11-x86_64", version="GE-Proton11-11"):
    d = Path(root) / name
    (d / "files" / "bin").mkdir(parents=True)
    (d / "proton").write_text("#!/bin/sh\n")
    (d / "proton").chmod(0o755)
    (d / "version").write_text(f"1792432585 {version}\n")
    return d


BASE = {"runtime": "GE", "launch_options": "", "gamescope": False, "nvapi_off": False, "jp_locale": False,
        "proton_log": False, "vr_mode": "off", "vr_wow64": True}


class LaunchOptions(unittest.TestCase):

    def test_parse(self):
        env, override, wrapper, args = core.parse_launch_options(
            'WINEDLLOVERRIDES="a=n,b" FOO=~/x gamemoderun %command% -windowed')
        self.assertEqual(env["WINEDLLOVERRIDES"], "a=n,b")
        self.assertEqual(env["FOO"], os.path.expanduser("~/x"))
        self.assertEqual(wrapper, ["gamemoderun"])
        self.assertEqual(args, ["-windowed"])
        self.assertIsNone(override)

    def test_proton_override(self):
        _, override, wrapper, _ = core.parse_launch_options("/opt/p/proton run %command%")
        self.assertEqual(override, Path("/opt/p/proton"))
        self.assertEqual(wrapper, [])

    def test_bad_quotes(self):
        with self.assertRaises(ValueError):
            core.parse_launch_options('FOO="x %command%')

    @linux_only
    def test_template_quoting(self):
        values = {"game": "/g/My Game/Bob's.exe", "dir": "/g/My Game"}
        self.assertEqual(core.expand_template('"{game}" --x={dir}', values),
                         ["/g/My Game/Bob's.exe", "--x=/g/My Game"])
        self.assertEqual(core.expand_template("'{game}'", values), ["/g/My Game/Bob's.exe"])
        self.assertEqual(core.expand_template("{game}", values), ["/g/My Game/Bob's.exe"])

    @linux_only
    def test_windows_path(self):
        self.assertEqual(core.windows_path("/home/u/a b/g.exe"), "Z:\\home\\u\\a b\\g.exe")


class Versions(unittest.TestCase):

    def test_keys(self):
        self.assertEqual(core.version_key("GE-Proton11-11"), (11, "ge", 11))
        self.assertEqual(core.version_key("UMU-Proton-10.0-4"), (10, "umu", 0))
        self.assertEqual(core.version_key("experimental-11.0-20261027b-x86_64"), (11, "valve", 0))
        self.assertEqual(core.version_key("proton-11.0-2e-x86_64"), (11, "valve", 0))
        self.assertIsNone(core.version_key("hotfix-20261007-x86_64"))

    def test_older(self):
        self.assertTrue(core.is_older("UMU-Proton-10.0-4", "GE-Proton11-11"))
        self.assertTrue(core.is_older("GE-Proton11-7", "GE-Proton11-11"))
        self.assertFalse(core.is_older("GE-Proton11-11", "GE-Proton11-7"))
        self.assertFalse(core.is_older("experimental-11.0-x", "GE-Proton11-11"))   # same Wine major
        self.assertFalse(core.is_older(None, "GE-Proton11-11"))

    def test_locale(self):
        self.assertTrue(core.locale_installed("ja_JP.UTF-8", "C\nja_JP.utf8\nen_US.utf8\n"))
        self.assertFalse(core.locale_installed("ja_JP.UTF-8", "C\nja_JP.eucjp\n"))

    def test_bundled_library_path_not_passed_on(self):
        env = {"LD_LIBRARY_PATH": "/tmp/.mount_x/usr/lib/chira/_internal", "HOME": "/h"}
        core.restore_library_path(env, frozen=True)
        self.assertEqual(env, {"HOME": "/h"})
        env = {"LD_LIBRARY_PATH": "/tmp/.mount_x/_internal", "LD_LIBRARY_PATH_ORIG": "/opt/lib"}
        core.restore_library_path(env, frozen=True)
        self.assertEqual(env, {"LD_LIBRARY_PATH": "/opt/lib"})
        env = {"LD_LIBRARY_PATH": "/opt/lib"}
        core.restore_library_path(env, frozen=False)          # run from source: the user's value stays
        self.assertEqual(env, {"LD_LIBRARY_PATH": "/opt/lib"})

    def test_jp_locale_hint(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix="os-release", delete=False) as f:
            f.write('NAME="Linux Mint"\nID=linuxmint\nID_LIKE="ubuntu debian"\n')
        ids = core.os_release_ids(f.name)
        Path(f.name).unlink()
        self.assertEqual(ids, {"linuxmint", "ubuntu", "debian"})
        self.assertIn("locale-gen", core.jp_locale_hint(ids))
        self.assertIn("dnf", core.jp_locale_hint({"fedora"}))
        self.assertEqual(core.install_hint(ids, "winetricks"), "sudo apt install winetricks")
        self.assertEqual(core.install_hint({"fedora"}, "winetricks"), "sudo dnf install winetricks")
        self.assertEqual(core.os_release_ids("/nonexistent/os-release"), set())

    def test_latest_ge(self):
        names = ["GE-Proton11-9-x86_64", "GE-Proton11-11-x86_64", "GE-Proton11-12-x86_64.bak",
                 "GE-Proton11-13-rc1", "UMU-Proton-10.0-4", "GE-Proton9-27"]
        self.assertEqual(core.latest_ge(names), "GE-Proton11-11-x86_64")
        self.assertIsNone(core.latest_ge(["UMU-Proton-10.0-4"]))

    @linux_only
    def test_wineserver_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = proton_tree(tmp)
            ws = str(d.resolve() / "files" / "bin" / "wineserver")
            self.assertEqual(core.wineserver_owner(ws, {"GE": d}), "GE")
            self.assertEqual(core.wineserver_owner("/usr/bin/wineserver64", {"GE": d}), "wine")
            self.assertEqual(core.wineserver_owner("/x/Other/files/bin/wineserver", {"GE": d}), "unknown Proton")


class Prefixes(unittest.TestCase):

    def kw(self):
        return dict(shared=Path("/s/shared"), dedicated=lambda exe: Path("/s/game-prefixes") / Path(exe).stem)

    def test_modes(self):
        self.assertEqual(core.effective_prefix("shared", "/g/a.exe", "", "GE", **self.kw()),
                         (Path("/s/shared"), False))
        self.assertEqual(core.effective_prefix("auto", "/g/a.exe", "", "GE", **self.kw()),
                         (Path("/s/game-prefixes/a"), False))
        self.assertEqual(core.effective_prefix("auto", "/moved/a.exe", "", "GE", auto_prefix="/s/old", **self.kw()),
                         (Path("/s/old"), False))

    def test_overrides(self):
        self.assertEqual(core.effective_prefix("shared", "/g/a.exe", "STEAM_COMPAT_DATA_PATH=/p %command%",
                                               "GE", **self.kw()), (Path("/p"), True))
        # STEAM_COMPAT_DATA_PATH means nothing to System Wine; WINEPREFIX does
        self.assertEqual(core.effective_prefix("shared", "/g/a.exe", "STEAM_COMPAT_DATA_PATH=/p %command%",
                                               "wine", **self.kw()), (Path("/s/shared"), False))
        self.assertEqual(core.effective_prefix("shared", "/g/a.exe", "WINEPREFIX=/w/pfx %command%",
                                               "wine", **self.kw()), (Path("/w"), True))
        self.assertEqual(core.effective_prefix("shared", "/g/a.exe", "WINEPREFIX=/w2 %command%",
                                               "wine", **self.kw()), (Path("/w2"), True))

    def test_wine_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            self.assertEqual(core.wine_dir(tmp / "new"), tmp / "new" / "pfx")
            plain = tmp / "plain"
            (plain / "drive_c").mkdir(parents=True)
            self.assertEqual(core.wine_dir(plain), plain)

    def test_check_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pfx = tmp / "p" / "pfx"
            pfx.mkdir(parents=True)
            (pfx / "system.reg").write_text("")
            msg, suggestion = core.check_prefix_folder(pfx)
            self.assertEqual(suggestion, tmp / "p")
            msg, suggestion = core.check_prefix_folder(tmp / "p" / "pfx" / ".." / "pfx")
            self.assertIsNotNone(msg)
            lutris = tmp / "lutris"
            (lutris / "drive_c").mkdir(parents=True)
            self.assertIsNone(core.check_prefix_folder(lutris)[1])
            self.assertIsNotNone(core.check_prefix_folder(tmp / "missing-drive" / "x"))
            self.assertIsNone(core.check_prefix_folder(tmp / "fresh"))


class BuildLaunch(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.proton = proton_tree(t)
        self.protons = {"GE": self.proton}
        self.game = t / "Game" / "Game.exe"
        self.game.parent.mkdir()
        self.game.write_bytes(b"MZ")
        self.prefix = t / "prefix"
        self.session = {"PATH": "/usr/bin", "XR_RUNTIME_JSON": "/usr/share/openxr/1/openxr_wivrn.json",
                        "QT_QPA_PLATFORM": "xcb", "PROTON_DISABLE_NVAPI": "1", "WINEPREFIX": "/stale"}

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, backend="GE", which=lambda n: f"/usr/bin/{n}", **s):
        settings = {**BASE, **s}
        tool = settings.pop("is_tool", False)
        args = settings.pop("tool_args", ())
        return core.build_launch(self.game, settings, backend, self.protons, self.prefix, self.session,
                                 is_tool=tool, tool_args=args, steam_dir="/steam", openvr_runtime="/xrizer",
                                 openxr_json="/wivrn.json", proton_log_dir="/logs/g", screen_size=(2560, 1440),
                                 which=which)

    def test_the_chosen_prefix_beats_an_inherited_one(self):
        self.session["STEAM_COMPAT_DATA_PATH"] = "/inherited"
        self.assertEqual(self.build()["env"]["STEAM_COMPAT_DATA_PATH"], str(self.prefix))

    def test_a_tool_runs_in_its_own_prefix_not_the_games_launch_option_one(self):
        env = self.build(launch_options="STEAM_COMPAT_DATA_PATH=/game %command%", is_tool=True)["env"]
        self.assertEqual(env["STEAM_COMPAT_DATA_PATH"], str(self.prefix))
        env = self.build(backend="wine", launch_options="WINEPREFIX=/game %command%", is_tool=True)["env"]
        self.assertEqual(env["WINEPREFIX"], str(self.prefix / "pfx"))

    def test_an_empty_pfx_folder_does_not_hide_a_plain_wine_prefix(self):
        import tempfile
        folder = Path(tempfile.mkdtemp())
        (folder / "pfx").mkdir()
        (folder / "drive_c").mkdir()
        self.assertEqual(core.wine_dir(folder), folder)

    def test_proton_basics(self):
        plan = self.build()
        self.assertIsNone(plan["error"])
        self.assertEqual(plan["command"], [str(self.proton / "proton"), "run", str(self.game)])
        env = plan["env"]
        self.assertEqual(env["STEAM_COMPAT_DATA_PATH"], str(self.prefix))
        self.assertNotIn("WINEPREFIX", env)
        self.assertNotIn("PROTON_DISABLE_NVAPI", env)        # session value cleaned
        self.assertEqual(plan["cwd"], str(self.game.parent))

    def test_qt_platform_not_leaked(self):
        env = self.build()["env"]
        if core.ORIGINAL_QT_QPA is None:
            self.assertNotIn("QT_QPA_PLATFORM", env)
        else:
            self.assertEqual(env["QT_QPA_PLATFORM"], core.ORIGINAL_QT_QPA)

    def test_vr_off_blocks_session(self):
        env = self.build(vr_mode="off")["env"]
        self.assertTrue(env["XR_RUNTIME_JSON"].startswith("/nonexistent"))
        self.assertTrue(env["VR_OVERRIDE"].startswith("/nonexistent"))
        self.assertNotIn("PROTON_USE_WOW64", env)

    def test_vr_session_inherits(self):
        env = self.build(vr_mode="session")["env"]
        self.assertEqual(env["XR_RUNTIME_JSON"], "/usr/share/openxr/1/openxr_wivrn.json")
        self.assertNotIn("VR_OVERRIDE", env)

    def test_vr_modes(self):
        env = self.build(vr_mode="xrizer")["env"]
        self.assertEqual(env["VR_OVERRIDE"], "/xrizer")
        self.assertEqual(env["PROTON_USE_WOW64"], "1")
        env = self.build(vr_mode="openxr_oculus", vr_wow64=False)["env"]
        self.assertEqual(env["XR_RUNTIME_JSON"], "/wivrn.json")
        self.assertEqual(env["XR_SPOOF_RUNTIME_NAME"], "Oculus")
        self.assertNotIn("PROTON_USE_WOW64", env)

    def test_launch_options_win(self):
        env = self.build(jp_locale=True, launch_options="LANG=en_US.UTF-8 %command%")["env"]
        self.assertEqual(env["LANG"], "en_US.UTF-8")
        self.assertEqual(env["LC_ALL"], "ja_JP.UTF-8")

    def test_proton_log_from_options(self):
        env = self.build(launch_options="PROTON_LOG=1 %command%")["env"]
        self.assertEqual(env["PROTON_LOG_DIR"], "/logs/g")
        self.assertEqual(env["SteamGameId"], "0")
        env = self.build(proton_log=True)["env"]
        self.assertEqual(env["PROTON_LOG"], "1")
        self.assertNotIn("PROTON_LOG_DIR", self.build()["env"])

    def test_doorstop_override_merged_with_options(self):
        (self.game.parent / "winhttp.dll").write_bytes(b"")
        (self.game.parent / "doorstop_config.ini").write_text("")
        env = self.build(launch_options='WINEDLLOVERRIDES="iyuv_32=d" %command%')["env"]
        self.assertEqual(env["WINEDLLOVERRIDES"], "iyuv_32=d;winhttp=n,b")
        env = self.build(launch_options='WINEDLLOVERRIDES="winhttp=b" %command%')["env"]
        self.assertEqual(env["WINEDLLOVERRIDES"], "winhttp=b")         # the user's own choice stays
        env = self.build()["env"]
        self.assertEqual(env["WINEDLLOVERRIDES"], "winhttp=n,b")

    def test_melonloader_version_dll(self):
        (self.game.parent / "version.dll").write_bytes(b"")
        (self.game.parent / "MelonLoader").mkdir()
        self.assertEqual(self.build()["env"]["WINEDLLOVERRIDES"], "version=n,b")

    def test_gamescope(self):
        plan = self.build(gamescope=True)
        self.assertEqual(plan["command"][:7], ["gamescope", "-f", "-W", "2560", "-H", "1440", "--"])
        plan = core.build_launch(self.game, {**BASE, "gamescope": True}, "GE", self.protons, self.prefix, {},
                                 steam_dir="/s", openvr_runtime="/x", openxr_json="/w", proton_log_dir="/l",
                                 gamescope_args=["-W", "1280", "-H", "720"], which=lambda n: "/usr/bin/" + n)
        self.assertEqual(plan["command"][:6], ["gamescope", "-W", "1280", "-H", "720", "--"])
        plan = self.build(gamescope=True, launch_options="gamescope -w 800 -- %command%")
        self.assertEqual(plan["command"].count("gamescope"), 1)       # not nested
        self.assertTrue(plan["notes"])
        self.assertIn("not in PATH", self.build(gamescope=True, which=lambda n: None)["error"])

    def test_wrapper_order(self):
        cmd = self.build(gamescope=True, launch_options="mangohud %command% -x")["command"]
        self.assertEqual(cmd[0], "gamescope")
        self.assertEqual(cmd[cmd.index("--") + 1], "mangohud")
        self.assertEqual(cmd[-1], "-x")

    def test_system_wine(self):
        steamuser = self.prefix / "pfx" / "drive_c" / "users" / "steamuser"
        steamuser.mkdir(parents=True)
        plan = self.build(backend="wine", launch_options="STEAM_COMPAT_DATA_PATH=/x %command%")
        env = plan["env"]
        self.assertEqual(plan["command"], ["/usr/bin/wine", str(self.game)])
        self.assertEqual(env["WINEPREFIX"], str(self.prefix / "pfx"))
        self.assertNotIn("STEAM_COMPAT_DATA_PATH", env)
        self.assertEqual(env["WINEUSERNAME"], "steamuser")     # same saves folder as under Proton
        env = self.build(backend="wine", launch_options="WINEPREFIX=/w %command%")["env"]
        self.assertEqual(env["WINEPREFIX"], "/w")
        notes = self.build(backend="wine", vr_mode="xrizer")["notes"]
        self.assertTrue(any("Proton" in n for n in notes))

    def test_tool_keeps_runtime_drops_game_bits(self):
        other = proton_tree(self.tmp.name, "Custom", "GE-Proton11-11")
        (self.game.parent / "winhttp.dll").write_bytes(b"")
        (self.game.parent / "doorstop_config.ini").write_text("")
        plan = self.build(is_tool=True, tool_args=["--attach"], gamescope=True, jp_locale=True,
                          vr_mode="xrizer", vr_wow64=True,
                          launch_options=f"WINEFSYNC=0 FOO=1 {other}/proton run gamemoderun %command% -game")
        cmd, env = plan["command"], plan["env"]
        self.assertEqual(cmd, [str(other / "proton"), "run", str(self.game), "--attach"])
        self.assertEqual(env["WINEFSYNC"], "0")
        self.assertNotIn("FOO", env)
        self.assertNotIn("LC_ALL", env)
        self.assertEqual(env["PROTON_USE_WOW64"], "1")             # same WoW64 mode as the game's prefix
        self.assertNotEqual(env.get("VR_OVERRIDE"), "/xrizer")
        self.assertNotIn("WINEDLLOVERRIDES", env)

    def test_missing_proton(self):
        self.assertIn("Missing Proton", self.build(backend="nope")["error"])


class Unity(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.mono = t / "pkg" / "mono-x64"
        fake_dll(self.mono / "BepInEx" / "core" / "BepInEx.dll", "5.4.23.4")
        fake_dll(self.mono / "BepInEx" / "core" / "BepInEx.Preloader.dll", "5.4.23.4")
        (self.mono / "winhttp.dll").write_bytes(b"new-proxy")
        (self.mono / "doorstop_config.ini").write_text("new")
        self.il2cpp = t / "pkg" / "il2cpp-x64"
        fake_dll(self.il2cpp / "BepInEx" / "core" / "BepInEx.Core.dll", "6.0.0.752")
        fake_dll(self.il2cpp / "BepInEx" / "core" / "BepInEx.Unity.IL2CPP.dll", "6.0.0.752")
        self.xu_mono = t / "pkg" / "xu"
        plug = self.xu_mono / "BepInEx" / "plugins" / "XUnity.AutoTranslator"
        fake_dll(plug / "XUnity.AutoTranslator.Plugin.BepInEx.dll", "5.6.3.1")
        fake_dll(plug / "XUnity.AutoTranslator.Plugin.Core.dll", "5.6.3.1")
        self.xu_il2cpp = t / "pkg" / "xu-il2cpp"
        plug = self.xu_il2cpp / "BepInEx" / "plugins" / "XUnity.AutoTranslator"
        fake_dll(plug / "XUnity.AutoTranslator.Plugin.BepInEx-IL2CPP.dll", "5.6.3.1")
        fake_dll(plug / "XUnity.AutoTranslator.Plugin.Core.dll", "5.6.3.1")
        self.game = t / "game"
        self.game.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_pe_version(self):
        self.assertEqual(core.pe_file_version(self.mono / "BepInEx" / "core" / "BepInEx.dll"), "5.4.23.4")

    def test_kinds(self):
        self.assertEqual(core.package_kind(self.mono), "bepinex5")
        self.assertEqual(core.package_kind(self.il2cpp), "bepinex6-il2cpp")
        self.assertEqual(core.package_kind(self.xu_il2cpp), "xunity-il2cpp")

    def test_wrong_package_refused(self):
        plan = core.plan_unity_install(self.game, "il2cpp", self.mono, self.xu_il2cpp)
        self.assertIn("wrong or missing", plan["error"])
        plan = core.plan_unity_install(self.game, "il2cpp", self.il2cpp, self.xu_mono)
        self.assertIn("XUnity", plan["error"])

    def test_other_loaders_refused(self):
        (self.game / "MelonLoader").mkdir()
        self.assertIn("MelonLoader", core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)["error"])
        (self.game / "MelonLoader").rmdir()
        fake_dll(self.game / "BepInEx" / "core" / "BepInEx.Core.dll", "6.0.0.700")
        fake_dll(self.game / "BepInEx" / "core" / "BepInEx.Unity.IL2CPP.dll", "6.0.0.700")
        self.assertIn("different BepInEx", core.plan_unity_install(self.game, "mono", self.mono,
                                                                  self.xu_mono)["error"])

    def test_newer_installed_kept(self):
        fake_dll(self.game / "BepInEx" / "core" / "BepInEx.dll", "5.4.24.0")
        fake_dll(self.game / "BepInEx" / "core" / "BepInEx.Preloader.dll", "5.4.24.0")
        fake_dll(self.game / "BepInEx" / "plugins" / "XUnity.AutoTranslator" /
                 "XUnity.AutoTranslator.Plugin.Core.dll", "5.7.0.0")
        plan = core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)
        self.assertEqual(plan["copy"], [])
        self.assertEqual(len(plan["skipped"]), 2)

    def il2cpp_package(self, name, build, reads):
        """A BepInEx 6 package as the real ones are: FileVersion is always 6.0.0.0, only ProductVersion has the build."""
        root = self.game.parent / "pkg" / name
        product = "ProductVersion".encode("utf-16-le") + b"\0\0" + f"6.0.0-be.{build}+abc123".encode("utf-16-le") + b"\0\0"
        for dll in ("BepInEx.Core.dll", "BepInEx.Unity.IL2CPP.dll"):
            fake_dll(root / "BepInEx" / "core" / dll, "6.0.0.0", product)
        fake_dll(root / "BepInEx" / "core" / "LibCpp2IL.dll", "1.0.0.0",
                 f"Unsupported metadata version found! We support {reads}, got ".encode("utf-16-le"))
        return root

    def il2cpp_game(self, version, magic=0xFAB11BAF):
        file = self.game / "Game_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(magic.to_bytes(4, "little") + version.to_bytes(4, "little") + b"\0" * 32)

    def test_a_newer_bepinex6_build_replaces_an_older_one(self):
        old, new = self.il2cpp_package("old", 752, "23-31"), self.il2cpp_package("new", 794, "23-108")
        core.shutil.copytree(old, self.game, dirs_exist_ok=True)
        plan = core.plan_unity_install(self.game, "il2cpp", new, self.xu_il2cpp)
        self.assertIn(new, plan["copy"])
        self.assertEqual(plan["have"]["bepinex_version"], "6.0.0-be.752")
        core.shutil.copytree(new, self.game, dirs_exist_ok=True)
        self.assertNotIn(old, core.plan_unity_install(self.game, "il2cpp", old, self.xu_il2cpp)["copy"])

    def test_a_game_bepinex_cannot_read_is_refused(self):
        """BepInEx cannot build its interop files for such a game, and the game crashes at start."""
        old, new = self.il2cpp_package("old", 752, "23-31"), self.il2cpp_package("new", 794, "23-108")
        self.il2cpp_game(39)
        error = core.plan_unity_install(self.game, "il2cpp", old, self.xu_il2cpp)["error"]
        self.assertIn("39", error)
        self.assertIn("23-31", error)
        self.assertNotIn("error", core.plan_unity_install(self.game, "il2cpp", new, self.xu_il2cpp))
        self.il2cpp_game(39, magic=0x1FE1811B)
        self.assertIn("encrypted", core.plan_unity_install(self.game, "il2cpp", new, self.xu_il2cpp)["error"])
        self.il2cpp_game(39)
        # A package that does not say what it reads is not held against the game.
        self.assertNotIn("error", core.plan_unity_install(self.game, "il2cpp", self.il2cpp, self.xu_il2cpp))

    def test_an_old_package_is_replaced_only_for_a_game_that_needs_it(self):
        old, new = self.il2cpp_package("old", 752, "23-31"), self.il2cpp_package("new", 794, "23-108")
        self.il2cpp_game(31)
        self.assertFalse(core.package_too_old("il2cpp-x64", old, self.game))
        self.il2cpp_game(39)
        self.assertTrue(core.package_too_old("il2cpp-x64", old, self.game))
        self.assertFalse(core.package_too_old("il2cpp-x64", new, self.game))
        self.il2cpp_game(999)                                  # the pinned build would not help either
        self.assertFalse(core.package_too_old("il2cpp-x64", new, self.game))
        self.assertFalse(core.package_too_old("mono-x64", self.mono, self.game))

    def test_no_download_when_it_would_not_help(self):
        old, new = self.il2cpp_package("old", 752, "23-31"), self.il2cpp_package("new", 794, "23-108")
        self.il2cpp_game(999)
        self.assertFalse(core.package_too_old("il2cpp-x64", old, self.game))
        self.il2cpp_game(39)
        core.shutil.copytree(new, self.game, dirs_exist_ok=True)      # the game has a BepInEx that reads it
        self.assertFalse(core.package_too_old("il2cpp-x64", old, self.game))

    def test_the_data_folder_of_the_exe_counts_not_a_leftover(self):
        self.il2cpp_game(39)
        (self.game / "Game.exe").write_bytes(b"MZ")
        for name in ("Another_Data", "Zold_Data"):
            core.shutil.copytree(self.game / "Game_Data", self.game / name)
            file = self.game / name / "il2cpp_data" / "Metadata" / "global-metadata.dat"
            file.write_bytes(b"\xaf\x1b\xb1\xfa\x1f\0\0\0")
        self.assertEqual(core.il2cpp_metadata_version(self.game), 39)

    def test_xunity_alone_can_go_into_an_encrypted_game_with_bepinex(self):
        new = self.il2cpp_package("new", 794, "23-108")
        self.il2cpp_game(39, magic=0x1FE1811B)
        core.shutil.copytree(new, self.game, dirs_exist_ok=True)
        plan = core.plan_unity_install(self.game, "il2cpp", new, self.xu_il2cpp)
        self.assertEqual(plan.get("copy"), [self.xu_il2cpp])

    def test_replacing_a_package_keeps_the_old_folder(self):
        tools, source = self.game.parent / "tools", self.il2cpp_package("new", 794, "23-108")
        target = tools / "BepInEx" / "il2cpp-x64"
        core.shutil.copytree(self.il2cpp_package("old", 752, "23-31"), target)
        (target / "SOURCE.txt").write_text("my own note")
        archive = self.game.parent / "new.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for f in source.rglob("*"):
                z.write(f, f.relative_to(source))
        with mock.patch.object(core, "download_checked", return_value=archive):
            core.fetch_unity_package("il2cpp-x64", tools, tools / "cache")
            self.assertEqual((target / "SOURCE.txt").read_text(), "my own note")      # left alone by default
            core.fetch_unity_package("il2cpp-x64", tools, tools / "cache", replace=True)
        self.assertEqual(core.loader_info(target)["bepinex_version"], "6.0.0-be.794")
        [kept] = [d for d in target.parent.iterdir() if d != target]
        self.assertEqual((kept / "SOURCE.txt").read_text(), "my own note")

    def test_install_and_restore_round_trip(self):
        (self.game / "winhttp.dll").write_bytes(b"users-own-proxy")
        (self.game / "doorstop_config.ini").write_text("user edited")
        cfg = self.game / "BepInEx" / "config" / "BepInEx.cfg"
        cfg.parent.mkdir(parents=True)
        cfg.write_text("user config")
        before = {p.relative_to(self.game): p.read_bytes() for p in self.game.rglob("*") if p.is_file()}
        plan = core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)
        backup = core.install_packages(self.game, plan["copy"], now=1_700_000_000)
        self.assertEqual((self.game / "winhttp.dll").read_bytes(), b"new-proxy")
        self.assertEqual(cfg.read_text(), "user config")
        backup2 = core.install_packages(self.game, plan["copy"], now=1_700_000_000)   # a second install
        self.assertNotEqual(backup, backup2)
        # undo the second, then the first: back to the original files
        core.restore_install(self.game, backup2)
        core.restore_install(self.game, backup)
        (self.game / "BepInEx" / "LogOutput.log").write_text("made by the game later")
        after = {p.relative_to(self.game): p.read_bytes() for p in self.game.rglob("*")
                 if p.is_file() and core.BACKUP_DIR_NAME not in p.parts}
        after.pop(Path("BepInEx/LogOutput.log"))
        self.assertEqual(after, before)
        self.assertFalse((self.game / "BepInEx" / "core").exists())      # created folders removed
        self.assertEqual(core.list_backups(self.game), [])

    def test_a_half_finished_install_can_be_undone(self):
        (self.game / "winhttp.dll").write_bytes(b"users-own-proxy")
        before = {p.relative_to(self.game): p.read_bytes() for p in self.game.rglob("*") if p.is_file()}
        plan = core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)
        real, copied = core.shutil.copy2, []

        def disk_full(src, dst, *args, **kwargs):
            if core.BACKUP_DIR_NAME not in Path(dst).parts:
                if len(copied) == 3:
                    raise OSError(28, "No space left on device")
                copied.append(dst)
            return real(src, dst, *args, **kwargs)
        with mock.patch.object(core.shutil, "copy2", disk_full), self.assertRaises(OSError):
            core.install_packages(self.game, plan["copy"])
        [backup] = core.list_backups(self.game)
        core.restore_install(self.game, backup)
        after = {p.relative_to(self.game): p.read_bytes() for p in self.game.rglob("*")
                 if p.is_file() and core.BACKUP_DIR_NAME not in p.parts}
        self.assertEqual(after, before)
        self.assertFalse((self.game / "BepInEx").exists())

    def test_install_stops_before_copying_when_a_file_is_where_a_folder_goes(self):
        (self.game / "winhttp.dll").write_bytes(b"users-own-proxy")
        (self.game / "BepInEx").write_text("a file, not a folder")
        plan = core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)
        with self.assertRaises(OSError):
            core.install_packages(self.game, plan["copy"])
        self.assertEqual((self.game / "winhttp.dll").read_bytes(), b"users-own-proxy")
        self.assertEqual(core.list_backups(self.game), [])

    def test_install_refuses_a_folder_that_links_out_of_the_game(self):
        """It could be installed but never undone: undo does not follow links out of the game folder."""
        elsewhere = self.game.parent / "shared-bepinex"
        elsewhere.mkdir()
        (self.game / "BepInEx").symlink_to(elsewhere, target_is_directory=True)
        plan = core.plan_unity_install(self.game, "mono", self.mono, self.xu_mono)
        with self.assertRaises(OSError) as caught:
            core.install_packages(self.game, plan["copy"])
        self.assertIn("link", str(caught.exception))
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_restore_refuses_a_manifest_that_leaves_the_game_folder(self):
        """A game archive can ship its own backup folder: nothing outside the game may be touched."""
        victim = self.game.parent / "victim.txt"
        victim.write_text("keep me")
        (self.game / "inside.txt").write_text("keep me too")
        (self.game / "link").symlink_to(self.game.parent, target_is_directory=True)
        cases = {"parent": {"created": ["inside.txt", "../victim.txt"]},
                 "absolute": {"created": [str(victim)]},
                 "through a link": {"created": ["link/victim.txt"]},
                 "replaced": {"replaced": ["../victim.txt"]},
                 "dirs": {"dirs": [".."]},
                 "not a name": {"created": [5]}}
        for n, (name, lists) in enumerate(cases.items()):
            backup = self.game / core.BACKUP_DIR_NAME / f"29991231-00000{n}"
            (backup / "files").mkdir(parents=True)
            (backup / "victim.txt").write_text("planted")
            manifest = {"created": [], "replaced": [], "dirs": [], **lists}
            (backup / "manifest.json").write_text(json.dumps(manifest))
            with self.subTest(name), self.assertRaises(ValueError):
                core.restore_install(self.game, backup)
            self.assertEqual(victim.read_text(), "keep me")
            self.assertTrue((self.game / "inside.txt").exists())       # nothing is done at all

    def test_restore_refuses_a_backup_file_that_links_elsewhere(self):
        secret = self.game.parent / "secret.txt"
        secret.write_text("private")
        backup = self.game / core.BACKUP_DIR_NAME / "29991231-000000"
        (backup / "files").mkdir(parents=True)
        (backup / "files" / "copy.txt").symlink_to(secret)
        (backup / "manifest.json").write_text(json.dumps({"created": [], "replaced": ["copy.txt"], "dirs": []}))
        with self.assertRaises(ValueError):
            core.restore_install(self.game, backup)
        self.assertFalse((self.game / "copy.txt").exists())


class LogContext(unittest.TestCase):

    def test_broken_characters_before_the_event_do_not_shift_the_lines(self):
        import chira_diagnose
        log = Path(tempfile.mkdtemp()) / "proton.log"
        before = b"earlier line \xff\xfe\xfd\xfc\xfb\xfa\n" * 20
        log.write_bytes(before + b"err:the event\nafter it\nlast\n")
        prev, line, nxt = chira_diagnose.context_around(log, len(before))
        self.assertEqual(line, "err:the event")
        self.assertEqual(nxt[0], "after it")


class Downloads(unittest.TestCase):

    class Response(io.BytesIO):
        def __init__(self, data, length=None):
            super().__init__(data)
            self.headers = {"Content-Length": str(length if length is not None else len(data))}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def test_checked(self):
        import hashlib
        data = b"x" * 5000
        sha = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.zip"
            core.download_checked("https://e/a", f, sha, 5000, opener=lambda *a, **k: self.Response(data))
            self.assertEqual(f.read_bytes(), data)
            # cached and valid: not downloaded again
            core.download_checked("https://e/a", f, sha, 5000, opener=lambda *a, **k: 1 / 0)
            # truncated body
            f.unlink()
            with self.assertRaises(RuntimeError):
                core.download_checked("https://e/a", f, None, None,
                                      opener=lambda *a, **k: self.Response(data[:100], length=5000))
            self.assertFalse(f.exists())
            # wrong content
            with self.assertRaises(RuntimeError):
                core.download_checked("https://e/a", f, sha, None,
                                      opener=lambda *a, **k: self.Response(b"y" * 5000))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [])   # no .part left behind
            # damaged cache is replaced
            f.write_bytes(b"bad")
            core.download_checked("https://e/a", f, sha, 5000, opener=lambda *a, **k: self.Response(data))
            self.assertEqual(f.read_bytes(), data)

    def test_extract_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            z = tmp / "r.zip"
            with zipfile.ZipFile(z, "w") as w:
                w.writestr("RTP/Setup.exe", "exe")
            target = tmp / "out"
            target.mkdir()
            (target / "Setup.exe").write_text("partial")              # earlier extraction was cut off
            core.extract_once(z, target)
            self.assertEqual((target / "RTP" / "Setup.exe").read_text(), "exe")
            self.assertFalse((target / "Setup.exe").exists())
            core.extract_once(z, target)                                 # complete: kept as it is
            self.assertTrue((target / ".complete").is_file())



class ToolDefaults(unittest.TestCase):
    def test_mtool_gets_its_exe_dlls_and_folder_argument(self):
        d = core.tool_defaults("/x/MTool/Tool/MTool.exe")
        self.assertEqual(d, {"args": "{tooldir}", "game_exe": "MTool_Game.exe",
                             "dll_overrides": "winmm=n,b;version=n,b", "patched_file": "injectPath"})
        self.assertEqual(core.tool_defaults("/x/MTool/Tool/MTool.exe")["patched_file"], "injectPath")
        self.assertEqual(core.tool_defaults("/x/Textractor.exe"), {})
        self.assertEqual(core.tool_defaults("/x/mtool.sh"), {})


class EffectiveTool(unittest.TestCase):
    def test_an_old_mtool_button_gets_the_mtool_settings_but_keeps_what_the_user_set(self):
        old = core.clean_tool({"name": "MTool", "path": "/t/MTool.exe", "args": "", "prefix": "game"})
        eff = core.effective_tool(old)
        self.assertEqual((eff["args"], eff["game_exe"], eff["dll_overrides"], eff["patched_file"]),
                         ("{tooldir}", "MTool_Game.exe", "winmm=n,b;version=n,b", "injectPath"))
        mine = core.clean_tool({"name": "M", "path": "/t/MTool.exe", "args": "-x", "dll_overrides": "a=n"})
        eff = core.effective_tool(mine)
        self.assertEqual((eff["args"], eff["dll_overrides"]), ("-x", "a=n"))
        other = core.clean_tool({"path": "/t/Textractor.exe"})
        self.assertEqual(core.effective_tool(other), other)

    def test_custom_prefix_is_kept_and_unknown_modes_fall_back(self):
        t = core.clean_tool({"path": "/t/a.exe", "prefix": "custom", "prefix_dir": " /p/pfx-home "})
        self.assertEqual((t["prefix"], t["prefix_dir"]), ("custom", "/p/pfx-home"))
        self.assertEqual(core.clean_tool({"path": "/t/a.exe", "prefix": "bogus"})["prefix"], "game")


class ToolButtons(unittest.TestCase):

    def test_old_translator_button_moves_into_the_list_once(self):
        ui = {"translator": {"path": "/t/Luna.exe", "args": "-x", "name": ""}}
        self.assertTrue(core.migrate_tools(ui))
        self.assertEqual(ui, {"tools": [{"name": "Luna", "path": "/t/Luna.exe", "args": "-x", "prefix": "game", "delay": 5, "game_exe": "", "dll_overrides": "", "prefix_dir": "", "patched_file": ""}]})
        self.assertFalse(core.migrate_tools(ui))

    def test_empty_translator_gives_no_tool(self):
        ui = {"translator": {"path": "", "args": "", "name": "Translator"}}
        self.assertTrue(core.migrate_tools(ui))
        self.assertEqual(ui, {"tools": []})

    def test_bad_entries_are_dropped_or_fixed(self):
        ui = {"tools": [{"path": ""}, "junk", {"path": "/a/MTool.exe", "prefix": "weird", "name": " MTool "}]}
        self.assertTrue(core.migrate_tools(ui))
        self.assertEqual(ui["tools"], [{"name": "MTool", "path": "/a/MTool.exe", "args": "", "prefix": "game", "delay": 5, "game_exe": "", "dll_overrides": "", "prefix_dir": "", "patched_file": ""}])


if __name__ == "__main__":
    unittest.main()
