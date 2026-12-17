# Code health review, December 2026

A report on Chira Launcher 0.2.0 (main at `87014a1`). It covers speed, memory, where another language would
help, and bugs found along the way. Nothing in the app was changed. The only code added is a benchmark script,
`tests/bench/bench_hotpaths.py`.

The rule for the "Code health pass" is: measure first, rewrite in another language only where measurement
shows Python is the bottleneck, and write down the measured gain before deciding. (`docs/ROADMAP.md` is not in
the repository at this commit, so the rule is taken from the review brief.)

The review ran in a cloud container: no screen, no GPU, no Wine or Proton, no real games. Everything below is
marked **measured** (timed here, on synthetic data) or **estimate** (worked out from the code or from a
measurement of something close). The last section lists what must be checked on a real machine.

## Short version

- **The slow part is covers, not Python.** With 2000 games the window takes 8.6 s to open. About 95 % of that
  is Qt decoding every full-size cover file and scaling it, on the GUI thread, before the window shows. Qt does
  this in C++. Rust would not make it faster. Decoding only the visible cards, at the size they are drawn, and
  keeping small thumbnails on disk would (measured: 0.9 ms to load a thumbnail against 9-10 ms for the full
  cover).
- **One place where Python itself is the bottleneck: the log analysis behind Diagnose.** A 40 MB Proton log
  takes 3.9 s, almost all of it Python's `re` module and the per-line loop. A Rust prototype did the same
  regex work 18 times faster (155 ms against 2.75 s, same matches). Python-side changes should be tried first;
  they can get part of the way.
- **Nothing else is worth moving to Rust or C++.** Folder scan: 0.1 s for 2000 games. PE header checks: a few
  bytes per exe. Manifest parsing: 0.3 s once a month in a worker thread.
- **A full rewrite would not pay off.** See the verdict below.
- **Bugs:** one high-severity data-loss bug ("Delete the game files" can trash a whole Downloads folder), a
  path-traversal bug in Undo Unity install, a browser argument injection, and a start-up crash on a damaged
  settings file. All are listed with file and line.

## 1. Sources

What was read before the code review, and what was taken from each.

