"""Time the CPU-side hot paths of Chira Launcher on fake libraries of 50, 500 and 2000 games.

    QT_QPA_PLATFORM=offscreen python tests/bench/bench_hotpaths.py            # all sizes, ~15 min
    python tests/bench/bench_hotpaths.py --sizes 50 500 --repeat 3            # quicker
    python tests/bench/bench_hotpaths.py --json results.json                  # also save the numbers

No network, no Wine, no display: everything runs in a throwaway HOME with offscreen Qt. Each library size runs
in its own Python process, so memory numbers do not mix. Not part of the unit tests (the file name does not
start with test_), and it changes nothing in the app.

What it builds, per size N: N fake game folders (ten engine layouts, dummy .exe files with a minimal PE
header, engine marker files, one game in ten an "unknown engine" with an 8 MB sparse exe), covers for four
games in five (JPEG and PNG, four shapes), a fake Wine prefix with save folders. Fixed-size inputs (not tied to
N): a synthetic Ludusavi-style manifest of 20 000 games and synthetic Proton logs of 2 MB and 40 MB.

Times are medians of --repeat runs (wall clock, time.perf_counter). Memory is the process RSS from
/proc/self/status: the growth during a step and the peak. Disk reads come from the page cache after the
first run (warm cache), so these are CPU-side numbers; a cold disk or a network mount is slower.
"""
import argparse
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIZES = (50, 500, 2000)
WORDS_A = ("Amber", "Quiet", "Silver", "Hollow", "Crimson", "Distant", "Little", "Northern", "Clockwork",
           "Paper", "Sunken", "Velvet", "Iron", "Lunar", "Wandering", "Frozen", "Golden", "Hidden")
WORDS_B = ("Harbor", "Lantern", "Garden", "Tower", "Voyage", "Orchard", "Station", "Kingdom", "Atlas",
           "Meadow", "Signal", "Forge", "Archive", "Canyon", "Bakery", "Lighthouse", "Circuit", "Festival")


# ----------------------------------------------------------
# Helpers
# ----------------------------------------------------------

