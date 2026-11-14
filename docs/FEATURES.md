# What Chira Launcher does

The full list. The [README](../README.md) has the short version.

## Library

- Scans your game folders and finds the game's exe (it skips setup, redist and crash-handler exes).
- Fetches covers, names and tags from Steam, GOG, Epic, itch.io, Lutris, VNDB and Bing. Japanese titles can
  be translated.
- List or cards view, search, tags, filters, sort by name, date, rating or play time, and a 🎲 random pick.
- Detects the engine: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py and more.

## Play

- Per-game settings: Proton, GE-Proton or Wine build, prefix (shared or one per game), launch options
  (`%command%` like Steam), Gamescope, Proton logging.
- New games start from defaults you choose, not from the last game's settings.
- Play time and sessions, with a report by week, month or year.
- A Stop button that closes the game properly, and forcibly if it has to.
- Guards against breaking a prefix (two Wine builds in one prefix, downgrades).

## Diagnose: why won't it start?

- Reads the game's and Proton's logs, drops the thousands of harmless lines, and shows the first fatal
  error with what led to it.
- A table of known errors with the fix (missing runtimes, VR, locale, graphics…).
- One-click web search of the error lines (Google, Bing, Yandex, ProtonDB).
- **Ask AI** (optional, off by default): sends the report to an AI that searches the web for a fix.
  See [Privacy](PRIVACY.md).

## Saves, notes and reviews

- Find save game: looks for full (100 %) saves on save-sharing sites and opens the game's save folder. You download and copy them yourself; back up your own save first.
- ★ ratings and notes per game, saved locally. Export them as Markdown, text, JSON, CSV, XML or HTML.

## Tools

- Install into a prefix: Visual C++ runtimes, CJK fonts (winetricks), RPG Maker RTPs.
- Unity Translator: installs BepInEx and XUnity.AutoTranslator into a Unity game, with undo.
- Your own tool buttons (Settings → Tool buttons → Add): run Translator++, MTool, Textractor, LunaTranslator or any
  program, in the game's prefix or a shared one.
- VR: per-game OpenVR / OpenXR runtime choice.

## Looks

- Seven preset themes (System, Cherry, Wine, Midnight, Pine, Graphite, Cream), picked in the first-run setup.
- The selected game's cover (or your own image) as the window background, with blur, parallax, colours,
  fonts and see-through panels. Themes can be exported and shared.