| Source | What it gave |
|---|---|
| [Adam Johnson: profile and improve import time](https://adamj.eu/tech/2023/03/02/django-profile-and-improve-import-time/), [tuna](https://github.com/nschloe/tuna) | `python -X importtime` lists self and cumulative import time per module; tuna draws it as a tree. Used for the start-up numbers. |
| [py-spy README](https://raw.githubusercontent.com/benfred/py-spy/master/README.md) | Sampling profiler that attaches to a running app without changing it; `--native` also shows C/C++ frames (Qt). The right tool for the real-machine steps, where cProfile's overhead would distort GUI timings. |
| [Python `profiling.sampling` (3.15)](https://docs.python.org/3/library/profiling.sampling.html) | A sampling profiler in the standard library from Python 3.15. Not usable on 3.12/3.13 yet. |
| [QListView docs](https://doc.qt.io/qt-6.5/qlistview.html), [Qt forum on large QListViews](https://forum.qt.io/post/529223), [QTBUG-69109](https://bugreports.qt.io/browse/QTBUG-69109), [QTBUG-108575](https://bugreports-test.qt.io/browse/QTBUG-108575) | For many items: `uniformItemSizes`, batched layout, a fast `data()`. IconMode with many items has known slow paths. A model only produces data for rows that are painted, while QListWidget holds every item up front. |
| [Qt wiki: Loading large images](https://wiki.qt.io/LoadingLargeImages), [QPixmapCache docs](https://doc.qt.io/QT-6/qpixmapcache.html) | `QImageReader.setScaledSize` lets the JPEG decoder scale while decoding (less work, less memory). QPixmapCache works on the GUI thread only and is small by default; QImage can be made in worker threads. `QPixmap(path)` itself goes through QPixmapCache (this mattered for the benchmark). |
| [PyO3 guide: building and distribution](https://docs.rs/crate/pyo3/0.29.2/source/guide/src/building-and-distribution.md), [maturin](https://github.com/PyO3/maturin) | A PyO3 module built with the `abi3-py312` feature gives one wheel for Python 3.12 and later. maturin builds manylinux wheels. Free-threaded Python needs `abi3t`. |
| [PEP 471](https://peps.python.org/pep-0471/) | `os.walk` uses `os.scandir` since 3.5: no extra stat per entry for the file type. Gains were 3-5x on Linux at the time; the app already benefits. |
| [jwalk](https://github.com/Byron/jwalk), [walkbench](https://github.com/freaky/walkbench) | Parallel Rust walkers help on deep trees with many folders and a cold disk; walkdir is the simple single-thread choice. Gains are a few times, not orders of magnitude, and depend on the disk. |
| [Pillow 7.0 release notes (thumbnail, draft)](https://pillow.readthedocs.io/en/stable/releasenotes/7.0.0.html) | `draft()` makes libjpeg decode at 1/2, 1/4 or 1/8 size; `thumbnail()` uses it. The same idea as Qt's `setScaledSize`. |
| [fast_image_resize](https://github.com/cykooz/fast_image_resize) | SIMD resizing in Rust, faster than the `image` crate's resize. Resizing is not where the time goes here (decoding is), so not needed. |
| [PE format (Microsoft)](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format) | MZ header, `e_lfanew` at 0x3C, `PE\0\0`, COFF Machine (0x14c x86, 0x8664 x64), optional header magic 0x10b/0x20b, data directory 14 = CLI header. Used for the fake exes; the app's parser reads only these few bytes. |
| [PyInstaller issue 6447](https://github.com/pyinstaller/pyinstaller/issues/6447), [pyside6-deploy](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html) | PySide6 on Linux pulls in QtQml and its plugins even when unused; excluding unused Qt modules is the main way to shrink a PySide6 bundle. |
| [Qt: CXX-Qt vs Qt Bridge for Rust](https://www.qt.io/blog/rust-bindings-cxx-qt-vs-qt-bridge), [Slint: making Slint desktop-ready (Oct 2025)](https://www.slint.dev/blog/making-slint-desktop-ready) | Rust + Qt bindings are maintained but young and QML-centred (no QWidgets). Slint's own team still lists desktop gaps (for example keyboard shortcuts). Input for the rewrite verdict. |

## 2. Test suite

Command: `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests` (Python 3.13.18, PySide6 6.12.1).

- **First run, after `pip install -r requirements.txt` only:** 143 tests ran, 5 errors, 1 skipped. All 5
  errors are the same cause: `ImportError: libEGL.so.1` when importing `PySide6.QtGui` or `QtWidgets`. The
  container has no EGL/GL libraries. This is the environment, not the code. The modules `test_icons`,
  `test_launcher_gui` and `test_nav` could not load at all.
- **After installing the system libraries Qt needs** (`libegl1 libgl1 libxkbcommon0 libfontconfig1
  libdbus-1-3`): **208 tests, all OK, 1 skipped**, in 112 s.
- The skipped test is `test_library.Storage.test_save_error_reported`: it makes a folder read-only and expects a
  save to fail, but the container runs as root, so the folder stays writable. It skips itself on purpose.
- No test was changed, skipped or weakened.
- The suite ran on Python 3.13, not 3.12. One finding below (B4) behaves differently on 3.12.

Suggestion for CONTRIBUTING.md: name the system packages a headless machine needs for the GUI tests.

## 3. Measurements

### How

`tests/bench/bench_hotpaths.py` builds a throwaway HOME with N fake games (N = 50, 500, 2000), then times the
app's own functions in offscreen Qt. No network. Each N runs in its own process.

- Fake games: ten engine layouts (Unity Mono and IL2CPP, RPG Maker MV, Ren'Py, KiriKiri, Godot, Unreal, Wolf
  RPG, GameMaker, and an unknown engine), 25 games per group folder, a `redist/` folder with a skipped exe.
  Exes have a minimal PE header. One game in ten has an unknown engine and an 8 MB exe (sparse file), which
  makes detection read the whole exe, as the app does for real unknown games.
- Covers for four games in five: 600x900 JPEG, 1280x720 JPEG, 460x215 PNG, 1920x1080 PNG.
- Fixed inputs: a manifest in Ludusavi's YAML shape with 20 000 games (6.4 MB), and Proton-style logs of 2 MB
  and 40 MB (fixme spam, `err:` lines, a page fault at the end), laid out the way the app stores them.
- Times are medians of 5 runs, wall clock. Memory is RSS growth during the first run, and the peak RSS of the
  process. Files are in the page cache after the first run, so these are CPU-side numbers. A cold disk, a slow
  HDD or a network mount will be slower.
- Hardware: a 4-core cloud container. Absolute numbers will differ on a desktop; the ratios matter more.

Run it with `python tests/bench/bench_hotpaths.py` (about 15 minutes; `--sizes 50 500 --repeat 3` is quicker).

### Start-up imports (measured)

| What | Time |
|---|---|
| Bare `python -c pass` | 13 ms |
| Python + import `launcher.py` (fresh process) | 334 ms |
| of which `chira_common` and everything it imports (cumulative) | 173 ms |
| `chira_theme` (cumulative, mostly loading QtGui) | 66 ms |
| `PySide6.QtCore` + shiboken6 | 49 ms |
| `chira_dialogs` / `chira_covers` / `chira_ui_library` | 31 / 23 / 21 ms |

Imports are about a third of a second. Most of it is loading Qt, which any Qt app pays. `chira_common` imports
all twelve feature modules (covers, diagnose, opencode, protondl, saves...) up front; making those lazy would
save an **estimated** 50-80 ms. Not a priority.

### Library size steps (measured, medians)

| Step | 50 games | 500 games | 2000 games | Share at 2000 |
|---|---:|---:|---:|---:|
| `scan_folder` | 2 ms | 23 ms | 102 ms | 0.2 % |
| `engines.detect`, all games | 128 ms | 1.18 s | 4.51 s | 9.3 % |
| - games with a known engine | 8 ms | 82 ms | 343 ms | |
| - unknown engine (8 MB exe read) | 118 ms | 1.16 s | 4.60 s | |
| Library add (names) + save JSON | 7 ms | 62 ms | 248 ms | 0.5 % |
| Library load JSON | 0.1 ms | 1 ms | 6 ms | 0.0 % |
| **`Launcher()` window build, incl. first grid** | 340 ms | 2.30 s | **8.65 s** | 17.7 % |
| Grid rebuild, cards, cold icon cache | 245 ms | 2.27 s | 8.82 s | 18.1 % |
| Grid rebuild, cards, warm icon cache | 4 ms | 33 ms | 152 ms | 0.3 % |
| Search: 3 letters + clear (4 rebuilds) | 13 ms | 88 ms | 444 ms | 0.9 % |
| Sort: name, engine, played (3 rebuilds) | 15 ms | 91 ms | 421 ms | 0.9 % |
| Paint visible cards (1400x900) | 12 ms | 25 ms | 44 ms | 0.1 % |
| Grid rebuild, list view, cold icon cache | 207 ms | 2.14 s | 8.56 s | 17.6 % |
| `cover_fill_icon`, all covers | 199 ms | 2.01 s | 8.35 s | 17.1 % |
| `cover_icon`, all covers | 204 ms | 1.89 s | 7.97 s | 16.4 % |
| `placeholder_icon`, games without a cover | 1 ms | 12 ms | 54 ms | 0.1 % |
| `savepaths.locate`, no manifest, 50 games | 78 ms | 232 ms | 241 ms | 0.5 % |
| Peak RSS of the process | 153 MB | 455 MB | 1395 MB | |

"Share" is the step's part of the sum of all top-level rows. The rows overlap on purpose (the window build
includes a grid rebuild, which includes the cover work), so read the share as "how big", not as a budget.

What the numbers say:

- **Covers dominate.** A cold grid build at 2000 games is 8.8 s; with the icon cache warm it is 0.15 s. So about
  98 % of a cold build is making icons. Each cover costs about 5 ms on average (`cover_fill_icon`: 8.35 s for
  1600 covers). This happens when the window opens, when the card size slider moves (the icon cache is
  cleared on a size change, chira_ui_library.py:627), and when switching between card and list view.
- **Everything is linear in library size.** No step grows faster than N. That is good: nothing is O(n²) on
  these paths (but see the cover fetch note in section 4).
- **A warm rebuild is cheap but happens on every key.** 111 ms per keystroke at 2000 games: noticeable, not
  bad. The search box has no debounce (launcher.py:400).
- **Detection cost is the unknown-engine exe read.** Known engines take 0.19 ms per game. An unknown engine
  costs 23 ms per 8 MB exe, because the exe is read whole and searched for engine strings. A real unknown
  game with a 40 MB exe would be about 115 ms (**estimate**, linear). This is disk and memory bandwidth plus
  `bytes.__contains__`, which is C. Not a Python problem.
- **Scan is fast.** 51 µs per game. A Rust walker could not save more than 0.1 s at 2000 games.
- **Memory.** Peak RSS grows about 0.6 MB per game. At 2000 games the peak was 1.4 GB. About 0.37 GB of that
  is the benchmark's own list of 1600 test icons (320x180 RGBA, 230 KB each); the rest is the app: Qt, the
  window, its icon cache (up to 2000 icons) and the card delegate's cache of up to 600 re-scaled pixmaps. RSS is
  a high-water mark, so freed pixmaps may still count. On a HiDPI screen icons have four times the pixels
  (**estimate**, not testable here).

### Fixed-size work (measured, medians)

| Step | Time | RSS growth |
|---|---:|---:|
| Manifest parse + index, 20 000 games, 6.4 MB | 312 ms | +28 MB |
| Load the cached index JSON (4.2 MB) | 23 ms | |
| 2000 manifest lookups | 4 ms | |
| `diagnose.analyze`, 2 MB Proton log | 473 ms | +4 MB |
| **`diagnose.analyze`, 40 MB Proton log** (17 MB read: head + tail) | **3.86 s** | |
| - of which reading the file | 9 ms | |
| Decode + scale 1920x1080 JPEG to 320x180, x50: `QPixmap` + `scaled` (as the app does) | 438 ms (8.8 ms each) | |
| Same, 1920x1080 PNG | 506 ms (10.1 ms each) | |
| Same JPEG with `QImageReader.setScaledSize` | 115 ms (2.3 ms each) | |
| Same JPEG with Pillow `draft` + `thumbnail` | 123 ms (2.5 ms each) | |
| Load a 480x270 JPEG thumbnail and scale, x50 | 46 ms (0.9 ms each) | |

The real Ludusavi manifest is about 18 MB, so its parse is about 0.9 s (**estimate**, linear). It runs once a
month in a worker thread.

### Where the 3.9 s of log analysis goes (measured, single runs, 40 MB log)

| Part | Time |
|---|---:|
| ~35 `PATTERNS` regexes, each over the whole 17 MB text | 1.25 s |
| Per-line loop: `ERROR_RX` and `NOISE_RX` on 187 000 lines | 1.45 s |
| `clean_line` (about 12 `re.sub` per call, called twice per kept line) | about 1 s |
| `grep` for fatal events (external GNU grep) | 3 ms |
| `find_loop` | 133 ms |

Experiments, done outside the app (the app was not changed):

- **Python, cache `clean_line`** on the line without its Proton `time:pid:tid:` prefix: 3.77 s to 2.91 s
  (-23 %), same findings.
- **Python, one `ERROR_RX` pass over the whole text** instead of per line: no gain on this log (2.90 s against
  2.75 s for the same subset of work).
- **GNU grep with `ERROR_RX`** over the whole 40 MB file: 0.2 s. The app already calls grep for fatal events.
- **Rust helper binary** (`regex` crate) doing the same `PATTERNS` scan and per-line filter on the same text:
  **155 ms including process start and file read, against 2753 ms in Python: 18x.** Same match counts (37 393
  pattern hits, 37 394 candidate lines). All of the app's patterns compiled unchanged in Rust's regex syntax.
  The stripped binary was 1.9 MB.

## 4. Python-side optimisations, ranked

Gain = expected effect on what the user feels. Effort: S (hours), M (a day or two), L (more).

| # | Change | Expected gain | Effort | Risk |
|---|---|---|---|---|
| 1 | **Make covers lazy.** Build the grid without icons; let the delegate ask for an icon when a card is painted; decode in a worker with `QImageReader.setScaledSize` to the card size; turn the `QImage` into a `QPixmap` on the GUI thread. | Window open at 2000 games from 8.6 s (measured) to well under 1 s (**estimate**: only ~20-40 visible cards are decoded). Same for the size slider and view switches. Memory drops to the visible set. | M | Medium: touches the card delegate and the grid. |
| 2 | **Disk thumbnail cache.** Save each cover once as a small JPEG next to the cover (key: path, mtime, size bucket). | 9-10 ms to 0.9 ms per cover (measured). Alone, without #1: window open at 2000 games about 2 s (**estimate**). | S-M | Low. |
| 3 | **Quick win if #1/#2 wait:** use `QImageReader.setScaledSize` in `cover_icon` / `cover_fill_icon` (chira_common.py:493, 512). | 8.8 ms to 2.3 ms per JPEG decode (measured, 3.8x). Window open at 2000 games about 3 s (**estimate**). PNG gains less. | S | Low. |
| 4 | **Keep the icon cache across size changes and above 2000 games.** `ICON_CACHE_MAX = 2000` with a fixed order means a library of 2001+ games evicts exactly the next icon needed on every rebuild (chira_ui_library.py:619-638). | Avoids a full re-decode on every keystroke for libraries above 2000 games (**estimate**, from the code). | S | Low. |
| 5 | **Debounce search** (150-250 ms) and filter by hiding rows instead of clearing and rebuilding all items. Longer term: move from `QListWidget` to a model + `QListView`. | 111 ms per keystroke at 2000 games (measured) to about 10-20 ms (**estimate**). | S (debounce) / L (model) | Low / Medium. |
| 6 | **Remember engine detection on disk**, keyed by exe path, size and mtime. Read the exe once for `architecture`, `is_dotnet` and the string search. | Re-detect of 2000 games: 4.5 s (measured, page cache warm; much more on a cold disk) to near 0 after the first time. | S-M | Low. |
| 7 | **Diagnose without the regex wall:** cache `clean_line` (measured -23 %), call it once per line not twice (chira_diagnose.py:476-479), and let grep (already used) pick the candidate lines. | 3.9 s to about 1-1.5 s on a 40 MB log (**estimate**). | S-M | Low; must keep the same findings. |
| 8 | **Move blocking work off the GUI thread:** `savepaths.locate` in Find save (chira_launch.py:294; up to 30 000 entries crawled), `engines.detect` in `add_to_library` / `migrate_library`, `pe_file_version` in the Unity install plan. | Removes freezes of 0.1-1 s on big prefixes or slow disks (**estimate**). | S each | Low. |
| 9 | **Fewer full saves and rebuilds.** Launch options save and fsync on every keystroke (launcher.py:334). The cover fetch saves the whole library and may rebuild the whole grid for every game it finishes (chira_ui_library.py:2005-2009): for a first fetch of 2000 games that is about 2000 saves and up to 2000 rebuilds. Batch them (timer, every 1-2 s). | Smooth UI during a big cover fetch (**estimate**: today up to 2000 whole-library saves, and grid rebuilds of 0.15 s each at 2000 games, measured). | S | Low. |
| 10 | **Lazy feature imports** in `chira_common`. | 50-80 ms of 334 ms start-up (**estimate**). | S | Low. |
| 11 | **Running check every 2 s** reads `/proc/*/environ` of every user process and matches every library game against every Wine command line (chira_common.py:305-321, chira_launch.py:366-379). | Not measured (needs real processes). Probably small; check on a real desktop. | S | Low. |

## 5. What is worth moving to Rust or C++

Only one candidate passes the rule.

### 1. Log scanning for Diagnose (the only one)

- **Measured:** the regex part takes 2.75 s in Python and 155 ms in a Rust prototype (18x) on a 40 MB Proton log.
  The whole of `diagnose.analyze` takes 3.9 s.
- **But first:** the Python-side changes in row 7 above are cheap and should bring it to about 1-1.5 s
  (**estimate**). Measure again after them. Only if Diagnose on big logs still feels slow is Rust worth it.
- **Form: a small helper binary**, not an extension module.
  - The analysis runs a few times per session, on whole files, and returns a short list. Process start cost
    (~1-2 ms) does not matter.
  - A helper binary has no tie to the Python version or ABI, so PyInstaller just ships it as a data file. A
    PyO3 module would need an `abi3-py312` wheel built with maturin in the release workflow, and PyInstaller
    must find it. Possible, but more moving parts for no extra speed here.
  - **Pure-Python fallback:** keep today's code. Use the helper only when it is found and its version matches.
    The source build (`python launcher.py`) keeps working without Rust.
- **Packaging cost:**
  - AppImage size: the prototype was 1.9 MB stripped (`regex` + `serde_json`). Compressed in the AppImage, about
    1 MB (**estimate**) on the current 77.6 MB (measured, 0.2.0 release asset): about +1 %.
  - Build: a Rust toolchain in the release workflow, built on the same Ubuntu 22.04 image (glibc), or a static
    musl build. One more CI step and a `Cargo.lock` to keep up to date.
  - Windows port: Rust cross-builds to a `.exe` easily; the fallback covers platforms without it.
  - Risk: Python's `re` and Rust's `regex` differ (no look-around or backreferences in Rust). All current
    patterns compiled, but every future pattern must too. A test that compiles `PATTERNS` with both would catch
    it.

### Looked at and not worth moving

| Part | Measured | Why not |
|---|---|---|
| Cover decode and scaling | 9-10 ms per cover, 95 % of window open | Already C++ (Qt's libjpeg/libpng). Rust's `image` crate or Pillow would not decode faster (Pillow: 2.5 ms, the same as Qt's `setScaledSize` at 2.3 ms). The fix is decoding less and smaller (rows 1-3). |
| Folder scan | 102 ms for 2000 games | jwalk/walkdir could save at most that. On a cold or network disk the wait is I/O, which a faster walker does not remove. |
| PE header parsing | a few bytes per exe | Microseconds. Nothing to gain. |
| Unknown-engine exe search | 23 ms per 8 MB exe | Disk and memory bandwidth, and the search is already C. Caching the result (row 6) removes it entirely. |
| Manifest parse | 312 ms for 6.4 MB (about 0.9 s for the real 18 MB, **estimate**) | Once a month, in a worker thread. A Rust parser could be ~10x faster but nobody would notice. |
| Save-path crawl | 1.5-5 ms per game here | I/O bound. Move it off the GUI thread (row 8). |
| Grid build, filter, sort | 152 ms warm at 2000 games | Mostly creating QListWidgetItems through PySide6. A model/view switch (row 5) removes most of it; Rust cannot reach into the QWidget layer. |
| Card painting | 44 ms for a full viewport | Fine. Hover animations repaint the viewport every 16 ms (chira_ui_library.py:106); check on a real screen before doing anything. |

## 6. Verdict on a full rewrite

**Not worth it.** Reasons, from the measurements:

1. The big costs are work done too eagerly (all covers decoded at full size before the window shows) and a
   grid that rebuilds every item. Both are design choices. They would be just as slow in C++ or Rust if the
   design stayed the same, and they can be fixed in Python.
2. The only Python-bound path is one function (log analysis), which a small helper can cover if needed.
3. Start-up imports cost 334 ms, most of it Qt itself. A C++/Qt app would save perhaps 0.2-0.3 s.
4. Cost: about 17 000 lines with many tested edge cases (engines, saves, Proton, Wine prefixes). Rewriting would
   take months, bring new bugs, and stop feature work.
5. Rust GUI options: Rust + Qt bindings (CXX-Qt, Qt Bridge) are QML-based and young; the app is all QWidgets.
   Slint is lighter but its team still lists missing desktop features. C++/Qt keeps the same Qt costs and is
   harder for contributors.
6. A Rust/Slint build could make the AppImage much smaller (**estimate**: 10-20 MB instead of 77.6 MB). That is
   the one real benefit. It is better reached by trimming unused Qt modules from the PyInstaller build (the app
   uses only QtCore, QtGui, QtWidgets, QtSvg and QtTest; PyInstaller pulls in QtQml on Linux). Measure that on
   the build machine.

Revisit only if, after the Python-side fixes, a profile of real use still shows Python on top.

## 7. Bugs and security findings

Found while reading the code. None were fixed. "Verified" means reproduced here or read closely enough to be
sure; "read" means from reading the code, not run. Most severe first.

**B1. High: "Delete the game files" can trash the folder a loose exe sits in, such as Downloads.** (verified by
reading) chira_ui_library.py:1644-1667 (`deletable_folder`), 1250-1260 (`game_folder`).
For an exe outside the games folders, `game_folder` returns `exe.parent`. The protected set holds only `/`,
HOME, the games folders and the group folders. Scenario: add `~/Downloads/some-game.exe`, remove it with "Delete
the game files" ticked. `QFile.moveToTrash` moves the whole `~/Downloads` folder to the trash. Same for
`~/Desktop/x.exe` or an exe at the top of a USB drive. Files can be got back from the trash, but the user does
not expect it.

**B2. Medium-high: Undo Unity install trusts a manifest from inside the game folder.** (read)
chira_launchcore.py:657-673 (`restore_install`), 650-655 (`list_backups`).
The manifest is read from `<game>/.chira-unity-backup/<stamp>/manifest.json`, and its `created` / `replaced`
paths are joined to the game folder without a check. A game archive can ship that folder. Scenario: the archive
contains `.chira-unity-backup/29991231-000000/manifest.json` with `"created": ["../../../.bashrc"]`. It sorts
newest, so it is preselected in Tools → Undo Unity Translator; on Undo the file outside the game folder is
deleted (`replaced` entries can also write attacker files outside it). Needs one click from the user.

**B3. Medium: browser argument injection from web data.** (read) chira_common.py:254-281 (`open_private`).
The URL is passed as `[browser, "--incognito", url]` with no scheme check and no `--`. Save-site results take
the URL straight from a remote JSON `link` field (chira_saves.py:127). Scenario: a compromised save site returns
`"link": "--utility-cmd-prefix=..."` or another Chromium switch. With a Chromium-based default browser and private
mode on (the default), the browser reads it as a switch. Callers: chira_dialogs.py:2245, 2258/2703, 299, and
chira_ui_gamepage.py:711. Only `show_about` checks for `http` (chira_ui_gamepage.py:469).

**B4. Medium: `engines.detect` can raise on unreadable folders on Python 3.12.** (read; not reproducible here:
root and Python 3.13) chira_engines.py:156-169 and the `sub()` checks after it.
On 3.12 `Path.exists()` / `is_dir()` raise `PermissionError` instead of returning False. Scenario: a game
unpacked from a zip with folders that lack the x bit. Scan → Add, or Redetect engines, runs every chosen game in
one call (chira_ui_library.py:2205, 2088), so one bad folder fails the whole batch with "[Errno 13]".

**B5. Medium: a damaged settings file stops the app from starting.** (verified: reproduced)
launcher.py:107, chira_common.py:142-152. `load_profiles` checks only the top level. With `"ui": null` in
`profiles-v2.json`, `Launcher()` raises `AttributeError: 'NoneType' object has no attribute 'get'` at
launcher.py:107. Same kind: `"theme": []` (launcher.py:115); a theme value of the wrong type (`"bg_blur": "8"`)
raises in `paintEvent` on every paint (chira_ui_theme.py:68), because saved themes are not passed through
`clean_theme`.

**B6. Medium-low: a failed Unity install cannot be undone, and the message says it can.** (read)
chira_launchcore.py:634-644, chira_launch.py:1145-1148. `manifest.json` is written only after all files are
copied. If "A folder is in the way" or the disk fills up halfway, files are already overwritten but there is no
manifest, so `list_backups` skips the backup. The error message still points to Undo.

**B7. Low-medium: save folders from game files are not checked.** (read) chira_savepaths.py:383-398.
Unity `app.info` lines and Ren'Py `config.save_directory` are joined into paths as they are. An absolute value or
`../..` points the suggested save destination outside the prefix.

**B8. Low-medium: AI working folder can fall back to a shared `/tmp` path.** (read) chira_common.py:663, 695-700.
Without `XDG_RUNTIME_DIR` the folder is `/tmp/<app-id>-<uid>/...`. `mkdir(mode=0o700)` does not set the mode of
the parent or check its owner. On a shared machine another user can create it first and plant files or a
symlink at `opencode.json`.

**B9. Low: save archives.** (read) chira_saveinstall.py:168-197. Zip names are checked, but not the total
unpacked size (a small zip can fill the disk). For 7z and rar, safety against `..` paths and links during
unpacking depends on the installed 7z/unrar version; links are removed only after unpacking. Whether p7zip
16.02 accepts `-snl-` was not checked.

**B10. Low: downloads.** (read) chira_saveinstall.py:111-159: plain http allowed, redirects not re-checked, a
download over the 200 MB cap leaves its partial file. chira_covers.py:45-59: the scheme is not re-checked after a
redirect; image URLs from search results can point at LAN addresses; the 12 s timeout is per socket read, not
per download.

**B11. Low: `romaji()` crashes on a title starting with two "ー".** (verified: reproduced, `IndexError`)
chira_covers.py:184. It runs inside `confident()`'s one `try`, so one bad candidate drops the remaining sources
for that game.

**B12. Low: Ren'Py archive reader can read a whole file into memory.** (read) chira_savepaths.py:325-345. If
the prefix is longer than the length, `f.read(length - len(prefix))` gets a negative size and reads to the end
of the file; `zlib.decompress` has no output limit.

**B13. Low: smaller ones.** (read)
- chira_saveinstall.py:291: backup folders are named by the second; two installs in one second share one.
- chira_dialogs.py:2625 / 2875: closing the save dialog while it downloads leaves files in the cache folder.
- chira_ui_gamepage.py:602: each screenshot view keeps a dialog with a full-size pixmap until the app exits.
- chira_dialogs.py:2668: `stat()` right after `exists()`; a file renamed in between raises in a timer slot.
- chira_diagnose.py:358: with invalid UTF-8 before the event, the context lines are shifted.
- chira_savepaths.py:198-200: after a failed manifest download, every later lookup tries the 18 MB download
  again (60 s timeout).
- chira_gamepad.py:173-191: any unexpected error ends the gamepad thread for the session.

**Checked and fine:** Proton downloads use `extractall(filter="data")` and check SHA-512; opencode and RTP
downloads check SHA-256 (and RTP the size); no `shell=True` anywhere; grep is called with `--`; covers are capped
at 15 MB; no QPixmap is made outside the GUI thread.

## 8. To do on a real machine

The cloud could not do these. In order of value:

1. **Profile real use with py-spy:** `py-spy record --native -o chira.svg -- python launcher.py`, then open the
   app with your real library, scroll, search, change the card size, open game pages. This confirms (or not)
   that cover decoding is on top.
2. **Run the benchmark on your desktop:** `python tests/bench/bench_hotpaths.py`. Compare the ratios with
   section 3. Then once with a cold disk cache (`sync; echo 3 | sudo tee /proc/sys/vm/drop_caches`) and with
   the games folder on an HDD or network mount, if you have one.
3. **Real covers and HiDPI:** check memory (RSS) with your real library at 100 % and 200 % scale.
4. **Diagnose on real logs:** run a few failed launches with `PROTON_LOG=1` and time Diagnose. If it is under a
   second on real logs, the Rust helper is not needed at all.
5. **CPU while a game runs:** with a game running fullscreen, watch the launcher in `top` or `pidstat`: the
   running check (every 2 s) and the background parallax timer (30 Hz while the cursor is over the window).
6. **Check the bugs safely,** in a throwaway folder, never a real Downloads folder:
   - B1: add an exe from a test folder with other files, remove it with "Delete the game files" ticked.
   - B2: a test game folder with a hand-made `.chira-unity-backup/.../manifest.json`.
   - B3: a Chromium-based default browser and a test page link that starts with `--`.
   - B4: Python 3.12, as a normal user, a game folder with a subfolder set to `chmod 600`.
   - B9: does your distro's 7z accept `-snl-`?
7. **AppImage size:** build with `--exclude-module` for unused Qt modules (QtQml, QtQuick, QtNetwork and others
   the app does not import) and check the app still starts and every tab works.
8. **Wine/Proton paths** (launching, prefixes, Unity installs) were not run at all here.
