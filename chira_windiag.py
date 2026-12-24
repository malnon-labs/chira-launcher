"""Diagnose on Windows: why a game did not start or crashed, from three places Windows itself keeps.

1. How the program ended (the exit code the launcher writes into the game's log).
2. The DLLs the exe needs, looked for where Windows looks (Windows names a missing one only in a message box).
3. The event log: which program crashed, in which file, with which code.

Findings have the shape of chira_diagnose's; the texts go through tr() when they are shown.
"""
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path, PureWindowsPath

import chira_win as win
from chira_i18n import QT_TR_NOOP
from chira_platform import WINDOWS

GPU = QT_TR_NOOP("Update the graphics driver. If that doesn't help, try DirectX 11 in launch options "
                 "(Unity: '-force-d3d11', Unreal: '-dx11').")
GPU_UNITY = QT_TR_NOOP("Update the graphics driver. If that doesn't help, try '-force-d3d11' in launch options.")
GPU_UNREAL = QT_TR_NOOP("Update the graphics driver. If that doesn't help, try '-dx11' in launch options.")
VC = QT_TR_NOOP("Install Visual C++ from Microsoft, both x86 and x64: Saves & tools → Install runtimes.")
DIRECTX = QT_TR_NOOP("Install the DirectX 9 runtime from Microsoft: Saves & tools → Install runtimes.")
DOTNET = QT_TR_NOOP("Install .NET Framework from Microsoft: Saves & tools → Install runtimes.")
EXTRACT = QT_TR_NOOP("Unpack the game again: antivirus or an incomplete download may have removed the file. "
                     "Otherwise search for its name.")
DLL_ADVICE = [
    (r"d3dx9_\d+|d3dx10_\d+|d3dx11_\d+|d3dcompiler_4[0-3]|xinput1_[123]|x3daudio|xaudio2_[0-7]|xapofx|xactengine",
     DIRECTX),
    # mfc42 and msvcp60 are part of Windows itself: Microsoft's Visual C++ page does not have them
    (r"msvcp(?!60)\d+|msvcr\d+|vcruntime\d+|vcomp\d+|concrt\d+|mfc(?!42)\d+|ucrtbase", VC),
    (r"mscoree|mscorlib|clr", DOTNET),
    (r"physxloader|physxcore|physx3", QT_TR_NOOP("Install NVIDIA's PhysX System Software (old games need the "
                                               "Legacy one).")),
]

# chira_diagnose's rules that also happen on Windows but advise Linux things: title -> what to do here. Rules
# that talk about Proton, Wine or Linux and are not listed are left out.
RULE_ADVICE = {
    "GPU device lost (graphics driver crash)": GPU,
    "Unreal: GPU device lost": GPU_UNREAL,
    "Unreal: DirectX 12 crash": GPU_UNREAL,
    "Unreal: no Direct3D 11 GPU found": GPU_UNREAL,
    "Out of memory": QT_TR_NOOP("Close other heavy programs, then try lower settings."),
}
LINUX_ONLY = re.compile(r"[Pp]roton|[Ww]ine\b|winetricks|Linux|DXVK|Vulkan|PROTON_|prefix|OpenComposite")

EXIT_CODES = {
    0xC0000135: (QT_TR_NOOP("A required DLL was not found (c0000135)"),
                 QT_TR_NOOP("Start the game's exe once by double-clicking it: Windows then names the missing file."),
                 "known"),
    0xC000007B: (QT_TR_NOOP("32-bit and 64-bit files are mixed up (c000007b)"),
                 QT_TR_NOOP("Unpack the game again, then install Visual C++ and DirectX 9: Saves & tools → Install "
                            "runtimes."), "known"),
    0xC0000139: (QT_TR_NOOP("A DLL is there, but in the wrong version (c0000139)"),
                 QT_TR_NOOP("Start the game's exe once by double-clicking it: Windows then names the file. Old files next "
                            "to the exe or an old Visual C++ are common causes."), "known"),
    0xC0000142: (QT_TR_NOOP("A DLL could not start (c0000142)"),
                 QT_TR_NOOP("Restart the PC and try again. If it stays, antivirus or an overlay is a common cause."),
                 "possible"),
    0xC0000005: (QT_TR_NOOP("The game crashed (c0000005)"),
                 QT_TR_NOOP("Old games: exe → Properties → Compatibility. Japanese games: tick Japanese locale. Also "
                            "try without mods and overlays."), "possible"),
    0xC0000409: (QT_TR_NOOP("The game aborted itself (c0000409, fail-fast)"), VC, "possible"),
    0xC000001D: (QT_TR_NOOP("Crash: illegal instruction"),
                 QT_TR_NOOP("The processor may be too old for this game, or its copy protection stopped it."),
                 "possible"),
    0xE0434352: (QT_TR_NOOP("The game crashed with a .NET error"), DOTNET, "possible"),
}
MIXED = QT_TR_NOOP("Wrong kind of DLL next to the exe (32-bit / 64-bit): {0}")
CRASHED_IN = QT_TR_NOOP("Windows recorded a crash in {0} ({1})")
GPU_FILES = re.compile(r"^(nvwgf|nvoglv|nvd3d|nvgpucomp|ati|amdxx|amdxn|amdvlk|igd|igc|ig\d|d3d\d|dxgi)", re.I)
OWN_FILES = re.compile(r"^(ntdll|kernelbase|kernel32|user32)\.dll$", re.I)


def dll_advice(name):
    return next((advice for rx, advice in DLL_ADVICE if re.search(rx, name.lower())), EXTRACT)


def rule_advice(title, advice):
    """(use the rule, its advice) on Windows, for a rule of chira_diagnose.PATTERNS."""
    if title in RULE_ADVICE:
        return True, RULE_ADVICE[title]
    return not LINUX_ONLY.search(f"{title} {advice}"), advice


