"""Gemma on the user's own graphics card: the download, finding the card, and running it for one answer.
A local web server stands in for the download, and a small Python program for llama-server."""
import errno
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import textwrap
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from _env import HOME, ROOT, linux_only, real_gemma
import chira_gemma as gemma

GB = 1 << 30
SERVER = "llama-server.exe" if gemma.WINDOWS else "llama-server"
LIBRARY = "ggml-vulkan.dll" if gemma.WINDOWS else "libggml-vulkan.so"


def setUpModule():
    real = mock.patch.multiple(gemma, **real_gemma)
    real.start()
    unittest.addModuleCleanup(real.stop)


def runner_archive(extra=()):
    """What the release looks like: the server among other programs; on Linux in a folder and with links."""
    data = io.BytesIO()
    if gemma.WINDOWS:
        with zipfile.ZipFile(data, "w") as z:
            for name in (SERVER, LIBRARY, "llama-cli.exe", "ggml-rpc.dll", *extra):
                z.writestr(name, name)
        return data.getvalue()
    with tarfile.open(fileobj=data, mode="w:gz") as t:
        for name in (SERVER, LIBRARY, "libllama.so.1.2.0", "llama-cli", "libggml-rpc.so", *extra):
            info = tarfile.TarInfo("llama-b1/" + name)
            info.size = len(name)
            t.addfile(info, io.BytesIO(name.encode()))
        for name, target in (("libllama.so.1", "libllama.so.1.2.0"), ("libllama.so", "libllama.so.1")):
            info = tarfile.TarInfo("llama-b1/" + name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            t.addfile(info)
    return data.getvalue()


class Web(BaseHTTPRequestHandler):
    files, asked, ranges, cut, hold = {}, [], True, None, None

    def do_GET(self):
        data = Web.files[self.path]
        wanted = self.headers.get("Range")
        Web.asked.append((self.path, wanted))
        start = int(wanted[6:-1]) if wanted and Web.ranges else 0
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        body = data[start:]
        if Web.cut and self.path == "/model":                # the connection breaks here
            body = body[:Web.cut]
        for at in range(0, len(body), 100_000):
            if Web.hold and self.path == "/model" and at >= 300_000:      # more than Python keeps in its write buffer
                Web.hold.wait(10)
            try:
                self.wfile.write(body[at:at + 100_000])
            except OSError:
                return

    def log_message(self, *a):
        pass


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = HOME / "gemma-test" / "gemma"
        self.addCleanup(shutil.rmtree, self.folder.parent, True)
        self.patch(gemma, "folder", lambda: self.folder)

    def patch(self, *args, **kwargs):
        patch = mock.patch.object(*args, **kwargs)
        self.addCleanup(patch.stop)
        return patch.start()

    def left(self):
        return sorted(str(p.relative_to(self.folder)) for p in self.folder.rglob("*")) if self.folder.exists() else []


class Download(Folder):
    def setUp(self):
        super().setUp()
        Web.files = {"/runner": runner_archive(), "/model": os.urandom(1_000_000)}
        Web.asked, Web.ranges, Web.cut, Web.hold = [], True, None, None
        server = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for name in ("runner", "model"):
            data = Web.files["/" + name]
            self.patch(gemma, name.upper() + "_FILE", gemma.File(
                f"http://127.0.0.1:{server.server_port}/{name}", len(data), hashlib.sha256(data).hexdigest()))
        self.total = len(Web.files["/runner"]) + 1_000_000
        self.patch(gemma, "DOWNLOAD_BYTES", self.total)
        self.stop, self.seen = threading.Event(), []

    def download(self):
        return gemma.download(lambda done, total: self.seen.append((done, total)), self.stop)

    def test_it_is_ready_with_only_what_is_needed(self):
        self.assertFalse(gemma.installed())
        self.assertIs(self.download(), True)
        self.assertTrue(gemma.installed())
        self.assertEqual(gemma.model_path().read_bytes(), Web.files["/model"])
        names = {p.name for p in gemma.runner_path().iterdir()}
        self.assertEqual(names, {SERVER, LIBRARY} | (set() if gemma.WINDOWS else {"libllama.so.1"}))
        self.assertFalse([p for p in self.folder.rglob("*") if p.is_symlink() or ".part" in p.name or ".new" in p.name])
        self.assertEqual(self.seen[-1], (self.total, self.total))
        self.assertEqual(self.seen, sorted(self.seen))
        if not gemma.WINDOWS:
            self.assertEqual((gemma.runner_path() / "libllama.so.1").read_bytes(), b"libllama.so.1.2.0")
            self.assertTrue(os.access(gemma.runner_path() / SERVER, os.X_OK))

    def test_a_second_call_downloads_nothing(self):
        self.download()
        Web.asked.clear()
        self.assertIs(self.download(), True)
        self.assertEqual(Web.asked, [])

    def test_a_broken_download_goes_on_where_it_stopped(self):
        Web.cut = 600_000
        with self.assertRaises(RuntimeError):
            self.download()
        self.assertFalse(gemma.installed())
        Web.cut = None
        self.assertIs(self.download(), True)
        self.assertEqual(Web.asked[-1], ("/model", "bytes=600000-"))
        self.assertEqual(sum(path == "/runner" for path, _ in Web.asked), 1)
        self.assertEqual(gemma.model_path().read_bytes(), Web.files["/model"])

    def test_a_server_that_cannot_resume_starts_over(self):
        Web.cut = 600_000
        with self.assertRaises(RuntimeError):
            self.download()
        Web.cut, Web.ranges = None, False
        self.assertIs(self.download(), True)
        self.assertEqual(gemma.model_path().read_bytes(), Web.files["/model"])

    def test_a_changed_file_is_refused_and_not_kept(self):
        good = Web.files["/model"]
        for path in ("/runner", "/model"):
            before, Web.files[path] = Web.files[path], b"x" + Web.files[path][1:]
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                self.download()
            self.assertFalse(gemma.installed())
            self.assertFalse([p for p in self.left() if ".part" in p])
            Web.files[path] = before
        self.assertIs(self.download(), True)
        self.assertEqual(gemma.model_path().read_bytes(), good)

    def test_a_longer_file_is_refused(self):
        Web.files["/model"] += b"more"
        with self.assertRaises(RuntimeError):
            self.download()
        self.assertFalse(gemma.installed())

    def test_cancel_leaves_nothing(self):
        Web.hold = threading.Event()
        self.addCleanup(Web.hold.set)
        result = []
        thread = threading.Thread(target=lambda: result.append(self.download()))
        thread.start()
        until = time.monotonic() + 10
        while not any(p.endswith(".part") and (self.folder / p).stat().st_size for p in self.left()):
            self.assertLess(time.monotonic(), until)
            time.sleep(0.02)
        self.stop.set()
        Web.hold.set()
        thread.join(10)
        self.assertEqual(result, [False])
        self.assertFalse(self.folder.exists())

    def test_cancel_before_it_starts(self):
        self.stop.set()
        self.assertIs(self.download(), False)
        self.assertFalse(self.folder.exists())
        self.assertEqual(Web.asked, [])

    def test_cancel_keeps_a_finished_model(self):
        self.download()
        gemma.delete_runner(gemma.runner_path())
        self.stop.set()
        self.assertIs(self.download(), False)
        self.assertTrue(gemma.model_path().is_file())

    def test_too_little_space_is_said_before_the_download(self):
        self.patch(gemma.shutil, "disk_usage", lambda _: mock.Mock(free=1_000_000))
        with self.assertRaisesRegex(RuntimeError, "disk space"):
            self.download()
        self.assertEqual((Web.asked, self.folder.exists()), ([], False))

    def test_a_disk_that_fills_up_is_said(self):
        with mock.patch.object(gemma.os, "fsync", side_effect=OSError(errno.ENOSPC, "No space left on device")), \
                self.assertRaisesRegex(RuntimeError, "disk space"):
            self.download()
        self.assertFalse(gemma.installed())
        self.assertIs(self.download(), True)

    def test_offline_is_a_readable_message(self):
        self.patch(gemma, "RUNNER_FILE", gemma.RUNNER_FILE._replace(url="http://127.0.0.1:1/runner"))
        with self.assertRaisesRegex(RuntimeError, "broke off"):
            self.download()

    def test_a_runner_that_cannot_be_unpacked_leaves_no_half_folder(self):
        with mock.patch.object(gemma.shutil, "copyfileobj", side_effect=OSError("broken")), \
                self.assertRaises(RuntimeError):
            self.download()
        self.assertFalse(gemma.runner_path().exists())
        self.assertIs(self.download(), True)

    def test_names_that_lead_outside_stay_inside(self):
        archive = HOME / "gemma-test" / "bad"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(runner_archive([f"../../../{LIBRARY.replace('vulkan', 'cpu-x64')}"]))
        gemma.unpack(archive, self.folder / "out")
        self.assertEqual({p.parent for p in (HOME / "gemma-test").rglob("*ggml*")}, {self.folder / "out"})

    def test_remove_deletes_only_what_was_downloaded(self):
        gemma.remove()                                       # nothing there: no error
        self.download()
        gemma.remove()
        self.assertFalse(self.folder.exists())
        self.assertFalse(gemma.installed())
        self.download()
        mine = [self.folder / "notes.txt", gemma.runner_path() / "my.txt", self.folder / "other" / "model.gguf"]
        for path in mine:
            path.parent.mkdir(exist_ok=True)
            path.write_text("mine")
        gemma.remove()
        self.assertEqual({p for p in self.folder.rglob("*") if p.is_file()}, set(mine))

    @linux_only
    def test_what_a_broken_download_or_an_older_version_left_can_be_deleted(self):
        self.assertFalse(gemma.left_over())
        Web.cut = 600_000
        with self.assertRaises(RuntimeError):
            self.download()
        self.assertFalse(gemma.installed())
        self.assertTrue(gemma.left_over())
        old = self.folder / "llama-b1"
        old.mkdir()
        (old / SERVER).write_bytes(b"x")
        gemma.remove()
        self.assertFalse(self.folder.exists())
        self.assertFalse(gemma.left_over())

    def test_a_foreign_file_in_the_runner_folder_stays_and_blocks_nothing(self):
        gemma.runner_path().mkdir(parents=True)
        (gemma.runner_path() / "mine.txt").write_text("x")
        self.assertIs(self.download(), True)
        self.assertTrue(gemma.installed())
        self.assertEqual((gemma.runner_path() / "mine.txt").read_text(), "x")
        self.assertFalse([p for p in self.left() if ".new" in p])

    def test_a_full_disk_names_what_is_still_missing(self):
        self.patch(gemma, "SPARE", 2_000_000_000)
        with mock.patch.object(gemma.os, "fsync", side_effect=OSError(errno.ENOSPC, "full")), \
                self.assertRaisesRegex(RuntimeError, "4.0 GB"):               # the runner and the model
            self.download()

    def test_windows_without_the_visual_c_runtime_is_said_before_the_download(self):
        self.patch(gemma, "WINDOWS", True)
        self.patch(gemma, "SYSTEM32", self.folder)
        with self.assertRaisesRegex(RuntimeError, "Visual C"):
            self.download()
        self.assertEqual(Web.asked, [])
        with mock.patch.object(gemma, "installed", lambda: True), self.assertRaisesRegex(RuntimeError, "Visual C"):
            gemma.ask("x", print, self.stop)

    def test_remove_does_not_follow_a_link(self):
        self.download()
        other = self.folder.parent / "other"
        gemma.runner_path().rename(other)
        gemma.runner_path().symlink_to(other)
        gemma.remove()
        self.assertTrue((other / SERVER).is_file())
        self.assertFalse(self.folder.exists())

    def test_a_file_that_cannot_be_deleted_is_a_readable_message(self):
        self.download()
        with mock.patch.object(gemma.Path, "unlink", side_effect=PermissionError("in use")), \
                self.assertRaisesRegex(RuntimeError, "in use"):
            gemma.remove()


class Pins(unittest.TestCase):
    def test_the_size_is_that_of_the_two_files(self):
        self.assertEqual(gemma.DOWNLOAD_BYTES, gemma.MODEL_FILE.size + gemma.RUNNER_FILE.size)
        for file in (gemma.MODEL_FILE, gemma.RUNNER_FILE):
            self.assertRegex(file.sha256, "^[0-9a-f]{64}$")
            self.assertTrue(file.url.startswith("https://"))


class Card(unittest.TestCase):
    def test_what_is_enough(self):
        self.assertEqual(gemma.problem(None), "none")
        self.assertEqual(gemma.problem({"name": "RX 580", "vram": 4 * GB}), "")
        self.assertEqual(gemma.problem({"name": "x", "vram": 3 * GB + GB // 2}), "")
        self.assertEqual(gemma.problem({"name": "GTX 1060 3GB", "vram": 3 * GB}), "weak")
        self.assertEqual(gemma.problem({"name": "unknown size", "vram": 0}), "")        # the server says it when it does not fit


@linux_only
class LinuxCard(unittest.TestCase):
    def setUp(self):
        self.root = HOME / "sys"
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "drm" / "card1-DP-1").mkdir(parents=True)
        (self.root / "drm" / "renderD128").mkdir()
        for name, value in (("DRM", self.root / "drm"), ("PCI_IDS", (self.root / "pci.ids",)), ("_nvidia_smi", lambda: [])):
            patch = mock.patch.object(gemma, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        (self.root / "pci.ids").write_text(
            "# comment\n1002  Advanced Micro Devices, Inc. [AMD/ATI]\n\t67df  Ellesmere [Radeon RX 470/480/570/580]\n"
            "\t\t1002 0b37  A sub-device [Radeon RX 480]\n8086  Intel Corporation\n\t56a0  DG2 [Arc A770]\n"
            "10de  NVIDIA Corporation\n\t2882  AD107 [GeForce RTX 4060]\n")

    def card(self, number, address, vendor, device, vram=None, bar=256 << 20):
        real = self.root / "pci" / address
        real.mkdir(parents=True)
        (real / "vendor").write_text(vendor + "\n")
        (real / "device").write_text(device + "\n")
        (real / "resource").write_text(f"0x{0:016x} 0x{0:016x} 0x{0:016x}\n0x{GB:016x} 0x{GB + bar - 1:016x} 0x{0x14220c:016x}\n")
        if vram is not None:
            (real / "mem_info_vram_total").write_text(f"{vram}\n")
        folder = self.root / "drm" / f"card{number}"
        folder.mkdir()
        (folder / "device").symlink_to(real)

    def test_no_card(self):
        self.assertIsNone(gemma.gpu())
        with mock.patch.object(gemma, "DRM", self.root / "missing"):
            self.assertIsNone(gemma.gpu())

    def test_amd_and_the_strongest_one(self):
        self.card(0, "0000:05:00.0", "0x1002", "0x1638", 512 << 20)         # an APU's own small share
        self.assertEqual(gemma.problem(gemma.gpu()), "weak")
        self.card(1, "0000:03:00.0", "0x1002", "0x67df", 4 * GB)
        self.assertEqual(gemma.gpu(), {"name": "AMD Radeon RX 470/480/570/580", "vram": 4 * GB})

    def test_intel_built_in_is_none_and_arc_counts(self):
        self.card(0, "0000:00:02.0", "0x8086", "0x9a49", bar=4 * GB)
        self.assertIsNone(gemma.gpu())
        self.card(1, "0000:03:00.0", "0x8086", "0x56a0", bar=16 * GB)
        self.assertEqual(gemma.gpu(), {"name": "Intel Arc A770", "vram": 16 * GB})

    def test_nvidia(self):
        self.card(0, "0000:01:00.0", "0x10de", "0x2882")
        # without nvidia-smi only 256 MB of it can be seen: its size is not known, which is not "too weak"
        self.assertEqual(gemma.gpu()["vram"], 0)
        self.assertEqual(gemma.problem(gemma.gpu()), "")
        self.card(1, "0000:05:00.0", "0x1002", "0x1638", 512 << 20)
        self.assertIn("NVIDIA", gemma.gpu()["name"])                         # rather than the APU's small share
        with mock.patch.object(gemma, "_nvidia_smi", lambda: [{"name": "NVIDIA GeForce RTX 4060", "vram": 8188 << 20}]):
            self.assertEqual(gemma.gpu(), {"name": "NVIDIA GeForce RTX 4060", "vram": 8188 << 20})


FAKE = textwrap.dedent('''
    """Stands in for llama-server: same log lines, same answers."""
    import json, os, sys, time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    MODE = os.environ["FAKE_MODE"]
    say = lambda text: print(text, flush=True)
    with open(os.environ["FAKE_NOTE"], "w") as note:
        json.dump({"pid": os.getpid(), "args": sys.argv[1:], "key": os.environ.get("LLAMA_API_KEY"),
                   "env": sorted(k for k in os.environ if k.startswith(("LLAMA_", "GGML_")))}, note)
    if MODE == "library":
        sys.exit("llama-server: error while loading shared libraries: libgomp.so.1: cannot open shared object file")
    say("0.00.1 I cmn  common_param: device_info:")
    if MODE != "nogpu":
        say("0.00.1 I cmn  common_param:   - Vulkan0 : Radeon RX 580 Series (4096 MiB, 3433 MiB free)")
    say("0.00.1 I cmn  common_param:   - CPU     : AMD Ryzen (1 MiB, 1 MiB free)")
    say("0.00.1 I cmn  common_param: system_info: n_threads = 6")
    if MODE == "nogpu":
        time.sleep(60)
    if MODE == "memory":
        say("0.00.2 E ggml_vulkan: Device memory allocation of size 1 failed.")
        say("0.00.2 E ggml_vulkan: vk::Device::allocateMemory: ErrorOutOfDeviceMemory")
        sys.exit(1)
    if MODE == "broken":
        say("0.00.193.247 E llama_model_load: error loading model: bad file")
        sys.exit(1)
    if MODE == "loading":
        time.sleep(60)
    say("0.01.4 I load_tensors: offloaded %s layers to GPU" % ("20/36" if MODE == "part" else "36/36"))

    class Chat(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
                return self.send_error(401)
            if MODE == "refused":
                self.send_response(400); self.end_headers()
                return self.wfile.write(json.dumps({"error": {"message": "request too long"}}).encode())
            if MODE == "silent":
                time.sleep(60)
            self.send_response(200); self.end_headers()
            def part(**delta):
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode() + b"\\n\\n"); self.wfile.flush()
            part(role="assistant", content=None)
            if MODE == "error":
                self.wfile.write(b'data: {"error": {"message": "device lost"}}\\n\\n'); return
            if MODE != "empty":
                for word in ("Install ", "the ", "\\u65e5\\u672c RTP"):
                    part(content=word)
            if MODE == "writing":
                time.sleep(60)
            if MODE == "long":
                self.wfile.write(b'data: {"choices": [{"delta": {}, "finish_reason": "length"}]}\\n\\n')
            if MODE == "crash":
                os._exit(3)
            self.wfile.write(b"data: [DONE]\\n\\n")
        def log_message(self, *a): pass
    server = HTTPServer(("127.0.0.1", 0), Chat)
    say("0.04.5 I srv  server_on_li: listening on http://localhost:%d" % server.server_port)
    for i in range(3000): say("noise " * 20)                 # more than a pipe holds
    server.serve_forever()
''')


def alive(pid):
    if gemma.WINDOWS:
        import chira_win
        return pid in chira_win.processes()
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class Ask(Folder):
    def setUp(self):
        super().setUp()
        self.folder.mkdir(parents=True)
        (self.folder / "fake.py").write_text(FAKE, encoding="utf-8")
        self.note = self.folder / "note.json"
        self.patch(gemma, "installed", lambda: True)
        self.real_command = gemma._command
        self.patch(gemma, "_command", lambda: [sys.executable, str(self.folder / "fake.py"), *self.real_command()[1:]])
        self.stop, self.got = threading.Event(), []

    def ask(self, mode, text="why?"):
        with mock.patch.dict(os.environ, FAKE_MODE=mode, FAKE_NOTE=str(self.note), LLAMA_ARG_HOST="0.0.0.0", GGML_X="1"):
            return gemma.ask(text, self.got.append, self.stop)

    def tearDown(self):
        if self.note.exists():                               # whatever happened, nothing may be left running
            pid = json.loads(self.note.read_text())["pid"]
            until = time.monotonic() + 3
            while alive(pid) and time.monotonic() < until:
                time.sleep(0.05)
            self.assertFalse(alive(pid))

    def test_the_answer_grows(self):
        self.assertEqual(self.ask("ok"), "Install the 日本 RTP")
        self.assertEqual(self.got, ["Install ", "Install the ", "Install the 日本 RTP"])

    def test_only_this_program_can_use_it(self):
        self.ask("ok")
        first = json.loads(self.note.read_text())
        self.ask("ok")
        second = json.loads(self.note.read_text())
        args = first["args"]
        self.assertEqual(args[args.index("--host") + 1], "127.0.0.1")
        self.assertIn("--no-ui", args)
        self.assertGreaterEqual(len(first["key"]), 32)
        self.assertNotEqual(first["key"], second["key"])
        self.assertNotIn(first["key"], " ".join(args))       # other users can read a command line
        self.assertEqual(first["env"], ["LLAMA_API_KEY"])    # the user's own llama.cpp settings do not change it

    def test_what_goes_wrong_is_said(self):
        for mode, words in (("nogpu", "graphics card"), ("part", "graphics card"), ("memory", "video memory"),
                            ("broken", "bad file"), ("refused", "request too long"), ("error", "device lost"),
                            ("empty", "no answer"), ("crash", "stopped"), ("long", "too long")):
            with self.subTest(mode), self.assertRaisesRegex(RuntimeError, words):
                began = time.monotonic()
                try:
                    self.ask(mode)
                finally:
                    self.assertLess(time.monotonic() - began, 10)

    def test_loading_that_takes_too_long_is_said(self):
        self.patch(gemma, "LOADING", 1)
        with self.assertRaisesRegex(RuntimeError, "took too long to load"):
            self.ask("loading")

    @linux_only
    def test_a_missing_library_is_named(self):
        with self.assertRaisesRegex(RuntimeError, "libgomp.so.1"):
            self.ask("library")

    def test_a_program_that_cannot_start_is_said(self):
        self.patch(gemma, "_command", lambda: [str(self.folder / "missing")])
        with self.assertRaises(RuntimeError):
            self.ask("ok")

    def test_not_downloaded(self):
        self.patch(gemma, "installed", lambda: False)
        with self.assertRaises(RuntimeError):
            self.ask("ok")
        self.assertFalse(self.note.exists())

    def test_stop_works_at_once(self):
        for mode, answer in (("loading", ""), ("silent", ""), ("writing", "Install the 日本 RTP")):
            with self.subTest(mode):
                self.stop.clear()
                self.got.clear()
                self.note.unlink(missing_ok=True)
                result = []
                thread = threading.Thread(target=lambda: result.append(self.ask(mode)))
                thread.start()
                until = time.monotonic() + 10
                while not (self.got and self.got[-1] == answer if answer else self.note.exists()):
                    self.assertLess(time.monotonic(), until)
                    time.sleep(0.02)
                time.sleep(0.5)
                began = time.monotonic()
                self.stop.set()
                thread.join(10)
                self.assertLess(time.monotonic() - began, 2)
                self.assertEqual(result, [answer])

    def test_stop_before_it_starts(self):
        self.stop.set()
        self.assertEqual(self.ask("ok"), "")
        self.assertFalse(self.note.exists())

    def test_an_error_in_the_window_stops_it_too(self):
        def fail(_):
            raise KeyError("window gone")
        with mock.patch.dict(os.environ, FAKE_MODE="writing", FAKE_NOTE=str(self.note)), self.assertRaises(KeyError):
            gemma.ask("x", fail, self.stop)

    def test_it_ends_with_a_launcher_that_is_killed(self):
        code = ("import sys, threading; sys.path[:0] = [%r]; import chira_gemma as g; g.installed = lambda: True;"
                "g._command = lambda: [sys.executable, %r];"
                "threading.Thread(target=g.ask, args=('x', print, threading.Event())).start()"
                % (str(ROOT), str(self.folder / "fake.py")))
        launcher = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL,
                                    env={**os.environ, "FAKE_MODE": "writing", "FAKE_NOTE": str(self.note),
                                         "PYTHONIOENCODING": "utf-8"})       # the answer has Japanese in it
        self.addCleanup(launcher.kill)
        until = time.monotonic() + 15
        while not self.note.exists() or not self.note.read_text():
            self.assertLess(time.monotonic(), until)
            time.sleep(0.05)
        time.sleep(0.5)
        self.assertTrue(alive(json.loads(self.note.read_text())["pid"]))
        launcher.kill()
        launcher.wait()                                      # tearDown checks that the runner ended as well


if __name__ == "__main__":
    unittest.main()
