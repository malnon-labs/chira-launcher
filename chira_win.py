"""Windows: running programs, starting and stopping them, the default browser, and what an .exe needs.

Importable on every system (the tests of the plain logic run on Linux too): Windows is only called inside the
functions that need it, through ctypes. No Qt here.
"""
import ctypes
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

from chira_platform import WINDOWS

# ----------------------------------------------------------
# Running programs
# ----------------------------------------------------------

EPOCH = 11644473600            # seconds between 1601 (Windows file times) and 1970
QUERY, TERMINATE, SYNCHRONIZE = 0x1000, 0x0001, 0x00100000
# Programs a game opens without them being part of it: a web page, a folder, a store. Neither they nor what
# they start count as the game, or Stop would close the user's browser.
NOT_PART = {"explorer.exe", "steam.exe", "steamwebhelper.exe", "conhost.exe", "openconsole.exe", "windowsterminal.exe",
            "werfault.exe", "wermgr.exe", "msedge.exe", "msedgewebview2.exe", "chrome.exe", "firefox.exe",
            "brave.exe", "opera.exe", "vivaldi.exe", "browser.exe", "librewolf.exe", "chromium.exe", "discord.exe",
            "notepad.exe", "epicgameslauncher.exe", "galaxyclient.exe"}


class Proc(NamedTuple):
    parent: int
    name: str
    path: str               # "" when Windows doesn't let us look (other users, protected programs)
    created: float          # seconds since 1970; 0 when unknown


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_void_p]
    k.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
    k.GetProcessId.argtypes = [ctypes.c_void_p]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return k


class _Entry(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("usage", ctypes.c_uint32), ("pid", ctypes.c_uint32),
                ("heap", ctypes.c_size_t), ("module", ctypes.c_uint32), ("threads", ctypes.c_uint32),
                ("parent", ctypes.c_uint32), ("priority", ctypes.c_long), ("flags", ctypes.c_uint32),
                ("name", ctypes.c_wchar * 260)]


def _created(k, handle):
    times = [ctypes.c_uint64() for _ in range(4)]
    return times[0].value / 1e7 - EPOCH if k.GetProcessTimes(handle, *map(ctypes.byref, times)) else 0.0


def created_at(pid):
    """When a program started (seconds since 1970), 0 when unknown. Works for one that just ended, too, as long
    as we hold its handle (Popen does)."""
    k = _kernel()
    handle = k.OpenProcess(QUERY, False, pid)
    if not handle:
        return 0.0
    try:
        return _created(k, handle)
    finally:
        k.CloseHandle(handle)


def processes():
    """{pid: Proc} of everything running, without this program."""
    k = _kernel()
    snapshot = k.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return {}
    found = {}
    entry = _Entry(size=ctypes.sizeof(_Entry))
    more = k.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        if entry.pid not in (0, 4, os.getpid()):
            found[entry.pid] = (entry.parent, entry.name)
        more = k.Process32NextW(snapshot, ctypes.byref(entry))
    k.CloseHandle(snapshot)
    out = {}
    for pid, (parent, name) in found.items():
        path, created = "", 0.0
        handle = k.OpenProcess(QUERY, False, pid)
        if handle:
            text, size = ctypes.create_unicode_buffer(32768), ctypes.c_uint32(32768)
            if k.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
                path = text.value
            created = _created(k, handle)
            k.CloseHandle(handle)
        out[pid] = Proc(parent, name, path, created)
    return out


def _norm(path):
    return str(PureWindowsPath(str(path))).lower()


def games_folders():
    """The user's games folders (chira_common puts the setting here)."""
    return ()


def _wide(folder):
    """A folder that holds more than one game's files (a drive, a games folder, the desktop, Downloads, Windows): there only
    programs directly in it count, or everything on the PC would be "the game"."""
    path = PureWindowsPath(str(folder))
    home = PureWindowsPath(str(Path.home()))
    wide = [home, home.parent, home / "Desktop", home / "Downloads", home / "Documents",
            PureWindowsPath(os.environ.get("ProgramFiles", r"C:\Program Files")),
            PureWindowsPath(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))]
    windows = _norm(os.environ.get("SystemRoot", r"C:\Windows"))
    low = _norm(path)
    return path == PureWindowsPath(path.anchor) or low in [_norm(w) for w in (*wide, *games_folders())] or low == windows \
        or low.startswith(windows + "\\")


