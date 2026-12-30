# What Chira Launcher does

The full list. The [README](../README.md) has the short version.

**On Windows** games start directly: everything below about Proton, Wine, prefixes, Gamescope and winetricks is
Linux only. Install runtimes opens Microsoft's own pages (Visual C++, DirectX 9, .NET), Japanese locale goes through
Locale Emulator, controllers work through XInput, and Diagnose reads the game's exit code, Windows' event log and the
DLLs its exe needs.

## Library

- Scans your game folders and finds the game's exe (it skips setup, redist and crash-handler exes).
- Fetches covers, names and tags from Steam, GOG, Epic, itch.io, Lutris, VNDB and Bing. Japanese titles can
  be translated. The title inside the game's own files (RPG Maker, Unity, Ren'Py, NW.js) is searched first,
  and when no title is exactly the same, the closest one gives the cover, and for a game no site knows
  the first fitting image of a Bing search. Not your game? Right-click → Wrong cover
  drops that image for good and looks for the next one; a cover you picked or removed is never replaced. Every site
  can be switched off (Settings → Library & web → Sites searched).
- Short names (Ib) and initials (FTL, DDLC) find covers too, marked as guesses.
- A folder like "build2" or "GCP" gets the game's real name from the title in its files or the exe's name.
- The same game twice (another version or shop)? Its card says "2 copies"; the game page and the right-click menu list them
  with version, folder and play time, switch to another one, or remove one (its play time, rating and notes move over).
- Guides and fixes…: Steam guides and PCGamingWiki (save folders, known issues, fixes) for any game, read in Chira. With
  18+ sites on it also finds the game's thread on F95zone or ULMF and its posts about saves, guides, fixes,
  translations or mods, shows them in Chira and gets their files (the name need not be exact); a save goes where the game keeps its saves.
- Forum logins (Settings → Library & web, optional): add a cookies file from your browser and Chira reads F95zone or ULMF as
  you. It is sent only to that forum. See [Privacy](PRIVACY.md).
- Removing one of two copies offers to copy its saves to the one you keep (what they replace is backed up).
- Play time stops when a game's window is gone, even if the game keeps running unseen, and Chira offers to stop it.
- Cover & name window: a Names menu with every name the game has (files, folder, exe) to search with, and a
  right-click on a result to open its page.
- Search also knows a game's other names (original Japanese title, romaji, English) and forgives a typo.
  Optional: AI search words (nicknames, genre), saved once per game.
- Cards that fill the window, or a list; search (Ctrl+F), tags, filters, sort by name, date, rating or play
  time, a status per game (Not started, Playing, Completed, Dropped), hidden games and a 🎲 random pick.
- Detects the engine: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py and more.

## Game page

- A click on a game opens its page: the cover as a header with the title, status, rating and a Launch card,
  then tabs: Overview · Launch settings · Saves & tools · Notes & tags.
- Overview: the game's description and screenshots from the page it was found on (Steam, GOG, VNDB, DLsite, F95zone
  and the download sites), translated to your language on request. Choose page… picks another page or takes a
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
- Settings → Games → Proton versions: the Proton builds you added, with their size and how many games use
  each; delete old ones (never one a running game uses). Steam's own Protons are left to Steam.

## Languages

- The interface comes in English or one of 12 bundled translations (AI-written; corrections welcome, see
  `translations/README.md`). It starts in your system's language. Change it in the first step of the setup or
  in Settings → Look → Language; Chira offers to restart into it.
- "Translate games into" sets the language of machine-translated and AI-translated names and descriptions.

## Updates and bug reports

- Settings → Help → Check for updates downloads the newest release, checks it, swaps it in and keeps the old
  one. Only when you press it. The window keeps the last notes it got, so they still open offline, and the
  first start after an update shows that version's notes once (saved at download time, no request).
- Report a bug fills in your setup and last Diagnose for you to read, then sends it anonymously (no account
  needed) or opens it as a new GitHub issue.

## Diagnose: why won't it start?

- Reads the game's and Proton's logs, drops the thousands of harmless lines, and shows the first fatal
  error with what led to it.
- A table of known errors with the fix (missing runtimes, VR, locale, graphics…). When the fix is a launch
  option (e.g. `PROTON_USE_WINED3D=1`), **Apply** puts it into the game's launch options, with Undo.
- This fixed it… (Diagnose): note what solved an error; when a similar one shows up in any game, Diagnose shows your note.
- One-click web search of the error lines (Google, Bing, Yandex, ProtonDB).
- **Ask AI** (optional, off by default), with a choice of model next to the button: a free online model that
  reads the report and searches the web for a fix, or a model on your own PC (Gemma, which Chira can download, on Linux for now, or one you run in Ollama), which reads web results
  Chira fetches for it. Both link their sources. See [Privacy](PRIVACY.md).

## Saves, notes and reviews

- Find save game: looks for full (100 %) saves on save-sharing sites. Get this save downloads it and puts the
  files in the game's save folder: you see them file by file before anything is written, any file it replaces
  is backed up first, and the install can be undone. Save folders are found from the engine (Unity, Ren'Py, RPG Maker) and the Ludusavi manifest, even
  before the game's first launch.
- Save sites that don't answer are asked again by themselves, with growing waits.
- Get saves for all games (Settings → Library & web): does the same for every game in the library in one go.
  For one folder only, sort the library by folder and right-click the folder's name → Get saves for this
  folder. A game with saves already is left alone (switch off in the window), the others are searched,
  downloaded and installed when the save and its folder are both clear, with the same backups; Undo all puts
  everything back (a save a game wrote since is kept in the backup folder first). Games it could not
  finish by itself (nothing found, a host that needs the browser, a folder it is unsure of, another engine's
  saves) stay marked ⚠ in the list, and Go through the ⚠ games opens the normal Find save game for each.
  It runs in the background: close the window and keep using the launcher; the "Saves 40/166" chip in the
  status bar opens it again, and the last result is kept between sessions.
- Find duplicate games (Library ⋯): the same game twice, as another version or another shop's edition (also by
  DLsite code). Remove the copy you don't want and its rating, notes, status, tags and play time move to the one
  you keep; or mark them as not the same game.
- ★ ratings and notes per game, saved locally. Export the library (or only the reviewed games) as CSV, HTML, Markdown, text, JSON or XML.

## Tools

- Install into a prefix: Visual C++ runtimes, CJK fonts (winetricks), RPG Maker RTPs, or any setup .exe a
  game needs.
- Unity Translator: installs BepInEx and XUnity.AutoTranslator into a Unity game, with undo.
- Your own tool buttons (Settings → Tool buttons → Add): run Translator++, MTool, Textractor, LunaTranslator or any
  program, in the game's prefix or a shared one.
- VR: per-game OpenVR / OpenXR runtime choice; games that ship Unity's VR simulator are marked as playable
  without a headset.
- Launch with MTool for RPG Maker MV/MZ, Wolf RPG, Ren'Py, KiriKiri and Pixel Game Maker MV games.

## Keyboard and controller

- Arrow keys move to the nearest control in every window, Enter presses it.
- A game controller does the same: D-pad or stick to move, A to press, B to go back, Start to launch
  (Settings → Games → Controller).

## Looks

- Styles: Console (the default), Tactile 3D, or Classic, the look of version 0.1.
- Seven preset themes (System, Cherry, Wine, Midnight, Pine, Graphite, Cream), picked in the first-run setup.
- The selected game's cover (or your own image) as the window background, with blur, parallax, colours,
  fonts and see-through panels. Themes can be exported and shared.
