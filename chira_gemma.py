"""Ask AI with Gemma on the user's own graphics card: one small model Chira downloads when asked. No Qt here.

Two pinned files go into Chira's data folder: the model, and llama.cpp's server, which runs it. The server is
started for one answer only and ended right after it, because a game needs the video memory.
"""
import ctypes
import errno
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import tarfile
import threading
import time
import urllib.request
import zipfile
from collections import deque
from pathlib import Path
from typing import NamedTuple

import chira_launchcore  # noqa: F401  (takes the AppImage's own libraries out of os.environ, the server must not get them)
import chira_win as win
from chira_i18n import tr
from chira_platform import WINDOWS
from chira_settings import DATA_DIR


class File(NamedTuple):
    url: str
    size: int
    sha256: str


NAME = "Gemma 4 E2B"
OFFERED = not WINDOWS                    # the Windows half is written but untested on a real PC: planned for 0.4.1
MODEL = "chira/gemma-4-e2b"
BUILD = "b13665"
MODEL_FILE = File("https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF/resolve/0314792d7f1f7e229411f620751375812bb9faf2/"
                  "gemma-4-E2B-it-Q4_K_M.gguf", 3106738272,
                  "740185b21d22ceb83a11c3aa62ad5842ef32c70f6096d756bbee85a1e4ec34b8")
_RELEASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/llama-{BUILD}-bin-"
RUNNER_FILE = (File(_RELEASE + "win-vulkan-x64.zip", 31157494,
                    "c34fe372c6ff1917e379fdc6a6a1577e1fd833064efb4731f43ce807aa79ebd0") if WINDOWS else
               File(_RELEASE + "ubuntu-vulkan-x64.tar.gz", 29495018,
                    "dfc8faf7ad3012a9581e442bfd2ec9c890e0038b8425d03b6dfe49b72a27b2cb"))
DOWNLOAD_BYTES = MODEL_FILE.size + RUNNER_FILE.size
SPARE = 300_000_000                       # disk space beyond the download: the unpacked server, and some air
ENOUGH = 7 << 29                          # 3.5 GiB: 4 GB cards run it (measured: 1.8 GB in use), and may report a little less
SERVER = "llama-server.exe" if WINDOWS else "llama-server"
# The part of the release that answers need; the rest is other programs. On Linux the libraries ask for each other
# as lib….so.1, which are links in the archive and become plain files here.
NEEDED = re.compile(r"(llama-server|ggml(-base|-vulkan|-cpu-\w+)?|llama|llama-common|llama-server-impl|mtmd|libomp)\.dll"
                    r"|llama-server\.exe|LICENSE[\w-]*" if WINDOWS else
                    r"llama-server|LICENSE|libllama-server-impl\.so|libggml-(vulkan|cpu-\w+)\.so"
                    r"|lib(ggml|ggml-base|llama|llama-common|mtmd)\.so\.1")
UA = {"User-Agent": "chira-launcher"}
SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
VC_RUNTIME = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
VC_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


# ----------------------------------------------------------
# The graphics card
# ----------------------------------------------------------

DRM = Path("/sys/class/drm")
PCI_IDS = (Path("/usr/share/hwdata/pci.ids"), Path("/usr/share/misc/pci.ids"))
VENDORS = {"1002": "AMD", "10de": "NVIDIA", "8086": "Intel"}


def gpu():
    """{"name", "vram"} of the strongest graphics card with memory of its own, or None. vram is 0 when its size is
    not known: such a card comes before one that is known to be too weak."""
    try:
        cards = _windows_cards() if WINDOWS else _linux_cards()
    except OSError:
        cards = []
    return max(cards, key=lambda card: (card["vram"] >= ENOUGH, not card["vram"], card["vram"]), default=None)


def problem(card):
    """"" when the card can run the model, "none" without one, "weak" when it has too little memory. A size that is not
    known is no reason against it: the server says it when the model does not fit."""
    if not card:
        return "none"
    return "weak" if 0 < card["vram"] < ENOUGH else ""