class Launches:
    """What was started from here, with everything those programs started, also after the first one has ended:
    a starter exe that ends at once, or a game that unpacks itself into the temporary folder."""

    def __init__(self):
        self.families = {}                 # folder key -> {pid: created}

    def add(self, folder, pid, created):
        self.families.setdefault(_norm(folder), {})[pid] = created

    def update(self, procs):
        for key, family in list(self.families.items()):
            for pid in [p for p, created in family.items()
                        if p in procs and procs[p].created and created and abs(procs[p].created - created) > 1]:
                del family[pid]            # Windows gave the number to another program
            grew = True
            while grew:
                grew = False
                for pid, proc in procs.items():
                    if pid not in family and proc.parent in family and proc.name.lower() not in NOT_PART \
                            and proc.created >= family[proc.parent] > 0:
                        family[pid] = proc.created
                        grew = True
            if not any(pid in procs for pid in family):
                del self.families[key]

    def running(self, folder, procs):
        return {pid for pid in self.families.get(_norm(folder), ()) if pid in procs}


class Running:
    """What runs now, asked by game folder (the Windows counterpart of the {prefix: pids} dict)."""

    def __init__(self, procs=None, launches=None):
        self.procs, self.launches = procs or {}, launches or Launches()

    def get(self, folder, default=None):
        root = _norm(folder)
        wide = _wide(folder)
        inside = root if root.endswith("\\") else root + "\\"
        pids = set()
        for pid, proc in self.procs.items():
            path = proc.path.lower()
            if path.startswith(inside) and not (wide and "\\" in path[len(inside):]) \
                    and proc.name.lower() not in NOT_PART:
                pids.add(pid)
        return pids | self.launches.running(folder, self.procs) or (set() if default is None else default)

    def values(self):
        return [set(self.procs)]


LAUNCHES = Launches()


def running():
    procs = processes()
    LAUNCHES.update(procs)
    return Running(procs, LAUNCHES)


# ----------------------------------------------------------
# Starting and stopping
# ----------------------------------------------------------

def clean_environ(environ, bundle):
    """The installed copy (PyInstaller) puts its own folder on PATH and points Qt's variables into it. A game
    must not get those: it would load our Qt or C++ runtime instead of its own."""
    if not bundle:
        return environ
    inside = lambda p: _norm(p) == _norm(bundle) or _norm(p).startswith(_norm(bundle) + "\\")   # noqa: E731
    path = environ.get("PATH", "")
    environ["PATH"] = ";".join(p for p in path.split(";") if p and not inside(p.strip('"')))
    for key in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QML_IMPORT_PATH"):
        if key in environ and inside(environ[key]):
            del environ[key]
    return environ


def release_dll_folder():
    """The installed copy searches its own folder for DLLs, and every program it starts would inherit that."""
    if WINDOWS and getattr(sys, "frozen", False):
        ctypes.WinDLL("kernel32").SetDllDirectoryW(None)
        clean_environ(os.environ, getattr(sys, "_MEIPASS", ""))


class Elevated:
    """A program started through Windows' "allow this app to make changes" question; enough of Popen for us."""

    def __init__(self, handle):
        self.handle = handle
        self.pid = _kernel().GetProcessId(handle)
        self.returncode = None

    def poll(self):
        if self.returncode is None:
            code = ctypes.c_uint32()
            k = ctypes.WinDLL("kernel32")
            k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            if k.WaitForSingleObject(self.handle, 0) == 0 and k.GetExitCodeProcess(self.handle, ctypes.byref(code)):
                self.returncode = code.value
        return self.returncode


class _Execute(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("mask", ctypes.c_uint32), ("window", ctypes.c_void_p),
                ("verb", ctypes.c_wchar_p), ("file", ctypes.c_wchar_p), ("parameters", ctypes.c_wchar_p),
                ("folder", ctypes.c_wchar_p), ("show", ctypes.c_int), ("instance", ctypes.c_void_p),
                ("ids", ctypes.c_void_p), ("cls", ctypes.c_wchar_p), ("key", ctypes.c_void_p),
                ("hotkey", ctypes.c_uint32), ("icon", ctypes.c_void_p), ("process", ctypes.c_void_p)]


