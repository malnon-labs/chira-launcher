<p align="center">
  <img src="packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <b>🇬🇧 English</b> ·
  <a href="docs/readme/README.es.md">🇪🇸 Español</a> ·
  <a href="docs/readme/README.pt_BR.md">🇧🇷 Português (Brasil)</a> ·
  <a href="docs/readme/README.fr.md">🇫🇷 Français</a> ·
  <a href="docs/readme/README.de.md">🇩🇪 Deutsch</a> ·
  <a href="docs/readme/README.it.md">🇮🇹 Italiano</a> ·
  <a href="docs/readme/README.pl.md">🇵🇱 Polski</a> ·
  <a href="docs/readme/README.ru.md">🇷🇺 Русский</a> ·
  <a href="docs/readme/README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="docs/readme/README.ja.md">🇯🇵 日本語</a> ·
  <a href="docs/readme/README.ko.md">🇰🇷 한국어</a> ·
  <a href="docs/readme/README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="docs/readme/README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

<p align="center">
  A light launcher for indie and doujin games that live as plain folders on your disk.<br>
  It turns your game folders into a visual library, runs each game (on Linux with Proton or Wine), and helps when one won't start.
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence: GPL-3.0-or-later" src="https://img.shields.io/github/license/malnon-labs/chira-launcher"></a>
  <a href="https://github.com/malnon-labs/chira-launcher/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/malnon-labs/chira-launcher"></a>
</p>

<p align="center"><img src="screenshots/library.png" alt="The library" width="780"></p>

Chira is made for games that are just a folder with an `.exe` inside: indie, doujin and jam games, the kind
no store keeps track of. Point it at your game folders and you get a library you can browse by cover, with
proper titles, filters and sorting. Your folders stay where they are; Chira doesn't move or copy your games.

- **A visual library of your folders.** Covers and titles are fetched for you. Search, tags, filters, and
  sorting by name, date, rating or play time. Handy if you already have a big folder of games and want to
  see and organise what is in it.
- **Search that forgives.** It knows a game's other names (the Japanese title, romaji, English) and a typo
  still finds it. An optional AI step can add words like "farming" or "dungeon crawler" (off by default).
- **A page for each game,** with its description and screenshots from the store page it was found on, plus
  your rating, status, play time and notes.
- **Covers, titles and saves.** Pick the right cover and title from Steam, GOG, itch.io, VNDB and more, and
  find full (100 %) saves for a game on save-sharing sites.
- **Runs them** on Windows directly and on Linux with Proton or Wine, each game with its own settings. If you have no Proton, Chira can
  download GE-Proton or UMU-Proton for you.
- **Helps when a game won't run.** Diagnose reads the logs, shows the first real error and the known fix,
  and can search the web for it. An optional Ask AI can help too.
- **Guides and fixes.** Steam's community guides and PCGamingWiki, read inside Chira; with 18+ sites on, also the
  game's thread on F95zone or ULMF (an optional forum login shows more).
- **Copies in one place.** A game you have twice says "2 copies" on its card. Switch between them or remove one: its play
  time, rating and notes move over, and Chira offers to copy its saves too.
- **Bring your own tools.** Add Translator++, MTool, Textractor or any program as a button
  (Settings → Tool buttons → Add); on Linux it runs in the game's prefix.
- **In your language.** English, Español, Português (Brasil), Français, Deutsch, Italiano, Polski, Русский,
  Türkçe, 日本語, 한국어, 简体中文 and 繁體中文. The translations are AI-written and not yet
  checked by native speakers; [corrections are welcome](translations/README.md).

<p align="center"><img src="screenshots/languages.png" alt="The library in Spanish, Japanese and Russian" width="620"></p>

- **A history that lasts.** The History tab lists every game you played, with play time, sessions and your
  rating. Remove a game from the library and its history, rating and notes wait for it.
- **Light.** The download is about 75 MB. With a small library it used about 100 MB of memory and
  under 1 % of one CPU core while idle (version 0.1, measured on Fedora). No account, no telemetry.

For Linux and Windows 10 and 11 (64-bit).