def _read(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _linux_cards():
    cards, nvidia = [], False
    for card in sorted(DRM.glob("card*")) if DRM.is_dir() else ():
        if not re.fullmatch(r"card\d+", card.name):
            continue                                         # card1-DP-1: a connector
        device = card / "device"
        vendor, model = (_read(device / name).removeprefix("0x") for name in ("vendor", "device"))
        address = re.fullmatch(r"[0-9a-f]+:([0-9a-f]+):.*", device.resolve().name)
        if vendor not in VENDORS or (vendor == "8086" and (not address or int(address[1], 16) == 0)):
            continue                                         # Intel's built-in graphics are always on bus 0
        nvidia |= vendor == "10de"
        cards.append({"name": _pci_name(vendor, model),
                      "vram": int(_read(device / "mem_info_vram_total") or 0) or _window(device)})
    return cards + (_nvidia_smi() if nvidia else [])


def _window(device):
    """The biggest part of the card's memory the processor can reach. All of it with Resizable BAR (Intel Arc needs
    that). Without, it is only 256 MB, which says nothing: 0."""
    sizes = [0]
    for line in _read(device / "resource").splitlines()[:6]:
        start, end, _flags = (int(x, 16) for x in line.split())
        sizes.append(end - start + 1 if end else 0)
    return max(sizes) if max(sizes) > 256 << 20 else 0


def _pci_name(vendor, model):
    for path in PCI_IDS:
        block = re.search(rf"(?m)^{vendor}  .*\n((?:[\t#].*\n)*)", _read(path) + "\n")
        found = block and re.search(rf"(?m)^\t{model}  (.*)$", block[1])
        if found:
            short = re.search(r"\[(.+)\]", found[1])
            return f"{VENDORS[vendor]} {short[1] if short else found[1]}"
    return VENDORS[vendor]


def _nvidia_smi():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, errors="replace", timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = re.findall(r"(?m)^(.+), (\d+)$", out)
    return [{"name": name, "vram": int(size) << 20} for name, size in found]


def _windows_cards():
    """From the registry. It also keeps cards that were taken out, so Windows is asked which ones are there."""
    import winreg as reg
    display = "{4d36e968-e325-11ce-bfc1-08002be10318}"
    system = r"SYSTEM\CurrentControlSet"

    def value(key, name):
        try:
            return reg.QueryValueEx(key, name)[0]
        except OSError:
            return ""

    def children(path):
        try:
            with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, path) as key:
                return [reg.EnumKey(key, i) for i in range(reg.QueryInfoKey(key)[0])]
        except OSError:
            return []
    cards = []
    for model in children(system + r"\Enum\PCI"):
        for one in children(rf"{system}\Enum\PCI\{model}"):
            try:
                with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, rf"{system}\Enum\PCI\{model}\{one}") as key:
                    driver, place = str(value(key, "Driver")), str(value(key, "LocationInformation"))
                if not driver.lower().startswith(display) or not _is_there(rf"PCI\{model}\{one}"):
                    continue
                if "VEN_8086" in model.upper() and re.search(r"\(0,\d+,\d+\)$", place):
                    continue                                 # Intel's built-in graphics are always on bus 0
                with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, rf"{system}\Control\Class\{driver}") as key:
                    name, size = value(key, "DriverDesc"), value(key, "HardwareInformation.qwMemorySize")
            except OSError:
                continue
            size = int.from_bytes(size, "little") if isinstance(size, bytes) else size or 0
            cards.append({"name": str(name) or "GPU", "vram": size})
    return cards


def _is_there(device):
    node = ctypes.c_uint32()
    return ctypes.WinDLL("cfgmgr32").CM_Locate_DevNodeW(ctypes.byref(node), ctypes.c_wchar_p(device), 0) == 0


# ----------------------------------------------------------
# The download
# ----------------------------------------------------------

class _Cancelled(Exception):
    pass


def folder():
    return DATA_DIR / "gemma"


def model_path():
    return folder() / "gemma-4-E2B-it-Q4_K_M.gguf"


def runner_path():
    return folder() / f"llama-{BUILD}"


def _staged_runner():
    return folder() / f"llama-{BUILD}.new"


def _archive():
    return folder() / f"llama-{BUILD}.archive"


def _part(path):
    return path.with_name(path.name + ".part")


def _has_model():
    try:
        return model_path().stat().st_size == MODEL_FILE.size
    except OSError:
        return False


def _has_runner():
    return (runner_path() / SERVER).is_file()


def installed():
    return _has_model() and _has_runner()


def _runners():
    """The server's folders, also those of other versions of Chira and unfinished ones."""
    return [p for p in folder().glob("llama-b*") if re.fullmatch(r"llama-b\d+(\.new)?", p.name)]


def _pieces_left():
    """What an unfinished download left behind."""
    return [p for p in folder().glob("llama-b*") if re.fullmatch(r"llama-b\d+\.archive(\.part)?", p.name)] + [
        p for p in [_part(model_path())] if p.exists()]