def start_elevated(command, cwd):
    """Start a program that asks for administrator rights. Raises OSError (also when the user says no)."""
    info = _Execute(size=ctypes.sizeof(_Execute), mask=0x40 | 0x400, verb="runas", file=command[0],
                    parameters=subprocess.list2cmdline(command[1:]), folder=str(cwd), show=1)
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    if not shell.ShellExecuteExW(ctypes.byref(info)) or not info.process:
        raise ctypes.WinError(ctypes.get_last_error())
    return Elevated(info.process)


def start(command, folder, **popen):
    """Popen for a game or tool, remembered under its folder. A program that needs administrator rights
    (WinError 740) is started again with Windows' own question; it gets no environment and no log then."""
    before = time.time()
    try:
        # not Chira's own error mode: Windows' "x.dll was not found" window must show, like from the Explorer
        proc = subprocess.Popen(command, creationflags=0x04000000 if WINDOWS else 0, **popen)
    except OSError as error:
        if getattr(error, "winerror", None) != 740:
            raise
        proc = start_elevated(command, popen.get("cwd") or ".")
    LAUNCHES.add(folder, proc.pid, created_at(proc.pid) or before)
    return proc


def open_log(path):
    """A new text file for a program's output. On Windows it can be renamed while the program still has it open,
    as on Linux: a tool still running must not keep the next launch from starting a log."""
    if not WINDOWS:
        return open(path, "w", encoding="utf-8")
    import msvcrt
    k = _kernel()
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                              ctypes.c_uint32, ctypes.c_void_p]
    k.CreateFileW.restype = ctypes.c_void_p
    # GENERIC_WRITE; shared for reading, writing and renaming; CREATE_ALWAYS; a normal file
    handle = k.CreateFileW(str(path), 0x40000000, 7, None, 2, 0x80, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    return open(msvcrt.open_osfhandle(handle, os.O_WRONLY), "w", encoding="utf-8")


def close_windows(pids):
    """Ask the programs to close, like a click on their window's X."""
    user = ctypes.WinDLL("user32")
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]

    def each(window, _):
        pid = ctypes.c_uint32()
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value in pids and user.IsWindowVisible(window):
            user.PostMessageW(window, 0x0010, None, None)          # WM_CLOSE
        return 1
    user.EnumWindows(kind(each), None)


def window_pids():
    """The pids of the programs with a window on the desktop (minimised ones count)."""
    user = ctypes.WinDLL("user32")
    kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
    user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user.IsWindowVisible.argtypes = [ctypes.c_void_p]
    found = set()

    def each(window, _):
        if user.IsWindowVisible(window):
            pid = ctypes.c_uint32()
            user.GetWindowThreadProcessId(window, ctypes.byref(pid))
            found.add(pid.value)
        return 1
    user.EnumWindows(kind(each), None)
    return found


def terminate(pids):
    """End the programs. Returns the pids Windows refused (they run as administrator)."""
    k = _kernel()
    refused = set()
    for pid in pids:
        handle = k.OpenProcess(TERMINATE, False, pid)
        if handle:
            if not k.TerminateProcess(handle, 1) and ctypes.get_last_error() == 5:
                refused.add(pid)
            k.CloseHandle(handle)
        elif ctypes.get_last_error() == 5:
            refused.add(pid)
    return refused


def no_window():
    """Popen arguments for console programs: without them a black window flashes up on Windows."""
    return {"creationflags": 0x08000000} if WINDOWS else {}


def system_tar():
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe")


def seven_zip():
    """7-Zip as its installer leaves it: not on PATH."""
    if not WINDOWS:
        return None
    for key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        path = Path(os.environ.get(key) or "C:/") / "7-Zip" / "7z.exe"
        if path.is_file():
            return str(path)
    return None


