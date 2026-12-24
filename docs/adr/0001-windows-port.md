# 1. One source tree for Linux and Windows

2026-12-22, accepted.

- **One tree, a small platform module.** `chira_platform.WINDOWS` picks the code path; everything that calls
  Windows is in `chira_win.py`. A `platform/` package (the older roadmap idea) would shadow Python's own
  `platform` module.
- **The game's folder stands in for the prefix.** Running, Stop, play time and the "closed soon after launch"
  check already work per prefix, so they keep working with another key.
- **No psutil.** The few calls needed go through `ctypes`: one dependency less in the download.
- **PyInstaller folder + Inno Setup, installed per user.** The same bundler as the AppImage, no admin rights. A
  one-file exe unpacks itself at each start (slow) and is flagged by virus scanners more often.
- **VR starts as "Session default" on Windows.** There a VR game is expected to find the headset; Off stays
  available.