def left_over():
    """Whether there is anything to delete, also when it is not enough to run."""
    return model_path().exists() or bool(_runners() or _pieces_left())


def _check_runtime():
    """The server needs Microsoft's runtime. Chira brings its own copy, which other programs do not see."""
    if WINDOWS and not all((SYSTEM32 / name).is_file() for name in VC_RUNTIME):
        raise RuntimeError(tr("{name} needs Microsoft's Visual C++ Redistributable (x64). Install it from {url} and try "
                              "again.").format(name=NAME, url=VC_URL))


def _no_space(need):
    return RuntimeError(tr("Not enough free disk space: {need} GB are needed in {folder}.").format(
        need=f"{need / 1e9:.1f}", folder=folder()))


def _needed():
    """Bytes of free disk space for what is still missing."""
    need = 0 if _has_runner() else RUNNER_FILE.size + SPARE
    if not _has_model():
        part = _part(model_path())
        need += max(0, MODEL_FILE.size - (part.stat().st_size if part.is_file() else 0)) + SPARE
    return need


def _check_space():
    need = _needed()
    place = next(p for p in (folder(), *folder().parents) if p.exists())
    if need and shutil.disk_usage(place).free < need:
        raise _no_space(need)


def _fetch(file, path, report, stop):
    """Download file to path, checked. What an earlier try left as path.part is used again."""
    part = _part(path)
    sha, have = hashlib.sha256(), 0

    def add(chunk):
        nonlocal have
        if stop.is_set():
            raise _Cancelled
        sha.update(chunk)
        have += len(chunk)
        report(have)
    with open(part, "ab+") as out:
        if out.tell() > file.size:
            out.truncate(0)
        out.seek(0)
        while chunk := out.read(1 << 20):
            add(chunk)
        if have < file.size:
            request = urllib.request.Request(file.url, headers={**UA, **({"Range": f"bytes={have}-"} if have else {})})
            with urllib.request.urlopen(request, timeout=30) as answer:
                if have and answer.status != 206:            # it sends the whole file again
                    out.truncate(0)
                    sha, have = hashlib.sha256(), 0
                while have <= file.size and (chunk := answer.read1(1 << 18)):
                    add(chunk)
                    out.write(chunk)
            if have < file.size:
                raise ConnectionError(tr("the connection was closed"))
        out.flush()
        os.fsync(out.fileno())
    if have != file.size or sha.hexdigest() != file.sha256:
        part.unlink()
        raise RuntimeError(tr("The download was damaged (checksum mismatch). Please try again."))
    part.replace(path)


def unpack(archive, target):
    """The needed files of the release, without its folders: no name or link in it can lead outside target."""
    target.mkdir(parents=True)

    def write(name, source):
        with source, open(target / name, "wb") as out:
            shutil.copyfileobj(source, out)
    if WINDOWS:
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
                if NEEDED.fullmatch(name):
                    write(name, z.open(info))
        return
    with tarfile.open(archive) as t:
        for info in t.getmembers():
            name = info.name.rsplit("/", 1)[-1]
            if NEEDED.fullmatch(name) and (info.isfile() or info.issym()):
                write(name, t.extractfile(info))             # for a link: the file in the archive it points to
    (target / SERVER).chmod(0o755)


def _install_runner(report, stop):
    archive = _archive()
    _fetch(RUNNER_FILE, archive, report, stop)
    # not a tempfile folder: on Windows its tight permissions would stay after the move
    staged = _staged_runner()
    delete_runner(staged)
    try:
        unpack(archive, staged)
        delete_runner(runner_path())
        if runner_path().exists():                           # it holds a file that is not ours: that one stays
            for file in sorted(staged.iterdir(), key=lambda p: p.name == SERVER):    # with the server it counts as ready
                file.replace(runner_path() / file.name)
            staged.rmdir()
        else:
            staged.replace(runner_path())
    except BaseException:
        delete_runner(staged)
        raise
    archive.unlink()