> **Status:** early release (0.5). It works day to day, but expect rough edges. Bug reports are welcome.

## Download

### Windows

Get `Chira_Launcher-<version>-x86_64-setup.exe` from the [Releases page](https://github.com/malnon-labs/chira-launcher/releases/latest)
(version 0.4 or newer) and run it. It installs for your user only, without administrator rights. The installer is not signed,
so Windows may say "Windows protected your PC": **More info → Run anyway**. To check the download first, compare
`Get-FileHash Chira_Launcher-*-setup.exe` in PowerShell with the `.sha256` file from the same release.

There is no Proton and no prefix there: games start directly. Diagnose uses the game's exit code, Windows' event log and a
check for missing DLLs. For Japanese games that need a Japanese Windows, Chira can start them through
[Locale Emulator](https://github.com/xupefei/Locale-Emulator) and downloads it for
you if you want (in the first setup, or Settings → Folders & tools).
Uninstalling leaves your library and settings (`%APPDATA%\chira`, `%LOCALAPPDATA%\chira`).

### Linux

Get `Chira_Launcher-<version>-x86_64.AppImage` from the [Releases page](https://github.com/malnon-labs/chira-launcher/releases/latest), then:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

To check the download, get the `.sha256` file from the same release and run
`sha256sum -c Chira_Launcher-*.AppImage.sha256` in the folder that holds both.

Python and Qt are bundled; nothing else has to be installed.

**Will it run on my system?** It has been tested on Fedora (KDE) and Linux Mint 22.3 (Cinnamon, X11). In
theory it should run on other 64-bit Intel/AMD Linux distributions that have glibc 2.35 or newer, which
is most releases from about 2022 on (for example Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Expected
exceptions:
- Older systems (Ubuntu 20.04, Debian 11, CentOS/RHEL 8) stop with an error like
  `version 'GLIBC_2.35' not found`. You can run it from source there (see "Run from source instead" below).
- Systems that don't use glibc, such as Alpine, can't run the AppImage.
- If the AppImage complains about FUSE, run it with `./Chira_Launcher-*-x86_64.AppImage --appimage-extract-and-run`.

A short setup runs the first time: your language (your system's is preselected), a look, your game folders, a
Proton (on Linux), and whether you want 18+ sites and Ask AI. If you have no Proton yet, Chira can download **GE-Proton** or **UMU-Proton** for you (about 500 MB, into
`~/.local/share/Steam/compatibilitytools.d`, no admin rights).

**Your first game**
1. Add your game folder: the setup asks for it, or use **Add folder…** on the Library tab. Chira scans it and
   fetches covers and titles.
2. On Linux, pick a Proton for the game on its Launch settings tab. New games start with the newest GE-Proton you have.
3. Click the game in the Library to open its page, and press **Launch**. If it doesn't start, press **Diagnose**.

<details>
<summary>Run from source instead</summary>

Needs Python 3.12+ and PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt     # or: sudo dnf install python3-pyside6 (Windows: py -m pip …)
python3 launcher.py
```
</details>

## Covers and titles, without the busywork

Add a folder and Chira does the rest:

- Finds each game's real exe (it skips setup, redist and crash-handler exes) and detects the engine: Unity,
  Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py and more.
- Fetches a cover, a proper title and tags from Steam, GOG, Epic, itch.io, Lutris, VNDB and Bing. Japanese titles
  can be translated to your language.
- When no site has exactly the game's name, uses the closest match and marks it as a guess; the last resort is an image
  search. Short names and initials such as FTL or DDLC are recognised too.
- Got the wrong match? **Wrong cover** looks for the next one, or open the cover picker: pick another result, paste an image,
  or choose a file.
- Rate games with stars, keep notes, and export your library (or only your reviews) as CSV, HTML, Markdown, text, JSON or XML.

<p align="center"><img src="screenshots/covers.png" alt="Picking a cover and a title" width="520"></p>

## When a game won't start

Most launchers just say "it crashed". Chira's **Diagnose** tells you why:

- Reads the game's logs (and Proton's, or Windows' event log), drops the thousands of harmless lines, and shows the **first fatal
  error** with what led up to it.
- Matches it against a table of known problems and shows the fix: a missing runtime, the wrong locale, a
  graphics or VR setting, and more.
- Remembers what helped: note it under **This fixed it…**, and Diagnose shows your note when the same error comes up again.
- Searches the web for the error lines in one click (Google, Bing, Yandex, ProtonDB), or relaunches the game
  with a full Proton log.
- **Ask AI** is optional and off by default. It reads the report and searches the web for a fix, with a free
  online model or with a model on your own PC: Gemma, which Chira can download (Linux only for now; 3.1 GB, needs a graphics card with 4 GB),
  or one you run in Ollama. Small models like these can be very wrong. See [Privacy](docs/PRIVACY.md) for exactly what it sends.

<p align="center"><img src="screenshots/diagnose.png" alt="Diagnose with Ask AI" width="600"></p>

## A look around

<table>
  <tr>
    <td align="center"><img src="screenshots/overview.png" alt="A game's page" width="380"><br>Each game's page: description and screenshots from its store page</td>
    <td align="center"><img src="screenshots/launch.png" alt="Launch settings" width="380"><br>Per-game Proton, prefix and options</td>
  </tr>
  <tr>
    <td align="center"><img src="screenshots/saves.png" alt="Find save game" width="380"><br>Find a full save and install it in one click</td>
    <td align="center"><img src="screenshots/tools.png" alt="Saves and tools" width="380"><br>Saves, files and the Unity translator for each game</td>
  </tr>
  <tr>
    <td align="center"><img src="screenshots/history.png" alt="The History tab" width="380"><br>Every game you played, kept even after you remove it</td>
    <td align="center"><img src="screenshots/theme.png" alt="The Theme window" width="380"><br>Background, colours and style, with a hold-to-preview button</td>
  </tr>
</table>

The full list of features is in [docs/FEATURES.md](docs/FEATURES.md).

<sub>Game names and cover art in the screenshots belong to their owners and are shown only to illustrate the launcher.</sub>

## Good to know

- **18+ games.** Many doujin games carry an 18+ rating. Chira can find them on the sites that list them, but
  this is **off by default**: the setup asks once, and Settings has the switch. While it is off, those sites
  are never contacted. Details in [docs/PRIVACY.md](docs/PRIVACY.md).
- **Keyboard and controller.** Arrow keys move around every window and Enter presses; a gamepad works too
  (D-pad or stick to move, A press, B back, X right-click menu, Y ⋯ menu or search, LB/RB tabs, Start
  Launch, Select Game ⇄ Library), only while Chira's window is active. Settings → Games → Controller.
- **Online and anti-cheat games** may not run under Proton at all. A launcher can't fix that.
- **Planned:** a build for older systems, installing a new game from its setup `.exe` (it
  can already run any installer inside a game's prefix).
- **Updates and bug reports.** Settings → Help → **Check for updates** downloads the newest release, checks
  it and keeps the old one. **Report a bug** fills in your setup for you to read, then sends it
  anonymously (no account needed) or opens it as a GitHub issue.

## Reporting problems

Found a bug? Settings → Help → **Report a bug** fills in the details for you, or [open an issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose) and tell us
your system (Linux distribution or Windows version), the Chira version (About tab), and the game's log from
`~/.cache/chira/logs/` (Windows: `%LOCALAPPDATA%\chira\cache\logs`). See [CONTRIBUTING.md](CONTRIBUTING.md) for more, and [SECURITY.md](SECURITY.md) for
security problems.

## More

- [Features](docs/FEATURES.md): everything Chira does.
- [Privacy, 18+ sites and your data](docs/PRIVACY.md): what goes online and what stays on your computer.
  Chira has no account, no telemetry and no automatic update check. Sites for 18+ games are off by default.
- [Third-party software](docs/THIRD-PARTY.md): what Chira downloads or bundles, and its licences. Chira is not
  affiliated with or endorsed by any of those projects.

## Licence

[GPL-3.0-or-later](LICENSE).