def _finding(template, args, advice, certainty, source, line):
    return {"title": template.format(*args) if args else template, "template": template, "args": list(args),
            "advice": advice, "certainty": certainty, "source": source, "line": line}


def exit_code(text):
    """The exit code the launcher wrote at the end of the game's log, or None (still running, or handed over)."""
    found = re.findall(r"(?m)^# exit code 0x([0-9A-F]{8})\r?$", text)
    return int(found[-1], 16) if found else None


def parse_events(xml):
    """[{"time", "program", "path", "module", "code"}] from wevtutil's events 1000 (Application Error)."""
    out = []
    for block in re.findall(r"<Event .*?</Event>", xml, re.S):
        try:
            event = ET.fromstring(re.sub(r"\sxmlns='[^']*'", "", block, count=1))
        except ET.ParseError:
            continue
        values = [d.text or "" for d in event.iterfind("EventData/Data")]
        names = {d.get("Name"): d.text or "" for d in event.iterfind("EventData/Data")}
        stamp = event.find("System/TimeCreated")
        if len(values) < 7 or stamp is None:
            continue
        try:         # always UTC, with more digits than Python reads
            when = datetime.fromisoformat(stamp.get("SystemTime", "")[:19] + "+00:00").timestamp()
        except ValueError:
            continue
        # older Windows gives the values no names: the order has always been the same
        out.append({"time": when, "program": names.get("AppName") or values[0],
                    "module": names.get("ModuleName") or values[3], "code": names.get("ExceptionCode") or values[6],
                    "path": names.get("AppPath") or (values[10] if len(values) > 10 else "")})
    return out


def read_events(limit=30):
    if not WINDOWS:
        return ""
    query = "*[System[Provider[@Name='Application Error'] and (EventID=1000)]]"
    try:
        return subprocess.run(["wevtutil", "qe", "Application", f"/c:{limit}", "/rd:true", "/f:xml", "/uni:true",
                               f"/q:{query}"], capture_output=True, timeout=20,
                              creationflags=0x08000000).stdout.decode("utf-16", "replace")
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return ""


def findings(exe, log_text="", since=None, events=None, system=None):
    """What Windows knows about the last launch of exe. since: its time (only crashes after it count)."""
    exe = Path(exe)
    out = []
    missing, wrong = win.missing_dlls(exe, system)
    for name, needed_by in missing:
        out.append(_finding(QT_TR_NOOP("Missing DLL: {0}"), [name], dll_advice(name), "known", "Game files",
                            f"{needed_by} needs {name}"))
    if wrong:
        out.append(_finding(MIXED, [", ".join(wrong[:5])], EXTRACT, "known", "Game files", ", ".join(wrong)))
    code = exit_code(log_text)
    if code in EXIT_CODES and not (code == 0xC0000135 and missing or code == 0xC000007B and wrong):
        title, advice, certainty = EXIT_CODES[code]
        out.append(_finding(title, [], advice, certainty, "Launcher log", f"exit code 0x{code:08X}"))
    folder = str(PureWindowsPath(str(exe.parent))).lower().rstrip("\\") + "\\"
    for event in parse_events(read_events() if events is None else events):
        if since is not None and event["time"] < since - 5:
            continue
        if not event["path"].lower().startswith(folder) and (event["path"] or event["program"].lower() != exe.name.lower()):
            continue
        module = event["module"]
        if GPU_FILES.match(module):
            advice = GPU
        elif OWN_FILES.match(module) or module.lower() == event["program"].lower():
            advice = EXIT_CODES[0xC0000005][1]
        else:
            advice = next((a for rx, a in DLL_ADVICE if re.search(rx, module.lower())),
                          QT_TR_NOOP("The crash happened inside this file. If it isn't part of the game, it is often "
                                     "a mod or an overlay: turn that off."))
        out.append(_finding(CRASHED_IN, [module, event["code"]], advice, "possible", "Windows event log",
                            f"{event['program']} · {module} · {event['code']}"))
        break                                   # the newest one
    return out


def system_facts():
    """Graphics card and driver, processor, memory and Windows version, from the registry."""
    import ctypes
    import platform
    import winreg

    def value(root, name):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as key:
                return str(winreg.QueryValueEx(key, name)[0]).strip()
        except OSError:
            return ""
    facts = []
    display = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\%04d"
    for i in range(8):
        name = value(display % i, "DriverDesc")
        if name:
            facts.append(f"GPU: {name}, driver {value(display % i, 'DriverVersion') or '?'}")
    memory = (ctypes.c_uint64 * 8)()                    # MEMORYSTATUSEX: size and load share the first 8 bytes
    ctypes.cast(memory, ctypes.POINTER(ctypes.c_uint32))[0] = 64
    ctypes.windll.kernel32.GlobalMemoryStatusEx(memory)
    facts.append(f"CPU: {value(r'HARDWARE\DESCRIPTION\System\CentralProcessor\0', 'ProcessorNameString') or '?'}, "
                 f"RAM: {memory[1] / 1e9:.0f} GB")
    facts.append(f"Windows: {platform.release()} ({platform.version()})")
    return facts


def code_page():
    import ctypes
    return ctypes.windll.kernel32.GetACP()


def launch_facts(log_text):
    """How the last launch ended, and whether Windows is Japanese (old Japanese games need that)."""
    code = exit_code(log_text)
    facts = [] if code is None else [f"Exit code: 0x{code:08X}"]
    return facts + [f"System code page: {code_page()} (932 = Japanese)"]


def openvr_paths():
    return Path(os.environ.get("LOCALAPPDATA", "")) / "openvr" / "openvrpaths.vrpath"