def download(progress, stop):
    """Get what is missing. True when it is ready, False when cancelled (then nothing half-done is kept). A
    RuntimeError says what went wrong; the next call goes on with what is already there."""
    said = 0.0

    def report(done):
        nonlocal said
        if done == DOWNLOAD_BYTES or time.monotonic() - said > 0.1:
            said = time.monotonic()
            progress(done, DOWNLOAD_BYTES)
    try:
        if stop.is_set():
            raise _Cancelled
        _check_runtime()
        _check_space()
        folder().mkdir(parents=True, exist_ok=True)
        if not _has_runner():
            _install_runner(report, stop)
        if not _has_model():
            _fetch(MODEL_FILE, model_path(), lambda done: report(RUNNER_FILE.size + done), stop)
        progress(DOWNLOAD_BYTES, DOWNLOAD_BYTES)
        return True
    except _Cancelled:
        _delete(everything=not _has_model())
        return False
    except (OSError, http.client.HTTPException, tarfile.TarError, zipfile.BadZipFile, EOFError) as error:
        if getattr(error, "errno", None) == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112):
            raise _no_space(_needed()) from None
        raise RuntimeError(tr("The download broke off ({error}). Try again: it goes on where it stopped.").format(
            error=error)) from None


def delete_runner(path):
    """Delete the server's folder: the files Chira puts there, nothing else."""
    if path.is_symlink():
        path.unlink()
        return
    if path.is_dir():
        for file in list(path.iterdir()):
            if NEEDED.fullmatch(file.name):
                file.unlink()
        _drop_if_empty(path)


def _drop_if_empty(path):
    try:
        path.rmdir()
    except OSError:                                          # not there, or it holds something that is not ours
        pass


def _delete(everything):
    for path in _pieces_left() + ([model_path()] if everything else []):
        path.unlink(missing_ok=True)
    for path in _runners() if everything else [_staged_runner()]:
        delete_runner(path)
    _drop_if_empty(folder())


def remove():
    """Delete what was downloaded, and only that."""
    try:
        _delete(everything=True)
    except OSError as error:
        raise RuntimeError(tr("{name} could not be deleted: {error}").format(name=NAME, error=error)) from None


# ----------------------------------------------------------
# One answer
# ----------------------------------------------------------

LOADING = 300                             # seconds a slow disk may take to load the model
# Seconds without a word from the server. The first answer waits for the graphics driver to compile the model's shaders,
# in silence: 72 s with an RTX 4060 and a fast processor. The driver keeps them, the next answer starts after 3 s.
SILENCE = 900


def _command():
    # Port 0: the system picks a free one, and the log says which. All layers on the graphics card. 16384 tokens hold
    # the longest report with its search results. Without "--reasoning off" some answers were only English planning.
    return [str(runner_path() / SERVER), "-m", str(model_path()), "--host", "127.0.0.1", "--port", "0", "--no-ui",
            "--offline", "-c", "16384", "-np", "1", "-ngl", "99", "--reasoning", "off", "-lv", "4"]


class _JobLimits(ctypes.Structure):       # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("working_set", ctypes.c_size_t * 2),
                ("processes", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32 * 2),
                ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