def rss_kb(field="VmRSS"):
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith(field + ":"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


def timed(fn, repeat, setup=None):
    """(median seconds, RSS growth in MB during the first run, last result)."""
    times, grow, result = [], None, None
    for i in range(repeat):
        if setup:
            setup()
        before = rss_kb()
        t = time.perf_counter()
        result = fn()
        times.append(time.perf_counter() - t)
        if i == 0:
            grow = (rss_kb() - before) / 1024
    return statistics.median(times), grow, result


def pe_bytes(machine=0x8664, size=4096, extra=b""):
    """A minimal PE file: MZ, e_lfanew, PE\\0\\0, a COFF header and a PE32+ optional header with empty
    data directories. Enough for architecture() and is_dotnet()."""
    mz = bytearray(b"MZ" + b"\0" * 0x3A + (0x80).to_bytes(4, "little"))
    mz += b"\0" * (0x80 - len(mz))
    magic = 0x20B if machine == 0x8664 else 0x10B
    opt_size = 240 if magic == 0x20B else 224
    coff = machine.to_bytes(2, "little") + (1).to_bytes(2, "little") + b"\0" * 12 \
        + opt_size.to_bytes(2, "little") + (0x22).to_bytes(2, "little")
    opt = magic.to_bytes(2, "little") + b"\0" * (opt_size - 2)
    data = bytes(mz) + b"PE\0\0" + coff + opt + extra
    return data + b"\0" * max(0, size - len(data))


def write(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    path.write_bytes(data)


def title(i):
    rnd = random.Random(i)
    return f"{rnd.choice(WORDS_A)} {rnd.choice(WORDS_B)} {i}"


ENGINES = ("unity_mono", "unity_il2cpp", "rpgmv", "renpy", "kirikiri", "godot", "unreal", "wolf",
           "unknown", "gamemaker")


def make_game(folder, i):
    """One fake game; returns its main exe."""
    kind = ENGINES[i % len(ENGINES)]
    name = title(i)
    stem = name.replace(" ", "")
    d = folder / f"{name} v1.{i % 7}"
    exe = d / f"{stem}.exe"
    write(exe, pe_bytes(0x8664 if i % 3 else 0x014C))
    write(d / "redist" / "vc_redist.x64.exe", pe_bytes())                   # skipped folder
    if kind == "unity_mono":
        write(d / "UnityPlayer.dll", b"MZ")
        write(d / "UnityCrashHandler64.exe", pe_bytes())
        write(d / f"{stem}_Data" / "globalgamemanagers", b"\0" * 64)
        write(d / f"{stem}_Data" / "Managed" / "Assembly-CSharp.dll", b"MZ" + b"\0" * 2000)
        write(d / f"{stem}_Data" / "app.info", f"Example Studio\n{name}\n")
    elif kind == "unity_il2cpp":
        write(d / "UnityPlayer.dll", b"MZ")
        write(d / "GameAssembly.dll", b"MZ")
        write(d / f"{stem}_Data" / "il2cpp_data" / "Metadata" / "global-metadata.dat", b"\xaf\x1b" + b"\0" * 65536)
    elif kind == "rpgmv":
        write(d / "www" / "js" / "rpg_core.js", "// core\n")
        write(d / "www" / "save" / "file1.rpgsave", "x")
    elif kind == "renpy":
        (d / "renpy").mkdir(parents=True, exist_ok=True)
        write(d / "game" / "options.rpy", f'define config.save_directory = "{stem}-1234567890"\n')
        (d / "lib" / "py3-windows-x86_64").mkdir(parents=True, exist_ok=True)
    elif kind == "kirikiri":
        write(d / "data.xp3", b"XP3\r\n")
    elif kind == "godot":
        write(d / f"{stem}.pck", b"GDPC" + b"\0" * 100)
    elif kind == "unreal":
        (d / "Engine" / "Binaries").mkdir(parents=True, exist_ok=True)
        write(d / stem / "Binaries" / "Win64" / f"{stem}-Win64-Shipping.exe", pe_bytes())
        write(d / "Manifest_NonUFSFiles_Win64.txt", "x")
    elif kind == "wolf":
        write(d / "Data.wolf", b"\0" * 32)
    elif kind == "unknown":
        write(d / "SDL2.dll", b"MZ")
        with open(exe, "r+b") as f:                    # 8 MB, sparse: the engine check reads all of it
            f.truncate(8 << 20)
    elif kind == "gamemaker":
        write(d / "data.win", b"FORM")
    return exe


def make_cover_templates(out):
    """Four cover files (JPEG/PNG, four shapes); returns their paths."""
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
    shapes = [(600, 900, "JPG"), (1280, 720, "JPG"), (460, 215, "PNG"), (1920, 1080, "PNG")]
    paths = []
    for n, (w, h, fmt) in enumerate(shapes):
        img = QImage(w, h, QImage.Format_RGB32)
        p = QPainter(img)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0, QColor.fromHsl(40 * n, 160, 120))
        grad.setColorAt(1, QColor.fromHsl(40 * n + 120, 120, 60))
        p.fillRect(img.rect(), grad)
        rnd = random.Random(n)
        for _ in range(60):
            p.fillRect(rnd.randrange(w), rnd.randrange(h), rnd.randrange(10, 200), rnd.randrange(10, 200),
                       QColor.fromHsl(rnd.randrange(360), 140, rnd.randrange(40, 200)))
        p.end()
        path = out / f"cover{n}.{fmt.lower()}"
        img.save(str(path), fmt, 85)
        paths.append(path)
    return paths


def make_manifest(path, games=20000):
    """A Ludusavi-like manifest (same YAML shape the parser reads)."""
    rnd = random.Random(7)
    lines = ["---"]
    for i in range(games):
        name = f"{rnd.choice(WORDS_A)} {rnd.choice(WORDS_B)} Manifest {i}"
        lines.append(f"{name}:")
        lines.append("  files:")
        lines.append(f"    <winAppData>/{name.replace(' ', '')}/saves:")
        lines.append("      tags:")
        lines.append("        - save")
        lines.append("      when:")
        lines.append("        - os: windows")
        if i % 3 == 0:
            lines.append(f"    <base>/config.ini:")
            lines.append("      tags:")
            lines.append("        - config")
        lines.append("  installDir:")
        lines.append(f"    {name}: {{}}")
        if i % 2 == 0:
            lines.append("  steam:")
            lines.append(f"    id: {100000 + i}")
        lines.append("  launch:")
        lines.append(f"    <base>/{name.replace(' ', '')}.exe:")
        lines.append("      - when:")
        lines.append("          - os: windows")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_log(path, mb, crash=True):
    """A Proton-style log: fixme/trace spam, some err lines, a page fault near the end."""
    rnd = random.Random(mb)
    spam = ["{t:.3f}:0024:0028:fixme:d3d:wined3d_guess_card No card selector available for GL vendor.\n",
            "{t:.3f}:0024:0030:trace:seh:dispatch_exception code=c0000005 flags=0 addr=000000014000ABCD\n",
            "{t:.3f}:0024:0028:warn:debugstr:OutputDebugStringA \"loading asset 1234\"\n",
            "{t:.3f}:0024:0028:err:module:import_dll Library MSVCP140.dll (which is needed by L\"C:\\\\x.dll\") not found\n",
            "{t:.3f}:0024:0028:fixme:ntdll:NtQuerySystemInformation info_class SYSTEM_PERFORMANCE_INFORMATION\n"]
    target = mb << 20
    t = 0.0
    with open(path, "w", encoding="utf-8") as f:
        written = 0
        while written < target:
            t += 0.001
            line = spam[rnd.randrange(len(spam))].format(t=t)
            f.write(line)
            written += len(line)
        if crash:
            f.write(f"{t:.3f}:0024:0028:err:seh:NtRaiseException Unhandled exception code c0000005\n")
            f.write("wine: Unhandled page fault on read access to 0000000000000000 at address 000000014000ABCD\n")


# ----------------------------------------------------------
# One library size, in its own process
# ----------------------------------------------------------

def run_size(n, repeat, work):
    home = work / "home"
    os.environ["HOME"] = str(home)
    os.environ.pop("XDG_CONFIG_HOME", None)
    os.environ.pop("XDG_DATA_HOME", None)
    os.environ.pop("XDG_CACHE_HOME", None)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(ROOT))
    res = {"size": n, "steps": {}, "notes": []}
    steps = res["steps"]

    def note(key, sec, grow=None, **extra):
        steps[key] = {"s": sec, "rss_mb": grow, **extra}

    rss0 = rss_kb()
    t = time.perf_counter()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import importlib.util
    spec = importlib.util.spec_from_file_location("chira_launcher_bench", ROOT / "launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    note("import (in-process, once)", time.perf_counter() - t, (rss_kb() - rss0) / 1024)
    import chira_library as lib
    import chira_engines as engines
    import chira_common as common
    import chira_savepaths as savepaths
    from PySide6.QtCore import QSize

    # no network or setup wizard in a benchmark
    launcher.covers._get = lambda *a, **k: (_ for _ in ()).throw(OSError("no network in benchmark"))
    launcher.set_bridge(launcher.Bridge())

    # ---- build the fake world (not timed into the totals)
    t = time.perf_counter()
    games_root = home / "Games"
    games_root.mkdir(parents=True, exist_ok=True)
    from chira_settings import P
    P.data["games_dirs"] = [str(games_root)]             # groups = the "Collection NNN" folders
    P.data["setup_done"] = True
    exes = []
    for i in range(n):
        group = games_root / f"Collection {i // 25:03d}"
        exes.append(make_game(group, i))
    templates = make_cover_templates(work)
    build_s = time.perf_counter() - t
    res["notes"].append(f"world built in {build_s:.1f} s")

    # ---- scan
    sec, grow, found = timed(lambda: lib.scan_folder(games_root), repeat)
    note("scan_folder", sec, grow, games=len(found))
    best = [exes_[0] for _, exes_ in found]

    # ---- engine detection (all games)
    sec, grow, infos = timed(lambda: [engines.detect(e) for e in best], repeat)
    note("engines.detect (all games)", sec, grow)
    known = [e for e, info in zip(best, infos) if info["known"]]
    unknown = [e for e, info in zip(best, infos) if not info["known"]]
    sec2, _, _ = timed(lambda: [engines.detect(e) for e in known], repeat)
    note("  of which: known engines", sec2, None, games=len(known))
    sec3, _, _ = timed(lambda: [engines.detect(e) for e in unknown], repeat)
    note("  of which: unknown (reads 8 MB exe)", sec3, None, games=len(unknown))

    # ---- library add + save + load
    def add_all():
        library = lib.Library()
        library.games.clear()
        for e, info in zip(best, infos):
            entry = library.add(e, engine=info["engine"], save=False)
            entry["last_played"] = time.time() - random.Random(str(e)).randrange(1, 10 ** 7)
            entry["tags"] = [random.Random(str(e)).choice(["rpg", "puzzle", "visual-novel", "action"])]
        library.save()
        return library
    sec, grow, library = timed(add_all, repeat)
    note("library add (names) + save JSON", sec, grow)
    sec, grow, _ = timed(lib.Library, repeat)
    note("library load JSON", sec, grow)

    # ---- covers: four games in five
    with_cover = [e for i, e in enumerate(best) if i % 5]
    for i, e in enumerate(with_cover):
        dst = lib.cover_path(e)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(templates[i % len(templates)], dst)
        except OSError:
            shutil.copy(templates[i % len(templates)], dst)

    # ---- the main window
    rss_w = rss_kb()
    t = time.perf_counter()
    w = launcher.Launcher()
    note("Launcher() window build (incl. first grid)", time.perf_counter() - t, (rss_kb() - rss_w) / 1024)
    w.auto_covers = lambda *a, **k: None
    w.resize(1400, 900)
    w.show()
    app.processEvents()
    lw = w.library_list
    cards_btn = next(b for b in w.view_group.buttons() if b.property("view") == "cards")
    list_btn = next(b for b in w.view_group.buttons() if b.property("view") != "cards")

    def refresh_cold():
        w.icons.clear()
        w.refresh_library()

    cards_btn.setChecked(True)
    sec, grow, _ = timed(w.refresh_library, repeat, setup=lambda: w.icons.clear())
    note("grid rebuild, cards, cold icon cache", sec, grow, items=lw.count())
    sec, grow, _ = timed(w.refresh_library, repeat)
    note("grid rebuild, cards, warm icon cache", sec, grow)

    def type_search():
        w.search_edit.clear()
        for text in ("a", "am", "amb"):          # each keystroke rebuilds the grid
            w.search_edit.setText(text)
        w.search_edit.clear()
    sec, grow, _ = timed(type_search, repeat)
    note("search: type 3 letters + clear (4 rebuilds)", sec, grow)

    combo = w.sort_combo

    def sort_cycle():
        for key in ("name", "engine", "played"):
            combo.setCurrentIndex(combo.findData(key))
    sec, grow, _ = timed(sort_cycle, repeat)
    note("sort: name, engine, played (3 rebuilds)", sec, grow)

    sec, grow, _ = timed(lambda: (lw.viewport().grab(), app.processEvents()), repeat,
                         setup=lambda: w.library_list.itemDelegate().scaled.clear()
                         if hasattr(w.library_list.itemDelegate(), "scaled") else None)
    note("paint visible cards (1400x900)", sec, grow)

    list_btn.setChecked(True)
    sec, grow, _ = timed(w.refresh_library, repeat, setup=lambda: w.icons.clear())
    note("grid rebuild, list view, cold icon cache", sec, grow)
    cards_btn.setChecked(True)

    # ---- cover/icon work alone
    size = QSize(320, 180)
    covers_ = [lib.cover_path(e) for e in with_cover]
    sec, grow, _ = timed(lambda: [common.cover_fill_icon(c, size) for c in covers_], repeat)
    note("cover_fill_icon (all covers, 320x180)", sec, grow, covers=len(covers_))
    sec, grow, _ = timed(lambda: [common.cover_icon(c, size) for c in covers_], repeat)
    note("cover_icon (all covers, 320x180)", sec, grow)
    no_cover = [e for i, e in enumerate(best) if not i % 5]
    sec, grow, _ = timed(lambda: [common.placeholder_icon(e.stem, size) for e in no_cover], repeat)
    note("placeholder_icon (games without cover)", sec, grow, games=len(no_cover))

    # ---- save-path lookup (manifest lookups for all games, full locate() for up to 50)
    prefix = home / "pfx" / "drive_c" / "users" / "steamuser"
    appdata = prefix / "AppData"
    for i, e in enumerate(best[:200]):
        write(appdata / "Roaming" / e.parent.name.replace(" ", "") / "save1.sav", "x")
    (prefix / "Documents").mkdir(parents=True, exist_ok=True)
    sample = [library.get(e) for e in best[:50]]
    sec, grow, _ = timed(lambda: [savepaths.locate(en, appdata, use_manifest=False) for en in sample], repeat)
    note("savepaths.locate, no manifest (50 games)", sec, grow, games=len(sample))

    res["peak_rss_mb"] = rss_kb("VmHWM") / 1024
    res["notes"].append(f"items in the grid: {lw.count()}")
    w.close()
    return res


# ----------------------------------------------------------
# Fixed-size work: manifest, logs, image decoders
# ----------------------------------------------------------

def run_fixed(repeat, work):
    home = work / "home"
    os.environ["HOME"] = str(home)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(ROOT))
    res = {"size": "fixed", "steps": {}, "notes": []}
    steps = res["steps"]

    def note(key, sec, grow=None, **extra):
        steps[key] = {"s": sec, "rss_mb": grow, **extra}

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])      # noqa: F841
    import chira_savepaths as savepaths
    import chira_diagnose as diagnose
    import chira_covers as covers
    covers._get = lambda *a, **k: (_ for _ in ()).throw(OSError("no network in benchmark"))

    manifest = work / "manifest.yaml"
    make_manifest(manifest)
    text = manifest.read_text(encoding="utf-8")
    res["notes"].append(f"manifest: {len(text) / 1e6:.1f} MB, 20000 games")
    sec, grow, index = timed(lambda: savepaths.build_index(text.splitlines()), repeat)
    note("manifest parse + index (20000 games)", sec, grow, names=len(index["names"]))
    blob = json.dumps(index, ensure_ascii=False)
    sec, grow, _ = timed(lambda: json.loads(blob), repeat)
    note("manifest index JSON load (cached index)", sec, grow, mb=round(len(blob) / 1e6, 1))
    names = [f"Quiet Harbor Manifest {i}" for i in range(0, 20000, 10)]
    sec, _, _ = timed(lambda: [savepaths.manifest_entry(index, [nm]) for nm in names], repeat)
    note("manifest_entry lookups (2000)", sec)

    # The real layout: the launcher's own log <name>.log, Proton's log in the folder <name>/steam-<id>.log.
    # The game sits deep enough that the "logs near the game" search does not find these files.
    exe = work / "g1" / "g2" / "g3" / "g4" / "game" / "Game.exe"
    write(exe, pe_bytes())
    prefix = work / "pfx"
    (prefix / "drive_c").mkdir(parents=True, exist_ok=True)
    for mb in (2, 40):
        logs = work / f"logs-{mb}"
        game_log = logs / "Game.log"
        write(game_log, time.strftime("# %Y-%m-%d %H:%M:%S\n") + "launching Game.exe\n")
        proton_log = logs / "Game" / "steam-12345.log"
        proton_log.parent.mkdir(parents=True, exist_ok=True)
        make_log(proton_log, mb)
        sec, grow, out = timed(lambda: diagnose.analyze(exe, prefix, "Unity Mono", game_log=game_log), repeat)
        note(f"diagnose.analyze, {mb} MB Proton log", sec, grow, findings=len(out.get("findings", [])),
             logs=len(out.get("logs", [])))
        sec, _, data = timed(lambda: diagnose.read_log(proton_log), repeat)
        note(f"  of which: read_log ({len(data) / 1e6:.0f} MB text)", sec)

    # image decoders: the same 1920x1080 cover to a 320x180 thumbnail, 50 times. QPixmap(path) keeps loaded
    # files in QPixmapCache, so the cache is cleared before each load: every load is a real decode.
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QImage, QImageReader, QPixmap, QPixmapCache
    src = work / "big.jpg"
    img = QImage(str(make_cover_templates(work)[3]))       # the 1920x1080 cover, re-saved as JPEG
    img.save(str(src), "JPG", 85)
    target = QSize(320, 180)

    def qt_pixmap():
        for _ in range(50):
            QPixmapCache.clear()
            QPixmap(str(src)).scaled(target, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)

    def qt_reader():
        for _ in range(50):
            r = QImageReader(str(src))
            r.setScaledSize(target)
            r.read()
    thumb = work / "thumb.jpg"                              # what a disk thumbnail cache would hold
    img.scaled(480, 270, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(str(thumb), "JPG", 90)
    png = make_cover_templates(work)[3]

    def qt_png():
        for _ in range(50):
            QPixmapCache.clear()
            QPixmap(str(png)).scaled(target, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)

    def qt_thumb():
        for _ in range(50):
            QPixmapCache.clear()
            QPixmap(str(thumb)).scaled(target, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    sec, _, _ = timed(qt_pixmap, repeat)
    note("decode+scale 1920x1080 JPEG x50: QPixmap + scaled (as the app does)", sec)
    sec, _, _ = timed(qt_png, repeat)
    note("decode+scale 1920x1080 PNG x50: QPixmap + scaled (as the app does)", sec)
    sec, _, _ = timed(qt_thumb, repeat)
    note("decode+scale 480x270 JPEG thumbnail x50 (a thumbnail cache)", sec)
    sec, _, _ = timed(qt_reader, repeat)
    note("decode+scale 1920x1080 JPEG x50: QImageReader.setScaledSize", sec)
    try:
        from PIL import Image

        def pillow():
            for _ in range(50):
                with Image.open(src) as im:
                    im.draft("RGB", (320, 180))
                    im.thumbnail((320, 180))
        sec, _, _ = timed(pillow, repeat)
        note("decode+scale 1920x1080 JPEG x50: Pillow draft + thumbnail", sec)
    except ImportError:
        res["notes"].append("Pillow not installed: Pillow comparison skipped (Pillow is not an app dependency)")
    res["peak_rss_mb"] = rss_kb("VmHWM") / 1024
    return res


def import_time(repeat, work):
    """Start-up imports in a fresh interpreter: wall time and the -X importtime top list."""
    env = {**os.environ, "HOME": str(work / "home"), "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"}
    (work / "home").mkdir(parents=True, exist_ok=True)
    code = ("import sys; sys.path.insert(0, %r); import importlib.util as u; "
            "s = u.spec_from_file_location('l', %r); m = u.module_from_spec(s); s.loader.exec_module(m)"
            % (str(ROOT), str(ROOT / "launcher.py")))
    base, full = [], []
    for _ in range(repeat):
        t = time.perf_counter()
        subprocess.run([sys.executable, "-c", "pass"], env=env, check=True)
        base.append(time.perf_counter() - t)
        t = time.perf_counter()
        subprocess.run([sys.executable, "-c", code], env=env, check=True)
        full.append(time.perf_counter() - t)
    out = subprocess.run([sys.executable, "-X", "importtime", "-c", code], env=env, capture_output=True,
                         text=True).stderr
    rows = []
    for line in out.splitlines():
        m = re.match(r"import time:\s+(\d+) \|\s+(\d+) \|(\s*)(\S+)", line)
        if m:
            rows.append((int(m.group(2)), len(m.group(3)), m.group(4)))
    # the biggest imports: Qt modules and the app's own modules (cumulative, so they overlap)
    top = [(name, us / 1e6) for us, indent, name in rows
           if name.startswith(("PySide6.", "shiboken6", "chira_")) or indent <= 1]
    top.sort(key=lambda r: -r[1])
    return {"python_bare_s": statistics.median(base), "import_launcher_s": statistics.median(full),
            "top_level_imports": top[:15]}


# ----------------------------------------------------------
# Report
# ----------------------------------------------------------

def print_table(res):
    print(f"\n== {res['size']} {'games' if res['size'] != 'fixed' else 'inputs'}")
    total = sum(v["s"] for k, v in res["steps"].items() if not k.startswith("  "))
    for k, v in res["steps"].items():
        share = "" if k.startswith("  ") else f"{100 * v['s'] / total:5.1f}%"
        mem = f"{v['rss_mb']:+7.1f} MB" if v.get("rss_mb") is not None else " " * 10
        extra = ", ".join(f"{a}={b}" for a, b in v.items() if a not in ("s", "rss_mb"))
        print(f"  {k:<58} {v['s'] * 1000:9.1f} ms {share:>6} {mem}  {extra}")
    print(f"  {'total of top-level steps':<58} {total * 1000:9.1f} ms")
    print(f"  peak RSS {res.get('peak_rss_mb', 0):.0f} MB; " + "; ".join(res["notes"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sizes", type=int, nargs="*", default=list(SIZES))
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--json", help="also write the results here")
    ap.add_argument("--one", help=argparse.SUPPRESS)          # internal: one size (or "fixed") in this process
    ap.add_argument("--work", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.one:
        work = Path(args.work)
        res = run_fixed(args.repeat, work) if args.one == "fixed" else run_size(int(args.one), args.repeat, work)
        print("RESULT " + json.dumps(res))
        return

    results = {"python": sys.version.split()[0], "repeat": args.repeat}
    try:
        import PySide6
        results["pyside6"] = PySide6.__version__
    except ImportError:
        sys.exit("PySide6 is needed: pip install -r requirements.txt")
    with tempfile.TemporaryDirectory(prefix="chira-bench-") as tmp:
        tmp = Path(tmp)
        results["startup"] = import_time(args.repeat, tmp / "imports")
        s = results["startup"]
        print(f"== start-up: bare python {s['python_bare_s'] * 1000:.0f} ms, "
              f"python + import launcher {s['import_launcher_s'] * 1000:.0f} ms")
        for name, sec in s["top_level_imports"]:
            print(f"  {name:<40} {sec * 1000:8.1f} ms (cumulative)")
        runs = []
        for one in ["fixed"] + [str(n) for n in args.sizes]:
            work = tmp / f"run-{one}"
            work.mkdir()
            env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"}
            proc = subprocess.run([sys.executable, __file__, "--one", one, "--work", str(work),
                                   "--repeat", str(args.repeat)], env=env, capture_output=True, text=True)
            line = next((x for x in proc.stdout.splitlines() if x.startswith("RESULT ")), None)
            if proc.returncode or not line:
                print(f"\n== {one}: FAILED\n{proc.stderr[-3000:]}")
                continue
            res = json.loads(line[7:])
            runs.append(res)
            print_table(res)
        results["runs"] = runs
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
