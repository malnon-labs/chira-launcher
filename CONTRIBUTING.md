# Contributing

Thanks for looking. Chira Launcher is a small project, so keep it simple.

## Reporting a bug

The quickest way is in the app: Settings → Help → **Report a bug** fills in your setup, and you can send it
anonymously or open it as a GitHub issue. Or [open an issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose)
yourself. It helps a lot to include:

- your Linux distribution and desktop, or Windows version, and the Chira version (About tab);
- the game's engine and the Proton or Wine build it uses on Linux (the game's Launch settings tab);
- what you did, what you expected, and what happened;
- the game's log from `~/.cache/chira/logs/` (Windows: `%LOCALAPPDATA%\chira\cache\logs`). Look it over first: it can contain folder names.

If a game won't start, try **Diagnose** first. It often names the problem, and its report is a good thing to
paste into the issue.

## Suggesting a feature

Open an issue and describe what you are trying to do, not only the button you want. Small, focused ideas are
easier to add.

## Code changes

- Run it from source (see the README) and run the tests before sending anything:
  `python -m unittest discover -s tests` (set `QT_QPA_PLATFORM=offscreen` on a machine without a display).
- What differs on Windows is chosen by `chira_platform.WINDOWS`; calls into Windows itself live in `chira_win.py`.
  Open text files with `encoding="utf-8"`. `packaging/windows/build.ps1` builds the installer.
- Text the user sees goes through `tr()` and needs an entry in every file in `translations/` (see
  [translations/README.md](translations/README.md)); a test fails otherwise.
- Keep changes small and focused. For anything big, open an issue first so we can agree on the approach.
- By contributing you agree that your work is released under the project's licence, GPL-3.0-or-later.