def _start(key):
    """(the running server, what to close afterwards). It ends together with Chira, also when Chira is killed."""
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("LLAMA_", "GGML_"))}
    env["LLAMA_API_KEY"] = key            # not in the command line: every user of the PC can read that
    options = dict(env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if not WINDOWS:
        prctl, parent = ctypes.PyDLL(None).prctl, os.getpid()

        def with_chira():                 # bound to this thread, and that one waits in ask() until the server is gone
            prctl(1, signal.SIGKILL)      # PR_SET_PDEATHSIG
            if os.getppid() != parent:
                os._exit(1)
        return subprocess.Popen(_command(), preexec_fn=with_chira, **options), lambda: None
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ctypes.c_void_p
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    job = k.CreateJobObjectW(None, None)
    limits = _JobLimits(flags=0x2000)     # KILL_ON_JOB_CLOSE, and Windows closes it when Chira ends
    if not job or not k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        proc = subprocess.Popen(_command(), **options, **win.no_window())
        if not k.AssignProcessToJobObject(job, int(proc._handle)):
            error = ctypes.WinError(ctypes.get_last_error())
            proc.kill()
            proc.wait()
            raise error
    except OSError:
        k.CloseHandle(job)
        raise
    return proc, lambda: k.CloseHandle(job)


def _no_card():
    return RuntimeError(tr("{name} found no graphics card it can use (it needs Vulkan). A newer graphics driver may "
                           "help.").format(name=NAME))


def _why(log):
    """The reason in the server's last lines, as a sentence."""
    text = "\n".join(log)
    library = re.search(r"error while loading shared libraries: ([^\s:]+)", text)
    if library:
        return tr("{name} needs the system library {library}. Install it with your package manager.").format(
            name=NAME, library=library[1])
    if re.search(r"OutOfDeviceMemory|OutOfHostMemory|failed to allocate|unable to allocate|memory allocation of size",
                 text, re.I):
        return tr("There is not enough free video memory for {name}. Close other programs and try again.").format(
            name=NAME)
    errors = re.findall(r"(?m)^[\d.]+ E (.*)", text) or [line for line in log if line.strip()][-1:] or ["?"]
    return tr("{name} stopped unexpectedly: {error}").format(name=NAME, error=errors[0].strip()[:300])


def _loaded(proc, log):
    """Read the server's log until the model is loaded. Returns its port."""
    card = on_card = False
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip()
        log.append(line)
        card = card or bool(re.search(r"\s- Vulkan\d+ :", line))
        if "system_info:" in line and not card:
            raise _no_card()
        layers = re.search(r"offloaded (\d+)/(\d+) layers to GPU", line)
        if layers:
            on_card = layers[1] == layers[2]
        port = re.search(r"listening on http://[^\s:]+:(\d+)", line)
        if port:
            if not on_card:                                  # never quietly on the processor
                raise _no_card()
            return int(port[1])
    raise RuntimeError(_why(log))


def cut_off():
    return tr("The answer became too long and was cut off, so it is not complete. Please try again.")


def _pieces(port, key, text):
    """The answer, piece by piece."""
    body = {"messages": [{"role": "user", "content": text}], "stream": True, "temperature": 0.2, "max_tokens": 2048}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=SILENCE)
    try:
        connection.request("POST", "/v1/chat/completions", json.dumps(body).encode(),
                           {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        answer = connection.getresponse()
        if answer.status != 200:
            raw = answer.read(2000).decode("utf-8", "replace")
            try:
                raise RuntimeError(json.loads(raw)["error"]["message"])
            except (ValueError, KeyError, TypeError):
                raise RuntimeError(raw or f"HTTP {answer.status} {answer.reason}") from None
        for line in answer:
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                return
            part = json.loads(data)
            if part.get("error"):
                raise RuntimeError(part["error"].get("message") or str(part["error"]))
            for choice in part.get("choices") or ():
                if piece := (choice.get("delta") or {}).get("content"):
                    yield piece
                if choice.get("finish_reason") == "length":
                    raise RuntimeError(cut_off())
        raise ConnectionError("the answer ended early")
    finally:
        connection.close()


def ask(text, on_text, stop):
    """The model's answer. on_text gets the answer so far as it grows; stop is a threading.Event and works at once,
    also while the model loads. The server and its video memory are gone when this returns."""
    if not installed():
        raise RuntimeError(tr("{name} is not downloaded yet.").format(name=NAME))
    if stop.is_set():
        return ""
    _check_runtime()
    key, out, log = secrets.token_hex(32), "", deque(maxlen=300)
    try:
        proc, close = _start(key)
    except OSError as error:
        raise RuntimeError(tr("{name} could not be started: {error}").format(name=NAME, error=error)) from None
    loaded, finished, too_slow = threading.Event(), threading.Event(), threading.Event()

    def watch():                          # ending the server also ends every wait for it below
        until = time.monotonic() + LOADING
        while not finished.wait(0.1):
            if not loaded.is_set() and time.monotonic() > until:
                too_slow.set()
            if stop.is_set() or too_slow.is_set():
                proc.kill()
                return
    threading.Thread(target=watch, daemon=True).start()
    reader = None
    try:
        port = _loaded(proc, log)
        loaded.set()
        # a full pipe would stop the server
        reader = threading.Thread(target=lambda: log.extend(x.decode("utf-8", "replace").rstrip() for x in proc.stdout),
                                  daemon=True)
        reader.start()
        for piece in _pieces(port, key, text):
            out += piece
            on_text(out)
        if not out.strip() and not stop.is_set():
            raise RuntimeError(tr("{name} gave no answer. Please try again.").format(name=NAME))
        return out
    except (RuntimeError, OSError, http.client.HTTPException, ValueError) as error:
        if stop.is_set():
            return out
        if too_slow.is_set():
            raise RuntimeError(tr("{name} took too long to load. Please try again.").format(name=NAME)) from None
        if isinstance(error, RuntimeError):
            raise
        proc.kill()
        if reader:
            reader.join(5)
        raise RuntimeError(_why(log)) from None
    finally:
        finished.set()
        proc.kill()
        proc.wait()
        if reader:
            reader.join(5)
        proc.stdout.close()
        close()
