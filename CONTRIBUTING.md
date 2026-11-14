# Contributing

Thanks for looking. Chira Launcher is a small project, so keep it simple.

## Reporting a bug

[Open an issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). It helps a lot to include:

- your Linux distribution and desktop, and the Chira version (About tab);
- the game's engine and the Proton or Wine build it uses (Game tab);
- what you did, what you expected, and what happened;
- the game's log from `~/.cache/chira/logs/`. Look it over first: it can contain folder names.

If a game won't start, try **Diagnose** first. It often names the problem, and its report is a good thing to
paste into the issue.

## Suggesting a feature

Open an issue and describe what you are trying to do, not only the button you want. Small, focused ideas are
easier to add.

## Code changes

- Run it from source (see the README) and run the tests before sending anything:
  `python -m unittest discover -s tests` (set `QT_QPA_PLATFORM=offscreen` on a machine without a display).
- Keep changes small and focused. For anything big, open an issue first so we can agree on the approach.
- By contributing you agree that your work is released under the project's licence, GPL-3.0-or-later.