def documents():
    """The user's Documents folder, which OneDrive often moves."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                                                      r"\User Shell Folders") as key:
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
    except OSError:
        return Path.home() / "Documents"


# ----------------------------------------------------------
# The default browser
# ----------------------------------------------------------

def browser_exe():
    """The .exe of the default browser, or None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                      r"\UrlAssociations\https\UserChoice") as key:
            choice = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, choice + r"\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0]
    except OSError:
        return None
    match = re.match(r'\s*(?:"([^"]+)"|(\S+))', command)
    path = Path(match.group(1) or match.group(2)) if match else None
    return path if path and path.is_file() else None


# ----------------------------------------------------------
# What an .exe needs (for Diagnose)
# ----------------------------------------------------------

MACHINES = {0x14c: 32, 0x8664: 64}


def pe_imports(path):
    """(32, 64 or None, [DLL names]) of a Windows program. Raises OSError / ValueError when it isn't one."""
    with open(path, "rb") as f:
        head = f.read(4096)
        if head[:2] != b"MZ" or len(head) < 64:
            raise ValueError("not a Windows program")
        pe = struct.unpack_from("<I", head, 0x3C)[0]
        f.seek(pe)
        head = f.read(4096)
        if head[:4] != b"PE\0\0" or len(head) < 264:
            raise ValueError("not a Windows program")
        machine, count, optional = struct.unpack_from("<HH12xH", head, 4)
        plus = struct.unpack_from("<H", head, 24)[0] == 0x20B
        table = struct.unpack_from("<I", head, 24 + (112 if plus else 96) + 8)[0]          # the import table
        sections = []
        for i in range(min(count, 96)):
            at = 24 + optional + i * 40
            if at + 40 > len(head):
                break
            size, address, raw, offset = struct.unpack_from("<IIII", head, at + 8)
            sections.append((address, max(size, raw), offset))

        def read(address, length):
            for start, size, offset in sections:
                if start <= address < start + size:
                    f.seek(offset + address - start)
                    return f.read(length)
            return b""
        names = []
        while table and len(names) < 500:
            row = read(table, 20)
            if len(row) < 20 or not struct.unpack_from("<I", row, 12)[0]:
                break
            name = read(struct.unpack_from("<I", row, 12)[0], 260).split(b"\0")[0]
            names.append(name.decode("latin-1"))
            table += 20
    return MACHINES.get(machine), names


def _file_in(folder, name):
    """folder/name whatever the letter case, or None."""
    path = Path(folder) / name
    if path.is_file():
        return path
    if not WINDOWS:
        try:
            return next((p for p in Path(folder).iterdir() if p.name.lower() == name.lower() and p.is_file()), None)
        except OSError:
            pass
    return None


def system_folders(bits):
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    system = root / ("SysWOW64" if bits == 32 and (root / "SysWOW64").is_dir() else "System32")
    return [system, root / "System", root]


# Visual C++ 2005 and 2008 (and .NET-era MFC) load from WinSxS or a manifest's own folder, not from the search path
SIDE_BY_SIDE = re.compile(r"(msvc[rpm]|mfcm?|atl|vcomp)(80|90)u?d?\.dll|mfc[89]0[a-z]{3}\.dll", re.I)


def missing_dlls(exe, system=None):
    """([(dll, the file that needs it)], [dll of the wrong bitness]) of what Windows can't load when exe starts:
    its DLLs and those of the DLLs next to it, looked for where Windows looks."""
    exe = Path(exe)
    try:
        bits, _ = pe_imports(exe)
    except (OSError, ValueError, struct.error):
        return [], []
    folders = system_folders(bits) if system is None else list(system)
    folders += [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    missing, wrong, seen, todo = [], [], {exe.name.lower()}, [exe]
    while todo:
        file = todo.pop()
        try:
            _, names = pe_imports(file)
        except (OSError, ValueError, struct.error):
            continue
        for name in names:
            low = name.lower()
            if low in seen or low.startswith(("api-ms-win-", "ext-ms-")) or SIDE_BY_SIDE.fullmatch(low):
                # the first two are part of Windows
                continue
            seen.add(low)
            own = _file_in(exe.parent, name)
            if own:
                try:
                    if pe_imports(own)[0] not in (bits, None):
                        wrong.append(own.name)
                        continue
                except (OSError, ValueError, struct.error):
                    pass
                todo.append(own)
            elif not any(_file_in(f, name) for f in folders):
                missing.append((name, file.name))
    return missing, wrong
