# What Chira Launcher does

The full list. The [README](../README.md) has the short version.

## Library

- Scans your game folders and finds the game's exe (it skips setup, redist and crash-handler exes).
- Fetches covers, names and tags from Steam, GOG, Epic, itch.io, Lutris, VNDB and Bing. Japanese titles can
  be translated. The title inside the game's own files (RPG Maker, Unity, Ren'Py, NW.js) is searched first,
  and a close but not exact match becomes a "Cover?" suggestion you confirm. Every site can be switched off
  (Settings → Library & web → Sites searched).
- Cover & name window: a Names menu with every name the game has (files, folder, exe) to search with, and a
  right-click on a result to open its page.
- Search also knows a game's other names (original Japanese title, romaji, English) and forgives a typo.
  Optional: AI search words (nicknames, genre), saved once per game.
- Cards that fill the window, or a list; search (Ctrl+F), tags, filters, sort by name, date, rating or play
  time, a status per game (Not started, Playing, Completed, Dropped) and a 🎲 random pick.
- Detects the engine: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py and more.

## Game page

- A click on a game opens its page: the cover as a header with the title, status, rating and a Launch card,
  then tabs: Overview · Launch settings · Saves & tools · Notes & tags.
- Overview: the game's description and screenshots from the page it was found on (Steam, GOG, VNDB, DLsite,
  and the download sites), translated to English on request. Choose page… picks another page or takes a
  pasted link, and can bring that page's cover too.

## Play

- Per-game settings: Proton, GE-Proton or Wine build, prefix (shared or one per game), launch options
  (`%command%` like Steam), Gamescope, Proton logging.
- New games start from defaults you choose, not from the last game's settings.
- Play time and sessions, with a report by week, month or year.
- A History tab of every game you played. Removing a game keeps its history, rating and notes, and they come
  back if you add the game again. Only you can clear it (single games or everything).
- A Stop button that closes the game properly, and forcibly if it has to.
- Guards against breaking a prefix (two Wine builds in one prefix, downgrades).

## Languages

- Settings → Look → Language picks the interface language: English or one of the 12 bundled translations
  (AI-written; corrections welcome, see `translations/README.md`).
- "Translate games into" sets the language of machine-translated and AI-translated names and descriptions.

## Updates and bug reports

- Settings → Help → Check for updates downloads the newest release, checks it, swaps it in and keeps the old
  one. Only when you press it.
- Report a bug fills in your setup and last Diagnose for you to read, then sends it anonymously (no account
  needed) or opens it as a new GitHub issue.

## Diagnose: why won't it start?

- Reads the game's and Proton's logs, drops the thousands of harmless lines, and shows the first fatal
  error with what led to it.
- A table of known errors with the fix (missing runtimes, VR, locale, graphics…).
- One-click web search of the error lines (Google, Bing, Yandex, ProtonDB).
- **Ask AI** (optional, off by default): sends the report to an AI that searches the web for a fix, or answers
  with a model you run yourself in Ollama (Chira does the web search). See [Privacy](PRIVACY.md).

## Saves, notes and reviews

- Find save game: looks for full (100 %) saves on save-sharing sites. Get this save downloads it and puts the
  files in the game's save folder (shown file by file before anything is written; back up your own save
  first). Save folders are found from the engine (Unity, Ren'Py, RPG Maker) and the Ludusavi manifest, even
  before the game's first launch.
- ★ ratings and notes per game, saved locally. Export the library (or only the reviewed games) as Markdown, text, JSON, CSV, XML or HTML.

## Tools

- Install into a prefix: Visual C++ runtimes, CJK fonts (winetricks), RPG Maker RTPs, or any setup .exe a
  game needs.
- Unity Translator: installs BepInEx and XUnity.AutoTranslator into a Unity game, with undo.
- Your own tool buttons (Settings → Tool buttons → Add): run Translator++, MTool, Textractor, LunaTranslator or any
  program, in the game's prefix or a shared one.
- VR: per-game OpenVR / OpenXR runtime choice; games that ship Unity's VR simulator are marked as playable
  without a headset.
- Launch with MTool for RPG Maker and Wolf RPG games.

## Keyboard and controller

- Arrow keys move to the nearest control in every window, Enter presses it.
- A game controller does the same: D-pad or stick to move, A to press, B to go back, Start to launch
  (Settings → Games → Controller).

## Looks

- Styles: Console (the default), Tactile 3D, or Classic, the look of version 0.1.
- Seven preset themes (System, Cherry, Wine, Midnight, Pine, Graphite, Cream), picked in the first-run setup.
- The selected game's cover (or your own image) as the window background, with blur, parallax, colours,
  fonts and see-through panels. Themes can be exported and shared.
